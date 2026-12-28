#!/usr/bin/env bash
# One-time installer for Gracie auto-update on the Raspberry Pi.
# Run from the Gracie repo as the repo owner (for example, pi):
#   bash scripts/setup-gracie-update.sh
# It installs:
#   /etc/systemd/system/gracie-update.service
#   /etc/systemd/system/gracie-update.timer   (checks GitHub every 3 minutes)
#   /etc/sudoers.d/gracie-update              (restart and status check of gracie.service only)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SERVICE="${GRACIE_SERVICE:-gracie}"
TIMER="gracie-update.timer"
UNIT_DIR="/etc/systemd/system"

say() { echo "[setup] $*"; }
die() { echo "[setup] ERROR: $*" >&2; exit 1; }

if [ "$(id -u)" -eq 0 ] && [ -z "${SUDO_USER:-}" ]; then
  die "run this as the repo owner (for example: bash scripts/setup-gracie-update.sh), not with sudo"
fi
RUN_USER="${SUDO_USER:-$(id -un)}"

for bin in git python3 systemctl sudo flock visudo; do
  command -v "$bin" >/dev/null 2>&1 || die "$bin is required"
done
SYSTEMCTL="$(command -v systemctl)"

[ -d "$REPO_DIR/.git" ] || die "$REPO_DIR is not a git clone"
[ "$(stat -c %U "$REPO_DIR")" = "$RUN_USER" ] || die "$REPO_DIR is owned by $(stat -c %U "$REPO_DIR"), not $RUN_USER"

BRANCH="$(git -C "$REPO_DIR" rev-parse --abbrev-ref HEAD)"
[ "$BRANCH" = "main" ] || die "the repo is on branch '$BRANCH'; switch to main first: git -C \"$REPO_DIR\" checkout main"
if [ -n "$(git -C "$REPO_DIR" status --porcelain --untracked-files=no)" ]; then
  die "the repo has uncommitted changes; commit or discard them first"
fi
git -C "$REPO_DIR" fetch --quiet origin main || die "cannot fetch origin main (check network and remote)"
git -C "$REPO_DIR" merge --ff-only --quiet origin/main || die "main is not in sync with origin/main; run: git -C \"$REPO_DIR\" pull --ff-only"

[ -f "$REPO_DIR/deploy/gracie-update.service" ] || die "deploy/gracie-update.service is missing; pull main first"
[ "$(systemctl show -p LoadState --value "$SERVICE" 2>/dev/null || true)" = "loaded" ] || say "note: $SERVICE is not installed yet; install deploy/gracie.service first"

say "installing $UNIT_DIR/gracie-update.service"
sed "s|<USER>|$RUN_USER|g; s|<REPO_DIR>|$REPO_DIR|g; s|<SERVICE>|$SERVICE|g" "$REPO_DIR/deploy/gracie-update.service" \
  | sudo tee "$UNIT_DIR/gracie-update.service" >/dev/null
sudo install -m 0644 "$REPO_DIR/deploy/gracie-update.timer" "$UNIT_DIR/gracie-update.timer"

say "installing /etc/sudoers.d/gracie-update"
SUDO_TMP="$(mktemp)"
trap 'rm -f "$SUDO_TMP"' EXIT
cat > "$SUDO_TMP" <<EOF
# Gracie auto-update (installed by scripts/setup-gracie-update.sh)
$RUN_USER ALL=(root) NOPASSWD: $SYSTEMCTL restart $SERVICE, $SYSTEMCTL is-active
EOF
sudo visudo -cf "$SUDO_TMP" >/dev/null || die "sudoers rule failed validation"
sudo install -m 0440 "$SUDO_TMP" /etc/sudoers.d/gracie-update

sudo "$SYSTEMCTL" daemon-reload
sudo "$SYSTEMCTL" enable --now "$TIMER"

say "done. Checking status:"
"$SYSTEMCTL" list-timers --no-pager "$TIMER" || true
say "The Pi now checks GitHub every 3 minutes."
say "Run one update now:  sudo systemctl start gracie-update.service"
say "See the update log:  journalctl -u gracie-update.service -n 50"
