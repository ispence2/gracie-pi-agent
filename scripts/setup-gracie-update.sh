#!/usr/bin/env bash
# One-time installer for Gracie auto-update on the Raspberry Pi.
# Run from the Gracie repo as the repo owner (for example, pi):
#   bash scripts/setup-gracie-update.sh
# It installs:
#   /etc/systemd/system/gracie-update.service
#   /etc/systemd/system/gracie-update.timer   (checks GitHub every 3 minutes)
#   /etc/systemd/system/gracie-mind.service   (her own heartbeat, independent of the app)
#   /etc/sudoers.d/gracie-update              (restart and status checks for the app and mind services)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
SERVICE="${GRACIE_SERVICE:-}"
MIND_SERVICE="${GRACIE_MIND_SERVICE:-gracie-mind}"
TIMER="gracie-update.timer"
UNIT_DIR="/etc/systemd/system"

say() { echo "[setup] $*"; }
die() { echo "[setup] ERROR: $*" >&2; exit 1; }

script_hash() {
  python3 - "$1" <<'PY'
import hashlib, sys
try:
    data = open(sys.argv[1], "rb").read()
except OSError:
    data = b""
print(hashlib.sha256(data).hexdigest())
PY
}

if [ "$(id -u)" -eq 0 ] && [ -z "${SUDO_USER:-}" ]; then
  die "run this as the repo owner (for example: bash scripts/setup-gracie-update.sh), not with sudo"
fi
RUN_USER="${SUDO_USER:-$(id -un)}"

for bin in git python3 systemctl sudo flock visudo; do
  command -v "$bin" >/dev/null 2>&1 || die "$bin is required"
done
SYSTEMCTL="$(command -v systemctl)"

unit_load_state() { "$SYSTEMCTL" show -p LoadState --value "$1" 2>/dev/null || true; }
unit_is_active() { "$SYSTEMCTL" is-active --quiet "$1" 2>/dev/null; }

unit_matches_repo() {
  local unit="$1" wd exec
  exec="$("$SYSTEMCTL" show -p ExecStart --value "$unit" 2>/dev/null || true)"
  case "$exec" in *"$REPO_DIR/server.py"*) return 0 ;; esac
  wd="$("$SYSTEMCTL" show -p WorkingDirectory --value "$unit" 2>/dev/null || true)"
  wd="${wd#-}"
  if [ "$wd" = "$REPO_DIR" ]; then
    case "$exec" in *server.py*) return 0 ;; esac
  fi
  return 1
}

# Read GRACIE_SERVICE from an existing update unit. Handles quotes around the whole
# Environment= value and around the service name.
service_from_update_unit() {
  local f="$1"
  [ -f "$f" ] || return 0
  python3 - "$f" <<'PY'
import shlex, sys
try:
    text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
except OSError:
    sys.exit(0)
values = []
for line in text.splitlines():
    s = line.strip()
    if not s.startswith("Environment="):
        continue
    raw = s[len("Environment="):].strip()
    try:
        parts = shlex.split(raw)
    except ValueError:
        parts = raw.split()
    for part in parts:
        if part.startswith("GRACIE_SERVICE="):
            values.append(part.split("=", 1)[1].strip())
if values and values[-1]:
    print(values[-1])
PY
}

