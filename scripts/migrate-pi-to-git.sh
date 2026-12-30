#!/usr/bin/env bash
# One-shot migration for a plain-folder Gracie install on the Raspberry Pi.
#
# What it does:
#   1. Finds the live app folder and the systemd service (gracie or gabriel).
#   2. Clones GitHub main into ~/homelab/gracie and runs the tests there.
#   3. Checks that the old folder matches a known GitHub release (v6.2.0 files).
#   4. Stops the service. Copies the SQLite database (safe online backup),
#      .env (if any) and uploads/ into the new folder.
#   5. Points the systemd unit at the new folder and restarts the service.
#      Checks /api/version (with /api/health .version fallback) for the new
#      version. On any failure it restores the old unit and starts the old app again.
#   6. Installs the 3-minute auto-update timer.
#
# The old folder is never edited. It stays on the Pi as the backup.
#
# Run as the app user (for example issy), not with sudo:
#   curl -fsSL https://raw.githubusercontent.com/ispence2/gracie-pi-agent/main/scripts/migrate-pi-to-git.sh -o /tmp/migrate-pi-to-git.sh
#   bash /tmp/migrate-pi-to-git.sh
#
# Optional environment variables:
#   GRACIE_SERVICE=gabriel          systemd unit name (default: active gracie or gabriel)
#   GRACIE_OLD_DIR=/path/to/app     live app folder (default: unit WorkingDirectory)
#   GRACIE_NEW_DIR=~/homelab/gracie new clone folder
#   GRACIE_REPO_URL=...             git URL (default: GitHub ispence2/gracie-pi-agent)
#   GRACIE_BRANCH=main              branch to clone
#   GRACIE_ALLOW_LOCAL_EDITS=1      continue even if old files differ from GitHub
#   GRACIE_HEALTH_URL=http://...    health check URL (default: from app host/port)
#   GRACIE_HEALTH_TRIES=30          health check tries (2 seconds apart)
#   GRACIE_BACKUP_DIR=...           folder for the old systemd unit files
set -uo pipefail

REPO_URL="${GRACIE_REPO_URL:-https://github.com/ispence2/gracie-pi-agent.git}"
BRANCH="${GRACIE_BRANCH:-main}"
ALLOW_LOCAL_EDITS="${GRACIE_ALLOW_LOCAL_EDITS:-0}"
HEALTH_TRIES="${GRACIE_HEALTH_TRIES:-30}"
NEW_DIR="${GRACIE_NEW_DIR:-$HOME/homelab/gracie}"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${GRACIE_BACKUP_DIR:-$HOME/homelab/gracie-migration-backup-$STAMP}"

say()  { printf '[migrate] %s\n' "$*"; }
ok()   { printf '[migrate] OK: %s\n' "$*"; }
warn() { printf '[migrate] WARN: %s\n' "$*" >&2; }
die()  { printf '[migrate] ERROR: %s\n' "$*" >&2; exit 1; }

need() { command -v "$1" >/dev/null 2>&1 || die "$1 is required but was not found"; }
norm_url() {
  printf '%s' "$1" | sed \
    -e 's|^git@github.com:|https://github.com/|' \
    -e 's|://[^/@]*@|://|g' \
    -e 's|/*$||' -e 's|\.git$||'
}
sed_escape() { printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/&/\\&/g' -e 's/|/\\|/g'; }
case "$HEALTH_TRIES" in ''|*[!0-9]*|0) die "invalid GRACIE_HEALTH_TRIES: $HEALTH_TRIES" ;; esac

# --------------------------------------------------------------------------- 1) Preflight
[ "$(id -u)" -ne 0 ] || die "run this as your normal user (for example: bash $0), not as root and not with sudo"
for bin in git python3 systemctl sudo cp sed awk grep tr flock visudo; do need "$bin"; done
sudo -v || die "sudo is needed to edit the systemd unit and restart the service"

