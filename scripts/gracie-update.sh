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

# Same path as self_update._state_path so timer and server show one result.
status_file() {
  if [ -n "${GRACIE_UPDATE_STATUS_FILE:-}" ]; then
    printf '%s' "$GRACIE_UPDATE_STATUS_FILE"
    return 0
  fi
  command -v python3 >/dev/null 2>&1 || return 0
  python3 - "$REPO_DIR" <<'PY'
import hashlib, os, tempfile, sys
repo = os.path.abspath(sys.argv[1])
print(os.path.join(tempfile.gettempdir(), "gracie-update-%s.json" % hashlib.sha1(repo.encode("utf-8")).hexdigest()[:10]))
PY
}

write_status() {
  local path
  path="$(status_file)" || return 0
  [ -n "$path" ] || return 0
  command -v python3 >/dev/null 2>&1 || return 0
  python3 - "$path" "$1" "${2:-}" <<'PY'
import json, os, sys, time
path, result, err = sys.argv[1:4]
try:
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"last_check": time.time(), "last_result": result, "last_error": err}, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
except Exception:
    pass
PY
}

# Record an update failure in Gracie's central error_log (if the module and DB exist).
REPORTED_ERROR=0
report_error() {
  [ "$REPORTED_ERROR" = "1" ] && return 0
  [ "${GRACIE_UPDATE_QUIET:-0}" = "1" ] && return 0
  REPORTED_ERROR=1
  local db="${GRACIE_DB_PATH:-${GABRIEL_DB_PATH:-}}"
  if [ -z "$db" ] && declare -F env_value >/dev/null 2>&1; then
    db="$(env_value GRACIE_DB_PATH GABRIEL_DB_PATH)"
  fi
  if [ -z "$db" ]; then
    if [ -f "$REPO_DIR/gabriel.db" ]; then db="$REPO_DIR/gabriel.db"; else db="$REPO_DIR/gracie.db"; fi
  fi
  [ -f "$REPO_DIR/error_log.py" ] && [ -f "$db" ] && command -v python3 >/dev/null 2>&1 || return 0
  (cd "$REPO_DIR" && timeout 10 python3 error_log.py --db "$db" --source auto-update --message "$1" --context "update in $REPO_DIR" >/dev/null 2>&1) || true
}
fail() { echo "[gracie-update] ERROR: $*" >&2; report_error "$*"; write_status "Update failed" "$*"; exit 1; }

command -v git >/dev/null 2>&1 || fail "git is not installed"
command -v python3 >/dev/null 2>&1 || fail "python3 is not installed"
SYSTEMCTL="$(command -v systemctl || echo /usr/bin/systemctl)"

exec 9>"$LOCK_FILE" || fail "cannot open lock file: $LOCK_FILE"
if [ "${GRACIE_UPDATE_MANUAL:-0}" = "1" ]; then
  # A manual Update now waits for a timer/automatic run instead of silently skipping.
  if ! flock -w "${GRACIE_UPDATE_LOCK_WAIT:-180}" 9; then
    fail "another update is still running; try again in a minute"
  fi
else
  flock -n 9 || { log "another update is already running; skip"; exit 0; }
fi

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

# Automatic runs honor GRACIE_AUTO_UPDATE=0 (environment or .env). Manual "Update now"
# and the built-in checker run with GRACIE_SELF_RESTART=1 and stay allowed.
AUTO_UPDATE="${GRACIE_AUTO_UPDATE:-${GABRIEL_AUTO_UPDATE:-$(env_value GRACIE_AUTO_UPDATE GABRIEL_AUTO_UPDATE)}}"
if [ "${AUTO_UPDATE:-1}" = "0" ] && [ "$SELF_RESTART" != "1" ]; then
  log "automatic updates are turned off (GRACIE_AUTO_UPDATE=0); skip"
  exit 0
fi

