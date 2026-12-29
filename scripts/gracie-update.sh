#!/usr/bin/env bash
# Gracie auto-update (Raspberry Pi).
# Pulls the latest main branch from GitHub, runs the test suite, backs up the
# SQLite database, restarts gracie.service and her mind daemon, and rolls back
# if anything fails.
#
# Installed and scheduled by scripts/setup-gracie-update.sh. Runs as the repo
# owner. Needs sudo only for:
#   systemctl restart gracie / gracie-mind
#   systemctl is-active
set -uo pipefail

REPO_DIR="${GRACIE_REPO_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
SELF_RESTART="${GRACIE_SELF_RESTART:-0}"
SERVICE="${GRACIE_SERVICE:-gracie}"
MIND_SERVICE="${GRACIE_MIND_SERVICE:-gracie-mind}"
BRANCH="${GRACIE_BRANCH:-main}"
RUN_TESTS="${GRACIE_UPDATE_TESTS:-1}"
BACKUP_KEEP="${GRACIE_BACKUP_KEEP:-5}"
EXPECTED_VERSION=""
LOCK_FILE="/run/lock/gracie-update.lock"
[ -d /run/lock ] && [ -w /run/lock ] || LOCK_FILE="${TMPDIR:-/tmp}/gracie-update.lock"

log() { echo "[gracie-update] $(date '+%F %T') $*"; }

# Record an update failure in Gracie's central error_log (if the module and DB exist).
REPORTED_ERROR=0
report_error() {
  [ "$REPORTED_ERROR" = "1" ] && return 0
  [ "${GRACIE_UPDATE_QUIET:-0}" = "1" ] && return 0
  REPORTED_ERROR=1
  local db=""
  if declare -F env_value >/dev/null 2>&1; then
    db="$(env_value GRACIE_DB_PATH GABRIEL_DB_PATH)"
  fi
  if [ -z "$db" ]; then
    if [ -f "$REPO_DIR/gabriel.db" ]; then db="$REPO_DIR/gabriel.db"; else db="$REPO_DIR/gracie.db"; fi
  fi
  [ -f "$REPO_DIR/error_log.py" ] && [ -f "$db" ] && command -v python3 >/dev/null 2>&1 || return 0
  (cd "$REPO_DIR" && timeout 10 python3 error_log.py --db "$db" --source auto-update --message "$1" --context "update in $REPO_DIR" >/dev/null 2>&1) || true
}
fail() { echo "[gracie-update] ERROR: $*" >&2; report_error "$*"; exit 1; }

command -v git >/dev/null 2>&1 || fail "git is not installed"
command -v python3 >/dev/null 2>&1 || fail "python3 is not installed"
SYSTEMCTL="$(command -v systemctl || echo /usr/bin/systemctl)"

exec 9>"$LOCK_FILE" || fail "cannot open lock file: $LOCK_FILE"
flock -n 9 || { log "another update is already running; skip"; exit 0; }

cd "$REPO_DIR" || fail "repo folder not found: $REPO_DIR"

# Read one key from .env (last match wins, like systemd EnvironmentFile).
env_value() {
  [ -f "$REPO_DIR/.env" ] || return 0
  local key line out
  for key in "$@"; do
    line="$(grep -E "^${key}=" "$REPO_DIR/.env" | tail -n 1 || true)"
    if [ -n "$line" ]; then
      out="${line#*=}"
      out="${out%\"}"; out="${out#\"}"; out="${out%\'}"; out="${out#\'}"
      if [ -n "$out" ]; then
        printf '%s' "$out"
        return 0
      fi
    fi
  done
}

PORT="$(env_value GRACIE_PORT GABRIEL_PORT)"; PORT="${PORT:-8888}"
HOST="$(env_value GRACIE_HOST GABRIEL_HOST)"; HOST="${HOST:-127.0.0.1}"
if [ "$HOST" = "0.0.0.0" ] || [ "$HOST" = "::" ] || [ "$HOST" = "localhost" ]; then
  HOST="127.0.0.1"
fi
HEALTH_URL="http://${HOST}:${PORT}/api/health"
VERSION_URL="${HEALTH_URL%/api/health}/api/version"

as_root() {
  if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo -n "$@"; fi
}
restart_service() { as_root "$SYSTEMCTL" restart "$SERVICE"; }
service_active() { as_root "$SYSTEMCTL" is-active --quiet "$SERVICE"; }
mind_unit_loaded() { [ "$("$SYSTEMCTL" show -p LoadState --value "$MIND_SERVICE" 2>/dev/null || true)" = "loaded" ]; }
restart_mind() { as_root "$SYSTEMCTL" restart "$MIND_SERVICE"; }
mind_active() { as_root "$SYSTEMCTL" is-active --quiet "$MIND_SERVICE"; }