pick_service() {
  local s
  for s in gracie gabriel; do
    if systemctl cat "$s" >/dev/null 2>&1 && systemctl is-active --quiet "$s" 2>/dev/null; then
      printf '%s' "$s"; return 0
    fi
  done
  for s in gracie gabriel; do
    if systemctl cat "$s" >/dev/null 2>&1; then
      printf '%s' "$s"; return 0
    fi
  done
  return 1
}

SERVICE="${GRACIE_SERVICE:-}"
if [ -z "$SERVICE" ]; then
  SERVICE="$(pick_service)" || die "could not find a gracie or gabriel systemd service. Set GRACIE_SERVICE."
fi

UNIT_FILE_RAW="$(systemctl show -p FragmentPath --value "$SERVICE" 2>/dev/null || true)"
[ -n "$UNIT_FILE_RAW" ] && [ -f "$UNIT_FILE_RAW" ] || die "cannot find the systemd unit file for $SERVICE"
UNIT_FILE="$(readlink -f "$UNIT_FILE_RAW" 2>/dev/null || printf '%s' "$UNIT_FILE_RAW")"

DROPINS=()
drop_raw="$(systemctl show -p DropInPaths --value "$SERVICE" 2>/dev/null || true)"
if [ -n "$drop_raw" ]; then
  for p in $drop_raw; do
    [ -f "$p" ] || continue
    DROPINS+=("$(readlink -f "$p" 2>/dev/null || printf '%s' "$p")")
  done
fi

OLD_DIR="${GRACIE_OLD_DIR:-}"
if [ -z "$OLD_DIR" ]; then
  OLD_DIR="$(systemctl show -p WorkingDirectory --value "$SERVICE" 2>/dev/null || true)"
fi
if [ -z "$OLD_DIR" ]; then
  exec_raw="$(systemctl show -p ExecStart --value "$SERVICE" 2>/dev/null || true)"
  OLD_DIR="$(printf '%s\n' "$exec_raw" | grep -oE '/[^ ;"]+/server\.py' | head -n 1 | xargs -r dirname 2>/dev/null || true)"
fi
[ -n "$OLD_DIR" ] || die "cannot tell where $SERVICE runs from. Set GRACIE_OLD_DIR=/path/to/app."
[ -d "$OLD_DIR" ] || die "app folder not found: $OLD_DIR"
OLD_DIR="$(cd "$OLD_DIR" && pwd -P)"
[ -f "$OLD_DIR/server.py" ] || die "$OLD_DIR is not a Gracie app folder (server.py is missing)"

if git -C "$OLD_DIR" rev-parse --git-dir >/dev/null 2>&1; then
  top="$(git -C "$OLD_DIR" rev-parse --show-toplevel 2>/dev/null || true)"
  if [ -n "$top" ] && [ "$(cd "$top" && pwd -P)" = "$OLD_DIR" ]; then
    br="$(git -C "$OLD_DIR" symbolic-ref --short -q HEAD 2>/dev/null || printf 'detached')"
    dirty="$(git -C "$OLD_DIR" status --porcelain --untracked-files=no 2>/dev/null | wc -l | tr -d ' ')"
    say "$OLD_DIR is already a git clone (branch: $br). Nothing to migrate."
    if [ "$br" = "$BRANCH" ] && [ "$dirty" = 0 ]; then
      git -C "$OLD_DIR" fetch --quiet origin "$BRANCH" 2>/dev/null || warn "could not fetch origin $BRANCH (offline?)"
      counts="$(git -C "$OLD_DIR" rev-list --left-right --count "origin/$BRANCH...HEAD" 2>/dev/null || true)"
      if [ -n "$counts" ]; then
        behind="${counts%%[[:space:]]*}"; ahead="${counts##*[[:space:]]}"
        if [ "$behind" = 0 ] && [ "$ahead" = 0 ]; then
          ok "It matches origin/$BRANCH."
        else
          say "It is $behind commit(s) behind and $ahead commit(s) ahead of origin/$BRANCH."
        fi
      fi
      if systemctl is-enabled gracie-update.timer >/dev/null 2>&1; then
        ok "Auto-update timer (gracie-update.timer) is enabled."
      else
        say "To install auto-update: cd $OLD_DIR && GRACIE_SERVICE=$SERVICE bash scripts/setup-gracie-update.sh"
      fi
      exit 0
    fi
    warn "It is not a clean clone on branch $BRANCH. Fix that before you install or use auto-update."
    say "Check: git -C $OLD_DIR status ; git -C $OLD_DIR branch"
    exit 1
  fi