PORT="${GRACIE_PORT:-${GABRIEL_PORT:-$(env_value GRACIE_PORT GABRIEL_PORT)}}"; PORT="${PORT:-8888}"
HOST="${GRACIE_HOST:-${GABRIEL_HOST:-$(env_value GRACIE_HOST GABRIEL_HOST)}}"; HOST="${HOST:-127.0.0.1}"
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
  local health="${HEALTH_URL:-${url%/api/version}/api/health}"
  python3 - "$url" "$health" <<'PY'
import json, sys, urllib.request
url, health = sys.argv[1], sys.argv[2]
urls = [url]
if url.endswith("/api/version"):
    urls.append(url[:-len("/api/version")] + "/api/health")
if health and health not in urls:
    urls.append(health)
for i, u in enumerate(dict.fromkeys(urls)):
    try:
        with urllib.request.urlopen(u, timeout=2 if i == 0 else 5) as r:
            v = (json.loads(r.read().decode() or "{}") or {}).get("version") or ""
        if v:
            print(v)
            break
    except Exception:
        continue
PY
}

live_commit() {
  local url="${VERSION_URL:-${HEALTH_URL%/api/health}/api/version}"
  local health="${HEALTH_URL:-${url%/api/version}/api/health}"
  python3 - "$url" "$health" <<'PY'
import json, sys, urllib.request
url, health = sys.argv[1], sys.argv[2]
urls = [url]
if url.endswith("/api/version"):
    urls.append(url[:-len("/api/version")] + "/api/health")
if health and health not in urls:
    urls.append(health)
for i, u in enumerate(dict.fromkeys(urls)):
    try:
        with urllib.request.urlopen(u, timeout=2 if i == 0 else 5) as r:
            if r.status != 200:
                continue
            c = str((json.loads(r.read().decode() or "{}") or {}).get("commit") or "").strip()
        if c:
            print(c)
            break
    except Exception:
        continue
PY
}

# Wait until the service is active and /api/version (or /api/health on older builds)
# answers with the repo's version and commit (not an old process).
healthy() {
  local tries="${1:-20}" want="${2:-$EXPECTED_VERSION}" want_commit="${3:-}" allow_missing="${4:-0}" i=0
  local url="${VERSION_URL:-${HEALTH_URL%/api/health}/api/version}"
  local health="${HEALTH_URL:-${url%/api/version}/api/health}"
  while [ "$i" -lt "$tries" ]; do
    if service_active && python3 - "$url" "$want" "$want_commit" "$allow_missing" "$health" <<'PY'
import json, sys, urllib.request
url, want, want_commit, allow_missing = sys.argv[1:5]
health = sys.argv[5] if len(sys.argv) > 5 else ""
urls = [url]
if url.endswith("/api/version"):
    urls.append(url[:-len("/api/version")] + "/api/health")
if health and health not in urls:
    urls.append(health)
body = None
for i, u in enumerate(dict.fromkeys(urls)):
    try:
        with urllib.request.urlopen(u, timeout=2 if i == 0 else 5) as r:
            if r.status != 200:
                continue
            body = json.loads(r.read().decode() or "{}")
        break
    except Exception:
        continue
if body is None:
    sys.exit(1)
version_ok = (not want) or (isinstance(body, dict) and body.get("version") == want)
if not version_ok:
    sys.exit(1)
got_commit = str(body.get("commit") or "").strip()
if want_commit:
    if got_commit:
        if got_commit != want_commit:
            sys.exit(1)
    elif allow_missing != "1":
        sys.exit(1)
sys.exit(0)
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
  if ! git reset --hard --quiet "$1"; then
    log "ERROR: rollback failed; check $REPO_DIR"
    return 1
  fi
}