expected_version() {
  python3 - "$REPO_DIR/server.py" <<'PY'
import re, sys
try:
    text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
except OSError:
    sys.exit(0)
m = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']', text, re.M)
if m:
    print(m.group(1))
PY
}

live_version() {
  local url="${VERSION_URL:-${HEALTH_URL%/api/health}/api/version}"
  python3 - "$url" <<'PY'
import json, sys, urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=5) as r:
        print((json.loads(r.read().decode() or "{}") or {}).get("version") or "")
except Exception:
    pass
PY
}

# Wait until the service is active and /api/health answers with the repo's version (not an old process).
healthy() {
  local tries="${1:-20}" want="${2:-$EXPECTED_VERSION}" i=0
  local url="${VERSION_URL:-${HEALTH_URL%/api/health}/api/version}"
  while [ "$i" -lt "$tries" ]; do
    if service_active && python3 - "$url" "$want" <<'PY'
import json, sys, urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=5) as r:
        if r.status != 200:
            sys.exit(1)
        body = json.loads(r.read().decode() or "{}")
except Exception:
    sys.exit(1)
want = sys.argv[2]
sys.exit(0 if (not want or (isinstance(body, dict) and body.get("version") == want)) else 1)
PY
    then
      return 0
    fi
    i=$((i + 1))
    if [ "$i" -lt "$tries" ]; then sleep 2; fi
  done
  return 1
}

rollback() {
  log "rolling back code to $(git rev-parse --short "$1")"
  git reset --hard --quiet "$1" || log "rollback failed; check $REPO_DIR"
}