fi

NEW_PARENT="$(dirname "$NEW_DIR")"
mkdir -p "$NEW_PARENT" || die "cannot create folder $NEW_PARENT"
NEW_DIR="$(cd "$NEW_PARENT" && pwd -P)/$(basename "$NEW_DIR")"
[ "$NEW_DIR" != "$OLD_DIR" ] || die "the new folder must differ from the old folder ($OLD_DIR)"

ver_of() { sed -nE 's/^VERSION = "([0-9][0-9.]*)".*/\1/p' "$1" 2>/dev/null | head -n 1; }
OLD_VER="$(ver_of "$OLD_DIR/server.py")"; OLD_VER="${OLD_VER:-unknown}"

say "Service:    $SERVICE ($UNIT_FILE)"
say "Old app:    $OLD_DIR (version $OLD_VER, plain folder)"
say "New folder: $NEW_DIR"
say "GitHub:     $REPO_URL  branch $BRANCH"

# --------------------------------------------------------------------------- 2) Fresh clone + tests
if [ -e "$NEW_DIR" ]; then
  [ -d "$NEW_DIR/.git" ] || die "$NEW_DIR already exists and is not a git clone. Move it away or set GRACIE_NEW_DIR."
  ntop="$(git -C "$NEW_DIR" rev-parse --show-toplevel 2>/dev/null || true)"
  [ -n "$ntop" ] && [ "$(cd "$ntop" && pwd -P)" = "$NEW_DIR" ] || die "$NEW_DIR is not its own git clone"
  nbr="$(git -C "$NEW_DIR" symbolic-ref --short -q HEAD 2>/dev/null || true)"
  [ "$nbr" = "$BRANCH" ] || die "$NEW_DIR is on branch '${nbr:-detached}', not '$BRANCH'. Move it away or set GRACIE_NEW_DIR."
  nrem="$(git -C "$NEW_DIR" remote get-url origin 2>/dev/null || true)"
  [ "$(norm_url "$nrem")" = "$(norm_url "$REPO_URL")" ] || die "$NEW_DIR origin is '$nrem', not '$REPO_URL'. Move it away or set GRACIE_NEW_DIR."
  [ -z "$(git -C "$NEW_DIR" status --porcelain --untracked-files=no)" ] || die "$NEW_DIR has local edits. Move it away or set GRACIE_NEW_DIR."
  say "Using the existing clone at $NEW_DIR (updating to origin/$BRANCH) ..."
  git -C "$NEW_DIR" fetch --quiet origin "$BRANCH" || die "git fetch failed in $NEW_DIR"
  git -C "$NEW_DIR" merge --ff-only --quiet "origin/$BRANCH" || die "cannot fast-forward $NEW_DIR to origin/$BRANCH"
else
  say "Cloning $REPO_URL ($BRANCH) into $NEW_DIR ..."
  git clone --quiet --branch "$BRANCH" "$REPO_URL" "$NEW_DIR" || die "git clone failed. Check the network and try again."
fi
for f in server.py tests/test_gracie.py scripts/setup-gracie-update.sh; do
  [ -f "$NEW_DIR/$f" ] || die "$NEW_DIR does not look like the Gracie repo ($f is missing)"
done

# Check that the old folder matches a known release commit (v6.2.0, or the v6.2.1 fix).
REF_BASE="eb4f56f"
KNOWN=0
for base in eb4f56f b295d57; do
  git -C "$NEW_DIR" cat-file -e "${base}^{commit}" 2>/dev/null || continue
  if [ -z "$(git -c core.fileMode=false --git-dir="$NEW_DIR/.git" --work-tree="$OLD_DIR" diff --name-only "$base" -- . 2>/dev/null || true)" ]; then
    KNOWN=1; REF_BASE="$base"; break
  fi