# After a server-managed restart, watch the live version from outside the server process.
# If the new code does not answer with the expected version, restore the previous commit,
# restart her mind and app services, and record the result. Keeps the update lock (fd 9) so
# the timer does not start a second update while this check runs.
start_restart_watchdog() {
  local before="$1" want="$2" want_commit="$3" old_ver="$4" old_commit="$5" mode="${6:-update}"
  local wd
  wd="$(mktemp "${TMPDIR:-/tmp}/gracie-update-watchdog.XXXXXX.py")" || return 1
  cat > "$wd" <<'PY'
import json, os, subprocess, sys, time, urllib.request
repo, before, want, want_commit, ver_url, health_url, mode, status_file, systemctl, service, mind_service, mind_installed, old_ver, old_commit = sys.argv[1:15]
try:
    verify_sec = max(10, int(os.environ.get("GRACIE_UPDATE_VERIFY_SEC", "90") or 90))
except ValueError:
    verify_sec = 90

def read_info():
    urls = [ver_url]
    if ver_url.endswith("/api/version"):
        urls.append(ver_url[:-len("/api/version")] + "/api/health")
    if health_url and health_url not in urls:
        urls.append(health_url)
    for i, u in enumerate(dict.fromkeys(urls)):
        try:
            with urllib.request.urlopen(u, timeout=2 if i == 0 else 5) as r:
                if r.status != 200:
                    continue
                body = json.loads(r.read().decode() or "{}") or {}
            v = str(body.get("version") or "") if isinstance(body, dict) else ""
            c = str(body.get("commit") or "") if isinstance(body, dict) else ""
            if v or c:
                return v, c
        except Exception:
            continue
    return "", ""

def write_state(result, err=""):
    if not status_file:
        return
    try:
        tmp = status_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"last_check": time.time(), "last_result": result, "last_error": err}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, status_file)
    except Exception:
        pass

def restart_unit(unit):
    cmd = [systemctl, "restart", unit]
    if os.geteuid() != 0:
        cmd = ["sudo", "-n"] + cmd
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return p.returncode == 0
    except Exception:
        return False

time.sleep(1.5)
deadline = time.time() + verify_sec
seen = ""
seen_commit = ""
while time.time() < deadline:
    v, c = read_info()
    seen = v or seen
    seen_commit = c or seen_commit
    version_ok = bool(seen) and (not want or seen == want)
    commit_ok = (not want_commit) or (seen_commit == want_commit)
    if version_ok and commit_ok:
        tag = "v%s (%s)" % (want, want_commit) if want_commit else "v%s" % want
        if mode == "update":
            write_state("Updated to %s." % tag)
        else:
            write_state("Restarted Gracie; now serving %s." % tag)
        sys.exit(0)
    time.sleep(2)

changed = False
try:
    head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
    changed = bool(head and before and head != before)
    if changed:
        rb = subprocess.run(["git", "-C", repo, "reset", "--hard", "--quiet", before], capture_output=True, text=True, timeout=30)
        if rb.returncode != 0:
            write_state("Update failed", "new version v%s%s did not answer and rollback failed: %s" % (
                want, (" (%s)" % want_commit) if want_commit else "", (rb.stderr or "").strip()[:160]))
            sys.exit(1)
except Exception as e:
    write_state("Update failed", "rollback error: %s" % str(e)[:160])
    sys.exit(1)

if mind_installed == "1":
    restart_unit(mind_service)
restart_unit(service)

deadline2 = time.time() + 45
recovered = False
while time.time() < deadline2:
    v, c = read_info()
    if v and (not old_ver or v == old_ver) and (not old_commit or not c or c == old_commit):
        recovered = True
        break
    time.sleep(2)

want_tag = "v%s%s" % (want, (" (%s)" % want_commit) if want_commit else "")
if recovered:
    write_state("Update failed", "new version %s never became healthy; rolled back to v%s" % (want_tag, old_ver or "previous"))
else:
    seen_txt = seen or "no response"
    if seen_commit:
        seen_txt += " (%s)" % seen_commit
    write_state("Update failed", "new version %s never became healthy; rollback ran but the old version did not answer (last seen: %s). Check: journalctl -u %s -n 80" % (want_tag, seen_txt, service))