# Back up the live SQLite database with the online backup API (WAL-safe).
backup_db() {
  local db dest name out
  db="$(env_value GRACIE_DB_PATH GABRIEL_DB_PATH)"
  if [ -z "$db" ]; then
    if [ -f "$REPO_DIR/gabriel.db" ]; then db="$REPO_DIR/gabriel.db"; else db="$REPO_DIR/gracie.db"; fi
  fi
  [ -f "$db" ] || { log "no database at $db yet; skip backup"; return 0; }
  dest="$REPO_DIR/../gracie-db-backups"
  mkdir -p "$dest" || return 1
  name="$(basename "$db" .db)"
  out="$dest/${name}-$(date +%Y%m%d-%H%M%S).db"
  python3 - "$db" "$out" <<'PY' || return 1
import sqlite3, sys
src = sqlite3.connect(sys.argv[1], timeout=15)
dst = sqlite3.connect(sys.argv[2])
try:
    src.backup(dst)
finally:
    dst.close()
    src.close()
PY
  chmod 600 "$out" || true
  ls -1t "$dest"/*.db 2>/dev/null | tail -n +"$((BACKUP_KEEP + 1))" | xargs -r rm -f -- || true
  log "database backup: $out"
}

# 1) Never overwrite local edits.
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  fail "local changes in $REPO_DIR; commit or discard them first"
fi
CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
[ "$CURRENT_BRANCH" = "$BRANCH" ] || fail "on branch '$CURRENT_BRANCH', expected '$BRANCH'"

BEFORE="$(git rev-parse HEAD 2>/dev/null)" || fail "cannot read HEAD"
git fetch --quiet --prune origin "$BRANCH" || fail "git fetch failed (no network?)"
REMOTE="$(git rev-parse "origin/$BRANCH" 2>/dev/null)" || fail "cannot read origin/$BRANCH"
EXPECTED_VERSION="$(expected_version)"
if [ "$BEFORE" = "$REMOTE" ]; then
  # The code can be current while an old server process is still answering. In that case
  # restart the app once so /api/health reports the same version as this checkout.
  LIVE_VERSION="$(live_version)"
  if [ -n "$EXPECTED_VERSION" ] && [ -n "$LIVE_VERSION" ] && [ "$LIVE_VERSION" != "$EXPECTED_VERSION" ]; then
    log "code is up to date ($(git rev-parse --short "$BEFORE")) but the running app reports v$LIVE_VERSION, expected v$EXPECTED_VERSION; restarting $SERVICE"
    MIND_INSTALLED=0
    if mind_unit_loaded; then
      MIND_INSTALLED=1
    fi
    if [ "$SELF_RESTART" = "1" ]; then
      if [ "$MIND_INSTALLED" = "1" ]; then
        restart_mind || fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
      fi
      log "stale app restart handed to running server; expected v$EXPECTED_VERSION"
      exit 10
    fi
    if [ "$MIND_INSTALLED" = "1" ]; then
      restart_mind || fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
    fi
    restart_service || fail "could not restart $SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
    if ! healthy 20 "$EXPECTED_VERSION"; then
      report_error "stale running app did not restart cleanly: expected v$EXPECTED_VERSION at $HEALTH_URL"
      fail "running app still does not report v$EXPECTED_VERSION"
    fi
    if [ "$MIND_INSTALLED" = "1" ] && ! mind_active; then
      fail "$MIND_SERVICE is not active after restart"
    fi
    log "stale app restarted; now serving v$EXPECTED_VERSION"
    exit 0
  fi
  log "already up to date ($(git rev-parse --short "$BEFORE"))"
  exit 0
fi

log "update found: $(git rev-parse --short "$BEFORE") -> $(git rev-parse --short "$REMOTE")"
if ! git merge --ff-only --quiet "$REMOTE"; then
  fail "cannot fast-forward to origin/$BRANCH (local commits on this branch?)"
fi

# 2) Check the new code before it can touch the running app.
if [ "$RUN_TESTS" = "1" ]; then
  TEST_LOG="$(mktemp)"
  if ! python3 -W error::ResourceWarning tests/test_gracie.py >"$TEST_LOG" 2>&1; then
    tail -n 25 "$TEST_LOG" >&2 || true
    report_error "tests failed on update: $(tail -n 3 "$TEST_LOG" | tr '\n' ' ' | cut -c1-300)"
    rm -f "$TEST_LOG"
    rollback "$BEFORE"
    fail "tests failed; rolled back"
  fi
  rm -f "$TEST_LOG"
  log "tests passed"
fi

# 3) Database backup.
if ! backup_db; then
  rollback "$BEFORE"
  fail "database backup failed; rolled back and did not restart"
fi

# 4) Restart her mind daemon (when installed) and the app; confirm both. Roll back on failure.
EXPECTED_VERSION="$(expected_version)"
MIND_INSTALLED=0
if mind_unit_loaded; then MIND_INSTALLED=1; fi
# Server-managed update: the parent process re-execs into the new code after this exits 10.
# This path needs no sudo for the app service and no terminal.
if [ "$SELF_RESTART" = "1" ]; then
  if [ "$MIND_INSTALLED" = "1" ]; then
    if ! restart_mind; then
      rollback "$BEFORE"
      fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
    fi
  else
    log "$MIND_SERVICE is not installed yet; $SERVICE inline fallback will cover until setup runs"
  fi
  log "update prepared; asking running server to restart into v$EXPECTED_VERSION"
  exit 10
fi
if [ "$MIND_INSTALLED" = "1" ]; then
  if ! restart_mind; then
    rollback "$BEFORE"
    fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
  fi
else
  log "$MIND_SERVICE is not installed yet; $SERVICE inline fallback will cover until setup runs"
fi
if ! restart_service; then
  rollback "$BEFORE"
  if [ "$MIND_INSTALLED" = "1" ]; then restart_mind || true; fi
  fail "could not restart $SERVICE (is the sudo rule installed?)"
fi
if ! healthy 20; then
  log "$SERVICE is not healthy after restart (expected version ${EXPECTED_VERSION:-unknown} at $VERSION_URL)"
  report_error "new version did not start: $SERVICE not healthy after restart (expected v${EXPECTED_VERSION:-unknown})"
  rollback "$BEFORE"
  EXPECTED_VERSION="$(expected_version)"
  if [ "$MIND_INSTALLED" = "1" ]; then restart_mind || true; fi
  restart_service || true
  healthy 10 || log "service is still unhealthy after rollback; check: journalctl -u $SERVICE -n 80"
  fail "new version did not start; rolled back"
fi
if [ "$MIND_INSTALLED" = "1" ] && ! mind_active; then
  log "$MIND_SERVICE is not active after restart"
  report_error "new version did not keep $MIND_SERVICE active"
  rollback "$BEFORE"
  restart_mind || true
  restart_service || true
  fail "$MIND_SERVICE is not active; rolled back"
fi

if [ "$MIND_INSTALLED" = "1" ]; then
  log "updated to $(git rev-parse --short HEAD); $SERVICE is active and $MIND_SERVICE is active"
else
  log "updated to $(git rev-parse --short HEAD); $SERVICE is active (inline heartbeat fallback)"
fi