done
if [ "$KNOWN" = 1 ]; then
  say "The old folder matches the GitHub files at $REF_BASE."
else
  DIFFS="$(git -c core.fileMode=false --git-dir="$NEW_DIR/.git" --work-tree="$OLD_DIR" diff --name-only eb4f56f -- . 2>/dev/null || true)"
  warn "The old folder does not match the GitHub v6.2.0 files."
  if [ -n "$DIFFS" ]; then
    warn "Files that differ:"
    printf '%s\n' "$DIFFS" | sed 's/^/    - /' >&2
  fi
  if [ "$ALLOW_LOCAL_EDITS" != "1" ]; then
    die "Stopped before any change. Review those files, then rerun with GRACIE_ALLOW_LOCAL_EDITS=1 to continue. The old folder stays as the backup."
  fi
  warn "Continuing anyway (GRACIE_ALLOW_LOCAL_EDITS=1). Hand edits in the old folder are not copied."
fi

EXTRAS="$(cd "$OLD_DIR" && find . \
  \( -name .git -o -name __pycache__ -o -name .venv -o -name venv -o -name .pytest_cache -o -name node_modules -o -name uploads \) -prune -o -type f -print 2>/dev/null \
  | sed 's|^\./||' \
  | grep -vE '(^|/)\.env($|\.)|\.db($|-wal$|-shm$|-journal$)|\.sqlite$|\.log$|\.pyc$|\.bak$|\.orig$|(^|/)\.DS_Store$|(^|/)Thumbs\.db$' \
  | while IFS= read -r f; do
      git -C "$NEW_DIR" cat-file -e "$REF_BASE:$f" 2>/dev/null || printf '%s\n' "$f"
    done)"
if [ -n "$EXTRAS" ]; then
  n="$(printf '%s\n' "$EXTRAS" | wc -l | tr -d ' ')"
  warn "Extra files in the old folder (not in GitHub, so not copied; they stay in $OLD_DIR):"
  printf '%s\n' "$EXTRAS" | head -n 20 | sed 's/^/    - /' >&2
  [ "$n" -gt 20 ] && warn "  ... and $((n - 20)) more"
fi

NEW_VER="$(ver_of "$NEW_DIR/server.py")"
[ -n "$NEW_VER" ] || die "cannot read VERSION from $NEW_DIR/server.py"

say "Running the new version's tests (the old app keeps running) ..."
TEST_LOG="$(mktemp "${TMPDIR:-/tmp}/gracie-migrate-tests.XXXXXX")"
if (cd "$NEW_DIR" && python3 -W error::ResourceWarning tests/test_gracie.py) >"$TEST_LOG" 2>&1; then
  rm -f "$TEST_LOG"
  ok "Tests passed"
else
  tail -n 25 "$TEST_LOG" >&2 || true
  rm -f "$TEST_LOG"
  die "tests failed in the new copy. Nothing was switched; the old app is untouched."
fi

# --------------------------------------------------------------------------- 3) Learn the old runtime settings
MAIN_PID="$(systemctl show -p MainPID --value "$SERVICE" 2>/dev/null || true)"
case "$MAIN_PID" in ''|*[!0-9]*) MAIN_PID="" ;; esac

proc_env() {
  local key val
  [ -n "$MAIN_PID" ] && [ -r "/proc/$MAIN_PID/environ" ] || return 0
  for key in "$@"; do
    val="$(tr '\0' '\n' < "/proc/$MAIN_PID/environ" 2>/dev/null | sed -n "s/^${key}=//p" | head -n 1)"
    if [ -n "$val" ]; then printf '%s' "$val"; return 0; fi
  done
}
file_env() {
  local key file="$OLD_DIR/.env" line val
  [ -f "$file" ] || return 0
  for key in "$@"; do
    line="$(grep -E "^${key}=" "$file" 2>/dev/null | tail -n 1 || true)"
    if [ -n "$line" ]; then
      val="${line#*=}"
      val="${val%\"}"; val="${val#\"}"; val="${val%\'}"; val="${val#\'}"
      if [ -n "$val" ]; then printf '%s' "$val"; return 0; fi
    fi
  done
}
env_or_file() {
  local v
  v="$(proc_env "$@" || true)"
  [ -n "$v" ] || v="$(file_env "$@" || true)"
  printf '%s' "$v"
}