sys.exit(1)
PY
  chmod 700 "$wd" 2>/dev/null || true
  if command -v setsid >/dev/null 2>&1; then
    setsid python3 "$wd" "$REPO_DIR" "$before" "$want" "$want_commit" "$VERSION_URL" "$HEALTH_URL" "$mode" "${GRACIE_UPDATE_STATUS_FILE:-}" "$SYSTEMCTL" "$SERVICE" "$MIND_SERVICE" "${MIND_INSTALLED:-0}" "$old_ver" "$old_commit" >/dev/null 2>&1 &
  else
    nohup python3 "$wd" "$REPO_DIR" "$before" "$want" "$want_commit" "$VERSION_URL" "$HEALTH_URL" "$mode" "${GRACIE_UPDATE_STATUS_FILE:-}" "$SYSTEMCTL" "$SERVICE" "$MIND_SERVICE" "${MIND_INSTALLED:-0}" "$old_ver" "$old_commit" >/dev/null 2>&1 &
  fi
  return 0
}

# Back up the live SQLite database with the online backup API (WAL-safe).
backup_db() {
  local db dest name out
  db="${GRACIE_DB_PATH:-${GABRIEL_DB_PATH:-$(env_value GRACIE_DB_PATH GABRIEL_DB_PATH)}}"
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
BEFORE_COMMIT="$(git rev-parse --short "$BEFORE" 2>/dev/null || true)"
OLD_VERSION="$(expected_version)"
git fetch --quiet --prune origin "$BRANCH" || fail "git fetch failed (no network?)"
REMOTE="$(git rev-parse "origin/$BRANCH" 2>/dev/null)" || fail "cannot read origin/$BRANCH"
EXPECTED_VERSION="$(expected_version)"
EXPECTED_COMMIT="$(git rev-parse --short "$REMOTE" 2>/dev/null || true)"
if [ "$BEFORE" = "$REMOTE" ]; then
  # The code can be current while an old server process is still answering. In that case
  # restart the app once so /api/health reports the same version and commit as this checkout.
  LIVE_VERSION="$(live_version)"
  LIVE_COMMIT="$(live_commit)"
  STALE_REASON=""
  if [ -n "$EXPECTED_VERSION" ] && [ "$LIVE_VERSION" != "$EXPECTED_VERSION" ]; then
    if [ -n "$LIVE_VERSION" ]; then
      STALE_REASON="the running app reports v$LIVE_VERSION, expected v$EXPECTED_VERSION"
    else
      STALE_REASON="the running app did not report a version at $VERSION_URL (old build or not answering), expected v$EXPECTED_VERSION"
    fi
  elif [ -n "$EXPECTED_COMMIT" ] && [ "$LIVE_COMMIT" != "$EXPECTED_COMMIT" ]; then
    if [ -n "$LIVE_COMMIT" ]; then
      STALE_REASON="the running app reports commit $LIVE_COMMIT, expected $EXPECTED_COMMIT"
    else
      STALE_REASON="the running app did not report a commit at $VERSION_URL (old build or not answering), expected $EXPECTED_COMMIT"
    fi
  fi
  if [ -n "$STALE_REASON" ]; then
    MIND_INSTALLED=0
    if mind_unit_loaded; then
      MIND_INSTALLED=1
    fi
    log "code is up to date ($BEFORE_COMMIT) but $STALE_REASON; restarting $SERVICE"
    if [ "$SELF_RESTART" = "1" ]; then
      if [ "$MIND_INSTALLED" = "1" ]; then
        restart_mind || fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
      fi
      start_restart_watchdog "$BEFORE" "$EXPECTED_VERSION" "$EXPECTED_COMMIT" "$EXPECTED_VERSION" "$EXPECTED_COMMIT" "stale" || log "warning: could not start restart watchdog"
      log "stale app restart handed to running server; expected v$EXPECTED_VERSION ($EXPECTED_COMMIT)"
      exit 10
    fi
    if [ "$MIND_INSTALLED" = "1" ]; then
      restart_mind || fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
    fi
    restart_service || fail "could not restart $SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
    if ! healthy 20 "$EXPECTED_VERSION" "$EXPECTED_COMMIT" "1"; then
      report_error "stale running app did not restart cleanly: expected v$EXPECTED_VERSION ($EXPECTED_COMMIT) at $VERSION_URL"
      fail "running app still does not report v$EXPECTED_VERSION ($EXPECTED_COMMIT)"
    fi
    if [ "$MIND_INSTALLED" = "1" ] && ! mind_active; then
      fail "$MIND_SERVICE is not active after restart"
    fi
    log "stale app restarted; now serving v$EXPECTED_VERSION ($EXPECTED_COMMIT)"
    write_status "Restarted Gracie; now serving v$EXPECTED_VERSION ($EXPECTED_COMMIT)." ""
    exit 0
  fi
  log "already up to date ($BEFORE_COMMIT)"
  write_status "Already up to date ($BEFORE_COMMIT)." ""
  exit 0
fi

log "update found: $BEFORE_COMMIT -> $EXPECTED_COMMIT ($EXPECTED_VERSION)"
if ! git merge --ff-only --quiet "$REMOTE"; then
  fail "cannot fast-forward to origin/$BRANCH (local commits on this branch?)"
fi
EXPECTED_VERSION="$(expected_version)"
EXPECTED_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || true)"