# Keep the existing app service name if one was installed before (for example gabriel on BlackPi2).
detect_app_service() {
  local prior_unit prior_service candidates running_units u cand
  if [ -n "${SERVICE:-}" ]; then
    SERVICE="${SERVICE%.service}"
    return 0
  fi
  prior_unit="$("$SYSTEMCTL" show -p FragmentPath --value gracie-update.service 2>/dev/null || true)"
  [ -n "$prior_unit" ] || prior_unit="$UNIT_DIR/gracie-update.service"
  prior_service="$(service_from_update_unit "$prior_unit")"
  if [ -n "$prior_service" ]; then
    if [ "$(unit_load_state "$prior_service")" = "loaded" ]; then
      SERVICE="$prior_service"
      say "found app service '$SERVICE' in $prior_unit"
    else
      say "note: $prior_unit names '$prior_service', but that unit is not loaded; looking for the app service"
    fi
  fi
  if [ -z "$SERVICE" ]; then
    candidates="gracie gabriel"
    running_units="$("$SYSTEMCTL" list-units --type=service --state=running --no-legend --plain 2>/dev/null | awk '{print $1}' | grep -Ei 'gracie|gabriel' || true)"
    for u in $running_units; do
      u="${u%.service}"
      case "$u" in gracie-update|gracie-mind) continue ;; esac
      case " $candidates " in *" $u "*) ;; *) candidates="$candidates $u" ;; esac
    done
    # Prefer an active unit that runs this repo, then any loaded unit from this repo,
    # then any active gracie/gabriel unit, then any loaded gracie/gabriel unit.
    for cand in $candidates; do
      if unit_is_active "$cand" && [ "$(unit_load_state "$cand")" = "loaded" ] && unit_matches_repo "$cand"; then
        SERVICE="$cand"
        say "using active app service '$SERVICE' (runs from $REPO_DIR)"
        break
      fi
    done
    if [ -z "$SERVICE" ]; then
      for cand in $candidates; do
        if [ "$(unit_load_state "$cand")" = "loaded" ] && unit_matches_repo "$cand"; then
          SERVICE="$cand"
          say "using app service '$SERVICE' (runs from $REPO_DIR)"
          break
        fi
      done
    fi
    if [ -z "$SERVICE" ]; then
      for cand in $candidates; do
        if unit_is_active "$cand"; then
          SERVICE="$cand"
          say "using active app service '$SERVICE'"
          break
        fi
      done
    fi
    if [ -z "$SERVICE" ]; then
      for cand in $candidates; do
        if [ "$(unit_load_state "$cand")" = "loaded" ]; then
          SERVICE="$cand"
          say "using installed app service '$SERVICE'"
          break
        fi
      done
    fi
  fi
  SERVICE="${SERVICE:-gracie}"
  SERVICE="${SERVICE%.service}"
}
detect_app_service

[ -d "$REPO_DIR/.git" ] || die "$REPO_DIR is not a git clone"
[ "$(stat -c %U "$REPO_DIR")" = "$RUN_USER" ] || die "$REPO_DIR is owned by $(stat -c %U "$REPO_DIR"), not $RUN_USER"

BRANCH="$(git -C "$REPO_DIR" rev-parse --abbrev-ref HEAD)"
[ "$BRANCH" = "main" ] || die "the repo is on branch '$BRANCH'; switch to main first: git -C \"$REPO_DIR\" checkout main"
if [ -n "$(git -C "$REPO_DIR" status --porcelain --untracked-files=no)" ]; then
  die "the repo has uncommitted changes; commit or discard them first"
fi
SELF_HASH_BEFORE="$(script_hash "$SELF")"
git -C "$REPO_DIR" fetch --quiet origin main || die "cannot fetch origin main (check network and remote)"
git -C "$REPO_DIR" merge --ff-only --quiet origin/main || die "main is not in sync with origin/main; run: git -C \"$REPO_DIR\" pull --ff-only"
SELF_HASH_AFTER="$(script_hash "$SELF")"
if [ "$SELF_HASH_BEFORE" != "$SELF_HASH_AFTER" ] && [ -z "${GRACIE_SETUP_REEXEC:-}" ]; then
  say "setup script changed after the merge; restarting with the new version"
  GRACIE_SETUP_REEXEC=1 exec bash "$SELF"
fi

[ -f "$REPO_DIR/deploy/gracie-update.service" ] || die "deploy/gracie-update.service is missing; pull main first"
[ -f "$REPO_DIR/deploy/gracie-mind.service" ] || die "deploy/gracie-mind.service is missing; pull main first"
if [ "$(unit_load_state "$SERVICE")" != "loaded" ]; then
  die "app service '$SERVICE' is not installed. Install deploy/gracie.service first, or rerun with GRACIE_SERVICE=<existing service name>."
fi

# Read one key from .env (last match wins, like systemd EnvironmentFile).
env_value() {
  [ -f "$REPO_DIR/.env" ] || return 0
  local key line out
  for key in "$@"; do
    line="$(grep -E "^${key}=" "$REPO_DIR/.env" | tail -n 1 || true)"
    if [ -n "$line" ]; then
      out="${line#*=}"
      out="${out%\"}"; out="${out#\"}"; out="${out%\'}"; out="${out#\'}"
      if [ -n "$out" ]; then printf '%s' "$out"; return 0; fi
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
EXPECTED_VERSION="$(python3 - "$REPO_DIR/server.py" <<'PY'
import re, sys
try:
    text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
except OSError:
    sys.exit(0)
m = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']', text, re.M)
if m:
    print(m.group(1))