HOST_RAW="$(env_or_file GRACIE_HOST GABRIEL_HOST)"
PORT_RAW="$(env_or_file GRACIE_PORT GABRIEL_PORT)"
DB_ENV="$(env_or_file GRACIE_DB_PATH GABRIEL_DB_PATH)"
PORT="${PORT_RAW:-8888}"
case "$PORT" in ''|*[!0-9]*) die "invalid app port: $PORT" ;; esac
case "$HOST_RAW" in
  ''|0.0.0.0|::|localhost) HEALTH_HOST="127.0.0.1" ;;
  *:*) HEALTH_HOST="[$HOST_RAW]" ;;
  *) HEALTH_HOST="$HOST_RAW" ;;
esac
HEALTH_URL="${GRACIE_HEALTH_URL:-http://${HEALTH_HOST}:${PORT}/api/health}"

if [ -n "$DB_ENV" ]; then
  case "$DB_ENV" in
    /*) OLD_DB="$DB_ENV" ;;
    *) OLD_DB="$OLD_DIR/$DB_ENV" ;;
  esac
else
  if [ -f "$OLD_DIR/gabriel.db" ]; then OLD_DB="$OLD_DIR/gabriel.db"; else OLD_DB="$OLD_DIR/gracie.db"; fi
fi
[ -f "$OLD_DB" ] || die "database not found at $OLD_DB"
OLD_DB_REAL="$(readlink -f "$OLD_DB" 2>/dev/null || printf '%s' "$OLD_DB")"
case "$OLD_DB_REAL" in
  "$OLD_DIR"/*) DB_SRC="$OLD_DB_REAL"; NEW_DB="$NEW_DIR/${OLD_DB_REAL#"$OLD_DIR"/}"; DB_SHARED=0 ;;
  *) DB_SRC="$OLD_DB_REAL"; NEW_DB="$OLD_DB_REAL"; DB_SHARED=1 ;;
esac
say "Database:   $DB_SRC -> $NEW_DB"

# --------------------------------------------------------------------------- 4) Back up unit files, stop service
mkdir -p "$BACKUP_DIR" || die "cannot create backup folder $BACKUP_DIR"
chmod 700 "$BACKUP_DIR" 2>/dev/null || true
UNIT_SRC=("$UNIT_FILE" "${DROPINS[@]}")
UNIT_BAK=()
for i in "${!UNIT_SRC[@]}"; do
  src="${UNIT_SRC[$i]}"
  bak="$BACKUP_DIR/$(printf '%02d' "$((i + 1))")-$(basename "$src").bak"
  cp -- "$src" "$bak" || die "cannot back up $src to $bak"
  UNIT_BAK+=("$bak")
done
{
  echo "Gracie folder migration $STAMP"
  echo "service: $SERVICE"
  echo "old dir: $OLD_DIR (version $OLD_VER)"
  echo "new dir: $NEW_DIR (version $NEW_VER)"
  echo "unit files backed up:"
  for i in "${!UNIT_SRC[@]}"; do echo "  ${UNIT_SRC[$i]} -> ${UNIT_BAK[$i]}"; done
} > "$BACKUP_DIR/info.txt"

ROLLED_BACK=0; ROLLBACK_ARMED=0; WAS_ACTIVE=0
UNIT_SWITCHED=0

wait_healthy() {
  local want="$1" tries="${2:-30}" i=0
  while [ "$i" -lt "$tries" ]; do
    if systemctl is-active --quiet "$SERVICE" 2>/dev/null && python3 - "$HEALTH_URL" "$want" 2>/dev/null <<'PY'
import json, sys, urllib.request
url, want = sys.argv[1], sys.argv[2]
urls = [url]
if url.endswith("/api/health"):
    urls.insert(0, url[:-len("/api/health")] + "/api/version")
elif url.endswith("/api/version"):
    urls.append(url[:-len("/api/version")] + "/api/health")
data = None
for i, u in enumerate(dict.fromkeys(urls)):
    try:
        with urllib.request.urlopen(u, timeout=2 if i == 0 else 5) as r:
            if r.status != 200:
                continue
            data = json.loads(r.read().decode("utf-8", "replace"))
        break
    except Exception:
        continue
if data is None:
    sys.exit(1)
if want and data.get("version") != want:
    sys.exit(2)
sys.exit(0)
PY
    then
      return 0
    fi
    sleep 2
    i=$((i + 1))
  done
  return 1
}

rollback() {
  [ "$ROLLED_BACK" = 1 ] && return 0
  ROLLED_BACK=1
  warn "Something failed. Rolling back to the old app in $OLD_DIR ..."
  local i
  if [ "$UNIT_SWITCHED" = 1 ]; then
    for i in "${!UNIT_SRC[@]}"; do
      sudo tee "${UNIT_SRC[$i]}" >/dev/null < "${UNIT_BAK[$i]}" 2>/dev/null \
        || warn "could not restore ${UNIT_SRC[$i]} (backup: ${UNIT_BAK[$i]})"
    done
    sudo systemctl daemon-reload 2>/dev/null || true
  fi
  if [ "$WAS_ACTIVE" = 1 ]; then
    sudo systemctl restart "$SERVICE" 2>/dev/null || true
    if wait_healthy "$OLD_VER" 20; then
      warn "Rollback complete: $SERVICE is active again on version $OLD_VER from $OLD_DIR."
    else
      warn "Rollback could not confirm health. Check: sudo systemctl status $SERVICE ; journalctl -u $SERVICE -n 80"
    fi
  else
    sudo systemctl stop "$SERVICE" 2>/dev/null || true
    warn "$SERVICE was not active before. The old unit is back and the service is stopped."
  fi
  warn "Unit backups: $BACKUP_DIR"
}
trap 'rc=$?; if [ "$ROLLBACK_ARMED" = 1 ] && [ "$ROLLED_BACK" = 0 ]; then rollback; fi; exit "$rc"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

ROLLBACK_ARMED=1
if systemctl is-active --quiet "$SERVICE"; then
  WAS_ACTIVE=1
  say "Stopping $SERVICE ..."
  sudo systemctl stop "$SERVICE" || die "could not stop $SERVICE; nothing was changed"
  i=0
  while [ "$i" -lt 15 ]; do
    systemctl is-active --quiet "$SERVICE" 2>/dev/null || break
    sleep 1
    i=$((i + 1))
  done
  systemctl is-active --quiet "$SERVICE" 2>/dev/null && die "$SERVICE is still active after stop; nothing was changed"
else
  say "$SERVICE is not active; continuing"
fi

# --------------------------------------------------------------------------- 5) Copy private data
if [ -f "$OLD_DIR/.env" ]; then
  cp -a "$OLD_DIR/.env" "$NEW_DIR/.env" || die "could not copy .env"
  chmod 600 "$NEW_DIR/.env" 2>/dev/null || true
  say "Copied .env"
fi

if [ "$DB_SHARED" = 0 ]; then
  say "Copying the database (SQLite backup) ..."
  mkdir -p "$(dirname "$NEW_DB")" || die "cannot create folder $(dirname "$NEW_DB")"
  python3 - "$DB_SRC" "$NEW_DB" <<'PY' || die "database copy failed"
import os, sqlite3, sys
src, dst = sys.argv[1], sys.argv[2]
tmp = dst + ".copying"
try:
    os.unlink(tmp)
except FileNotFoundError:
    pass
s = sqlite3.connect(src, timeout=30)
d = sqlite3.connect(tmp)
try:
    s.backup(d)
    chk = d.execute("PRAGMA quick_check").fetchone()
finally:
    d.close()
    s.close()
if not chk or chk[0] != "ok":
    raise SystemExit("database quick_check failed: %r" % (chk,))
os.replace(tmp, dst)
PY
  chmod 600 "$NEW_DB" 2>/dev/null || true
  ok "Database copied to $NEW_DB"
else
  say "The database is outside the app folder; the new app uses the same file."
fi

UPLOADS_COPIED=0
if [ -d "$OLD_DIR/uploads" ]; then
  mkdir -p "$NEW_DIR/uploads" || die "cannot create $NEW_DIR/uploads"
  cp -a "$OLD_DIR/uploads/." "$NEW_DIR/uploads/" || die "could not copy uploads/"
  UPLOADS_COPIED=1
  say "Copied uploads/"
fi

# --------------------------------------------------------------------------- 6) Switch the systemd unit and start
old_esc="$(sed_escape "$OLD_DIR")"
new_esc="$(sed_escape "$NEW_DIR")"
say "Pointing $SERVICE at $NEW_DIR ..."
UNIT_SWITCHED=1
for src in "${UNIT_SRC[@]}"; do
  sudo sed -i -e "s|$old_esc|$new_esc|g" -- "$src" || die "could not edit $src"
done
sudo systemctl daemon-reload || die "systemctl daemon-reload failed"
NEW_WD="$(systemctl show -p WorkingDirectory --value "$SERVICE" 2>/dev/null || true)"
[ "$NEW_WD" = "$NEW_DIR" ] || die "unit WorkingDirectory is '$NEW_WD', not '$NEW_DIR' (the unit may use a path form other than $OLD_DIR)"
NEW_EXEC="$(systemctl show -p ExecStart --value "$SERVICE" 2>/dev/null || true)"
case "$NEW_EXEC" in
  *"$NEW_DIR/server.py"*) ;;
  *) die "unit ExecStart does not point at $NEW_DIR/server.py" ;;
esac

say "Starting $SERVICE on the new code ..."
sudo systemctl start "$SERVICE" || die "could not start $SERVICE"
if ! wait_healthy "$NEW_VER" "$HEALTH_TRIES"; then
  journalctl -u "$SERVICE" -n 20 --no-pager 2>/dev/null | tail -n 20 >&2 || true
  die "the new app did not answer healthy on $HEALTH_URL with version $NEW_VER"
fi
ROLLBACK_ARMED=0
ok "$SERVICE is active and healthy on version $NEW_VER ($NEW_DIR)"

# --------------------------------------------------------------------------- 7) Auto-update timer
say "Installing the 3-minute auto-update timer ..."
if (cd "$NEW_DIR" && GRACIE_SERVICE="$SERVICE" bash scripts/setup-gracie-update.sh); then
  ok "Auto-update timer installed (checks GitHub every 3 minutes)"
else
  warn "The new app is live on version $NEW_VER, but the auto-update timer setup failed."
  warn "Fix the error above, then run: cd $NEW_DIR && GRACIE_SERVICE=$SERVICE bash scripts/setup-gracie-update.sh"
  exit 1
fi
if sudo systemctl start gracie-update.service 2>/dev/null; then
  say "Test run of gracie-update.service:"
  journalctl -u gracie-update.service -n 8 --no-pager 2>/dev/null || true
else
  warn "Could not start gracie-update.service for a test run. The timer is still installed."
fi

# --------------------------------------------------------------------------- 8) Summary
printf '\n'
say "Done."
say "  Live app:    $NEW_DIR (git clone, branch $BRANCH, version $NEW_VER)"
say "  Service:     $SERVICE"
say "  Database:    $NEW_DB"
if [ "$UPLOADS_COPIED" = 1 ]; then say "  Uploads:     $NEW_DIR/uploads"; else say "  Uploads:     none in the old folder"; fi
say "  Old folder:  $OLD_DIR (not changed; kept as the backup)"
say "  Unit backup: $BACKUP_DIR"
say "  Auto-update: gracie-update.timer (every 3 minutes)"
say "Check the phone app or browser: it should show version $NEW_VER."