# 2) Check the new code before it can touch the running app.
if [ "$RUN_TESTS" = "1" ]; then
  TEST_LOG="$(mktemp)"
  if ! python3 -W error::ResourceWarning tests/test_gracie.py >"$TEST_LOG" 2>&1; then
    tail -n 25 "$TEST_LOG" >&2 || true
    report_error "tests failed on update: $(tail -n 3 "$TEST_LOG" | tr '\n' ' ' | cut -c1-300)"
    rm -f "$TEST_LOG"
    rollback "$BEFORE" || fail "tests failed; rollback failed, check $REPO_DIR"
    fail "tests failed; rolled back"
  fi
  rm -f "$TEST_LOG"
  log "tests passed"
fi

# 3) Database backup.
if ! backup_db; then
  rollback "$BEFORE" || fail "database backup failed; rollback failed, check $REPO_DIR"
  fail "database backup failed; rolled back and did not restart"
fi

# 4) Restart her mind daemon (when installed) and the app; confirm both. Roll back on failure.
EXPECTED_VERSION="$(expected_version)"
EXPECTED_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || true)"
MIND_INSTALLED=0
if mind_unit_loaded; then MIND_INSTALLED=1; fi
# Server-managed update: the parent process re-execs into the new code after this exits 10.
# This path needs no sudo for the app service and no terminal.
if [ "$SELF_RESTART" = "1" ]; then
  if [ "$MIND_INSTALLED" = "1" ]; then
    if ! restart_mind; then
      rollback "$BEFORE" || fail "could not restart $MIND_SERVICE and rollback failed, check $REPO_DIR"
      fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
    fi
  else
    log "$MIND_SERVICE is not installed yet; $SERVICE inline fallback will cover until setup runs"
  fi
  start_restart_watchdog "$BEFORE" "$EXPECTED_VERSION" "$EXPECTED_COMMIT" "$OLD_VERSION" "$BEFORE_COMMIT" "update" || log "warning: could not start restart watchdog"
  log "update prepared; asking running server to restart into v$EXPECTED_VERSION ($EXPECTED_COMMIT)"
  exit 10
fi
if [ "$MIND_INSTALLED" = "1" ]; then
  if ! restart_mind; then
    rollback "$BEFORE" || fail "could not restart $MIND_SERVICE and rollback failed, check $REPO_DIR"
    fail "could not restart $MIND_SERVICE (is the sudo rule installed? rerun scripts/setup-gracie-update.sh)"
  fi