PY
)"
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

say "installing $UNIT_DIR/gracie-update.service"
sed "s|<USER>|$RUN_USER|g; s|<REPO_DIR>|$REPO_DIR|g; s|<SERVICE>|$SERVICE|g" "$REPO_DIR/deploy/gracie-update.service" \
  | sudo tee "$UNIT_DIR/gracie-update.service" >/dev/null
sudo install -m 0644 "$REPO_DIR/deploy/gracie-update.timer" "$UNIT_DIR/gracie-update.timer"

say "installing $UNIT_DIR/$MIND_SERVICE.service (her own mind loop)"
sed "s|<USER>|$RUN_USER|g; s|<REPO_DIR>|$REPO_DIR|g" "$REPO_DIR/deploy/gracie-mind.service" \
  | sudo tee "$UNIT_DIR/$MIND_SERVICE.service" >/dev/null

say "installing /etc/sudoers.d/gracie-update"
SUDO_TMP="$(mktemp)"
trap 'rm -f "$SUDO_TMP"' EXIT
cat > "$SUDO_TMP" <<EOF
# Gracie auto-update (installed by scripts/setup-gracie-update.sh)
$RUN_USER ALL=(root) NOPASSWD: $SYSTEMCTL restart $SERVICE, $SYSTEMCTL restart $MIND_SERVICE, $SYSTEMCTL is-active
EOF
sudo visudo -cf "$SUDO_TMP" >/dev/null || die "sudoers rule failed validation"
sudo install -m 0440 "$SUDO_TMP" /etc/sudoers.d/gracie-update

sudo "$SYSTEMCTL" daemon-reload
sudo "$SYSTEMCTL" enable --now "$TIMER"
sudo "$SYSTEMCTL" enable "$MIND_SERVICE"
# Restart her daemon so it runs the new code, then restart the app so the daemon takes the heartbeat lock.
sudo "$SYSTEMCTL" restart "$MIND_SERVICE" || die "could not restart $MIND_SERVICE; check: journalctl -u $MIND_SERVICE -n 50"
say "restarting $SERVICE so it loads the new code and $MIND_SERVICE takes over the heartbeat lock"
sudo "$SYSTEMCTL" restart "$SERVICE" || die "could not restart $SERVICE; check: journalctl -u $SERVICE -n 50"

# Confirm the running process matches this repo. Static files on disk can be new while an old
# server process still reports an older version, which leaves the phone in a refresh loop.
# /api/version is tried first; /api/health (its .version field) is the fallback for older builds.
if [ -n "$EXPECTED_VERSION" ]; then
  LIVE_VERSION=""
  TRIES=0
  while [ "$TRIES" -lt 20 ]; do
    LIVE_VERSION="$(live_version)"
    if [ "$LIVE_VERSION" = "$EXPECTED_VERSION" ]; then break; fi
    TRIES=$((TRIES + 1))
    if [ "$TRIES" -lt 20 ]; then sleep 2; fi
  done
  if [ "$LIVE_VERSION" = "$EXPECTED_VERSION" ]; then
    say "verified: the running app reports v$LIVE_VERSION ($VERSION_URL, with $HEALTH_URL fallback)"
  elif [ -n "$LIVE_VERSION" ]; then
    die "the running app reports v$LIVE_VERSION but this repo is v$EXPECTED_VERSION. Another service or process is serving $HEALTH_URL. Find it with: systemctl list-units --type=service | grep -Ei 'gracie|gabriel'; ss -ltnp | grep :$PORT. Then rerun with GRACIE_SERVICE=<its service name>."
  else
    die "could not read a version from $VERSION_URL or $HEALTH_URL after 40 seconds. Check: systemctl status $SERVICE; journalctl -u $SERVICE -n 50. If the app uses another host or port, set GRACIE_PORT and GRACIE_HOST in .env."
  fi
fi

say "done. Checking status:"
"$SYSTEMCTL" list-timers --no-pager "$TIMER" || true
"$SYSTEMCTL" is-active "$SERVICE" "$MIND_SERVICE" || true
say "The Pi now checks GitHub every 3 minutes. Her mind loop is $MIND_SERVICE.service."
say "Run one update now:  sudo systemctl start gracie-update.service"
say "See the update log:  journalctl -u gracie-update.service -n 50"
say "See her mind log:   journalctl -u $MIND_SERVICE -n 50"