else
  log "$MIND_SERVICE is not installed yet; $SERVICE inline fallback will cover until setup runs"
fi
if ! restart_service; then
  rollback "$BEFORE" || fail "could not restart $SERVICE and rollback failed, check $REPO_DIR"
  if [ "$MIND_INSTALLED" = "1" ]; then restart_mind || log "ERROR: could not restart $MIND_SERVICE after rollback"; fi
  fail "could not restart $SERVICE (is the sudo rule installed?)"
fi
if ! healthy 20 "$EXPECTED_VERSION" "$EXPECTED_COMMIT"; then
  log "$SERVICE is not healthy after restart (expected v${EXPECTED_VERSION:-unknown} ($EXPECTED_COMMIT) at $VERSION_URL)"
  report_error "new version did not start: $SERVICE not healthy after restart (expected v${EXPECTED_VERSION:-unknown} ($EXPECTED_COMMIT))"
  rollback "$BEFORE" || fail "new version did not start and rollback failed, check $REPO_DIR"
  OLD_VERSION="$(expected_version)"
  ROLLBACK_OK=1
  if [ "$MIND_INSTALLED" = "1" ]; then
    restart_mind || { log "ERROR: could not restart $MIND_SERVICE after rollback (is the sudo rule installed?)"; ROLLBACK_OK=0; }
  fi
  restart_service || { log "ERROR: could not restart $SERVICE after rollback (is the sudo rule installed?)"; ROLLBACK_OK=0; }
  if [ "$ROLLBACK_OK" = "1" ] && healthy 10 "$OLD_VERSION" "$BEFORE_COMMIT" "1"; then
    log "rolled back cleanly; $SERVICE is serving v$OLD_VERSION ($BEFORE_COMMIT)"
  else
    log "ERROR: rollback did not verify v$OLD_VERSION; check: journalctl -u $SERVICE -n 80"
    report_error "rollback did not verify old version v$OLD_VERSION after failed update"
    fail "new version did not start; rolled back but old version is not healthy"
  fi
  fail "new version did not start; rolled back"
fi
if [ "$MIND_INSTALLED" = "1" ] && ! mind_active; then
  log "$MIND_SERVICE is not active after restart"
  report_error "new version did not keep $MIND_SERVICE active"
  rollback "$BEFORE" || fail "$MIND_SERVICE is not active and rollback failed, check $REPO_DIR"
  OLD_VERSION="$(expected_version)"
  ROLLBACK_OK=1
  restart_mind || { log "ERROR: could not restart $MIND_SERVICE after rollback"; ROLLBACK_OK=0; }
  restart_service || { log "ERROR: could not restart $SERVICE after rollback"; ROLLBACK_OK=0; }
  if [ "$ROLLBACK_OK" = "1" ] && mind_active && healthy 10 "$OLD_VERSION" "$BEFORE_COMMIT" "1"; then
    log "rolled back cleanly; $SERVICE and $MIND_SERVICE are active on v$OLD_VERSION ($BEFORE_COMMIT)"
  else
    log "ERROR: rollback did not verify v$OLD_VERSION or $MIND_SERVICE; check both services"
    report_error "rollback did not verify old version v$OLD_VERSION after failed update"
  fi
  fail "$MIND_SERVICE is not active; rolled back"
fi

if [ "$MIND_INSTALLED" = "1" ]; then
  log "updated to v$EXPECTED_VERSION ($EXPECTED_COMMIT); $SERVICE is active and $MIND_SERVICE is active"
else
  log "updated to v$EXPECTED_VERSION ($EXPECTED_COMMIT); $SERVICE is active (inline heartbeat fallback)"
fi
write_status "Updated to v$EXPECTED_VERSION ($EXPECTED_COMMIT)." ""
