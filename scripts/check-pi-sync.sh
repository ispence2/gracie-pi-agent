#!/usr/bin/env bash
# Read-only sync check for Gracie on the Raspberry Pi.
#
# Shows:
#   1. where the live app folder is (from the gracie systemd unit or process)
#   2. whether that folder is linked to git, and its branch/commit state
#   3. which files differ from GitHub (compared with a temporary clean copy)
#
# It never edits the app folder, runs no sudo, and does not fetch into the
# app's git repo. The only write is a temporary clone under /tmp, removed on exit.
#
# Usage:
#   bash check-pi-sync.sh [APP_DIR]
#
# Environment overrides:
#   GRACIE_APP_DIR=/path/to/app    same as APP_DIR
#   GRACIE_CHECK_REF=main          GitHub branch to compare against
#   GRACIE_CHECK_SOURCE=https://github.com/ispence2/gracie-pi-agent.git
#   GRACIE_SERVICE=gracie          systemd service name
set -u

SOURCE="${GRACIE_CHECK_SOURCE:-https://github.com/ispence2/gracie-pi-agent.git}"
REF="${GRACIE_CHECK_REF:-main}"
SERVICE="${GRACIE_SERVICE:-gracie}"
APP_DIR="${1:-${GRACIE_APP_DIR:-}}"
TMP=""
export GIT_TERMINAL_PROMPT=0
export GIT_OPTIONAL_LOCKS=0

cleanup() { if [ -n "$TMP" ] && [ -d "$TMP" ]; then rm -rf "$TMP"; fi; }
trap cleanup EXIT

say() { printf '%s\n' "$*"; }

human_url() { printf '%s' "$1" | sed -e 's|://[^/@]*@|://|g'; }

norm_url() {
  printf '%s' "$1" | sed \
    -e 's|^git@github.com:|https://github.com/|' \
    -e 's|://[^/@]*@|://|g' \
    -e 's|/*$||' -e 's|\.git$||'
}

sed_ver() {
  sed -nE 's/^VERSION[[:space:]]*=[[:space:]]*"([0-9][0-9.]*)".*/\1/p' "$1" 2>/dev/null | head -n 1
}

# ---------- 1) Find the app folder
find_unit() {
  command -v systemctl >/dev/null 2>&1 || return 0
  systemctl cat "$1" 2>/dev/null || true
}

SERVICE_FOUND=0
SVC_TEXT="$(find_unit "$SERVICE")"
if [ -n "$SVC_TEXT" ]; then
  SERVICE_FOUND=1
elif [ "$SERVICE" = "gracie" ]; then
  ALT_TEXT="$(find_unit gabriel)"
  if [ -n "$ALT_TEXT" ]; then SERVICE="gabriel"; SVC_TEXT="$ALT_TEXT"; SERVICE_FOUND=1; fi
fi
SVC_WD=""
SVC_EXEC=""
SVC_SCRIPT=""
if [ "$SERVICE_FOUND" = 1 ]; then
  SVC_WD="$(printf '%s\n' "$SVC_TEXT" | sed -n 's/^[[:space:]]*WorkingDirectory=//p' | tail -n 1)"
  SVC_WD="${SVC_WD%\"}"; SVC_WD="${SVC_WD#\"}"
  SVC_WD="${SVC_WD//%h/$HOME}"
  SVC_EXEC="$(printf '%s\n' "$SVC_TEXT" | sed -n 's/^[[:space:]]*ExecStart=//p' | tail -n 1)"
  SVC_SCRIPT="$(printf '%s\n' "$SVC_EXEC" | awk '{for (i=1;i<=NF;i++) {t=$i; gsub(/"/,"",t); if (t ~ /server\.py$/) print t}}' | tail -n 1)"
fi

declare -a CAND_DIR=() CAND_WHY=()
add_candidate() {
  local d="$1" why="$2" abs i
  [ -n "$d" ] || return 0
  [ -d "$d" ] || return 0
  abs="$(cd "$d" 2>/dev/null && pwd -P)" || return 0
  [ -f "$abs/server.py" ] || return 0
  for i in "${!CAND_DIR[@]}"; do
    [ "${CAND_DIR[$i]}" = "$abs" ] && return 0
  done
  CAND_DIR+=("$abs")
  CAND_WHY+=("$why")
}

if [ "$SERVICE_FOUND" = 1 ]; then
  [ -n "$SVC_WD" ] && add_candidate "$SVC_WD" "systemd unit $SERVICE (WorkingDirectory)"
  [ -n "$SVC_SCRIPT" ] && add_candidate "$(dirname "$SVC_SCRIPT")" "systemd unit $SERVICE (ExecStart)"
fi
if command -v ps >/dev/null 2>&1; then
  while read -r pid args; do
    [ -n "${pid:-}" ] || continue
    case "$args" in
      *python*server.py*) ;;
      *) continue ;;
    esac
    proc_cwd="$(readlink "/proc/$pid/cwd" 2>/dev/null || true)"
    [ -n "$proc_cwd" ] && add_candidate "$proc_cwd" "running process $pid (working folder)"
    for tok in $args; do
      tok="${tok%\"}"; tok="${tok#\"}"
      case "$tok" in
        /*server.py) add_candidate "$(dirname "$tok")" "running process $pid" ;;
      esac
    done
  done < <(ps -eo pid=,args= 2>/dev/null)
fi
add_candidate "$HOME/homelab/gracie" "common path ~/homelab/gracie"
[ "$HOME" != "/home/pi" ] && add_candidate "/home/pi/homelab/gracie" "common path /home/pi/homelab/gracie"

CHOSEN=""
CHOSEN_WHY=""
if [ -n "$APP_DIR" ]; then
  if [ ! -d "$APP_DIR" ] || [ ! -f "$APP_DIR/server.py" ]; then
    say "ERROR: '$APP_DIR' is not a Gracie app folder (server.py not found there)."
    exit 2
  fi
  CHOSEN="$(cd "$APP_DIR" && pwd -P)"
  CHOSEN_WHY="given on the command line or GRACIE_APP_DIR"
elif [ "${#CAND_DIR[@]}" -gt 0 ]; then
  CHOSEN="${CAND_DIR[0]}"
  CHOSEN_WHY="${CAND_WHY[0]}"
fi

say "Gracie Pi sync check (read-only)"
say "GitHub target: $(human_url "$SOURCE")   branch: $REF"
say ""

if [ -z "$CHOSEN" ]; then
  say "== 1. App folder =="
  if [ "$SERVICE_FOUND" = 1 ]; then
    say "  Service unit '$SERVICE': found"
    [ -n "$SVC_WD" ] && say "  WorkingDirectory: $SVC_WD"
    [ -n "$SVC_EXEC" ] && say "  ExecStart: $SVC_EXEC"
  else
    say "  Service unit '$SERVICE': not found with systemctl"
  fi
  say "  ERROR: Could not find a Gracie app folder (no server.py found)."
  say "  Run again with the folder path, for example:"
  say "    bash $0 /home/pi/homelab/gracie"
  exit 2
fi

local_ver="$(sed_ver "$CHOSEN/server.py")"
[ -n "$local_ver" ] || local_ver="unknown"

# ---------- 2) Git link state (read-only commands only)
GIT_LINKED=0
GIT_NOTE=""
GIT_BRANCH=""
GIT_HEAD=""
GIT_HEAD_SHORT=""
GIT_REMOTE=""
GIT_UPSTREAM=""
MOD_COUNT=0
UNT_COUNT=0

if [ -e "$CHOSEN/.git" ] || git -C "$CHOSEN" rev-parse --git-dir >/dev/null 2>&1; then
  top="$(git -C "$CHOSEN" rev-parse --show-toplevel 2>/dev/null || true)"
  if [ -n "$top" ] && [ "$(cd "$top" 2>/dev/null && pwd -P)" = "$CHOSEN" ]; then
    GIT_LINKED=1
  elif [ -n "$top" ]; then
    GIT_NOTE="inside another git repo at $top; not its own clone"
  fi
fi

if [ "$GIT_LINKED" = 1 ]; then
  GIT_BRANCH="$(git -C "$CHOSEN" symbolic-ref --short -q HEAD 2>/dev/null || true)"
  GIT_HEAD="$(git -C "$CHOSEN" rev-parse HEAD 2>/dev/null || true)"
  GIT_HEAD_SHORT="$(git -C "$CHOSEN" rev-parse --short HEAD 2>/dev/null || true)"
  GIT_REMOTE="$(git -C "$CHOSEN" remote get-url origin 2>/dev/null || true)"
  if [ -z "$GIT_REMOTE" ]; then
    first_remote="$(git -C "$CHOSEN" remote 2>/dev/null | head -n 1 || true)"
    [ -n "$first_remote" ] && GIT_REMOTE="$(git -C "$CHOSEN" remote get-url "$first_remote" 2>/dev/null || true)"
  fi
  GIT_UPSTREAM="$(git -C "$CHOSEN" rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null || true)"
  status_out="$(git -C "$CHOSEN" status --porcelain --untracked-files=normal 2>/dev/null || true)"
  if [ -n "$status_out" ]; then
    MOD_COUNT="$(printf '%s\n' "$status_out" | awk '$0 !~ /^\?\?/ {n++} END {print n+0}')"
    UNT_COUNT="$(printf '%s\n' "$status_out" | awk '$0 ~ /^\?\?/ {n++} END {print n+0}')"
  fi
elif [ -e "$CHOSEN/.git" ] && [ -z "$GIT_NOTE" ]; then
  err="$(git -C "$CHOSEN" rev-parse --show-toplevel 2>&1 >/dev/null || true)"
  [ -n "$err" ] && GIT_NOTE="git could not read it: $(printf '%s' "$err" | head -n 1)"
fi

# ---------- 3) Temporary clean copy from GitHub, then compare
CLONE_OK=0
CLONE_MSG=""
clone_repo() {
  git clone --quiet --no-hardlinks --single-branch --branch "$REF" "$1" "$TMP/repo" 2>"$TMP/clone.err"
}

if command -v git >/dev/null 2>&1; then
  TMP="$(mktemp -d "${TMPDIR:-/tmp}/gracie-check.XXXXXX" 2>/dev/null || true)"
  if [ -n "$TMP" ]; then
    if clone_repo "$SOURCE"; then CLONE_OK=1; fi
    if [ "$CLONE_OK" = 0 ] && [ "$GIT_LINKED" = 1 ] && [ -n "$GIT_REMOTE" ] && [ "$(norm_url "$GIT_REMOTE")" != "$(norm_url "$SOURCE")" ]; then
      rm -rf "$TMP/repo"
      if clone_repo "$GIT_REMOTE"; then CLONE_OK=1; fi
    fi
    if [ "$CLONE_OK" = 0 ]; then
      rm -rf "$TMP/repo"
      CLONE_MSG="$(head -n 1 "$TMP/clone.err" 2>/dev/null | sed -e 's|://[^/@]*@|://|g')"
      [ -n "$CLONE_MSG" ] || CLONE_MSG="git clone failed"
    fi
  else
    CLONE_MSG="could not create a temporary folder under /tmp"
  fi
else
  CLONE_MSG="git is not installed"
fi

GH_VER=""
FILE_COUNT=0
SAME_COUNT=0
declare -a CHANGED=() MISSING=() EXTRAS=()
declare -A TRACKED=()
REL_TEXT=""

if [ "$CLONE_OK" = 1 ]; then
  GH_VER="$(sed_ver "$TMP/repo/server.py")"
  [ -n "$GH_VER" ] || GH_VER="unknown"
  while IFS= read -r -d '' f; do
    TRACKED["$f"]=1
    FILE_COUNT=$((FILE_COUNT + 1))
    if [ ! -e "$CHOSEN/$f" ]; then
      MISSING+=("$f")
    elif [ -f "$CHOSEN/$f" ] || [ -L "$CHOSEN/$f" ]; then
      if cmp -s "$TMP/repo/$f" "$CHOSEN/$f"; then SAME_COUNT=$((SAME_COUNT + 1)); else CHANGED+=("$f"); fi
    else
      CHANGED+=("$f")
    fi
  done < <(git -C "$TMP/repo" ls-files -z 2>/dev/null)

  while IFS= read -r -d '' p; do
    rel="${p#./}"
    [ -n "${TRACKED[$rel]:-}" ] && continue
    case "$rel" in
      .env.example) ;;
      .env|.env.*|*/.env|*/.env.*) continue ;;
      *.db|*.db-shm|*.db-wal|*.sqlite|*.log|*.pyc|*.bak|*.orig) continue ;;
      .git|.git/*|__pycache__/*|*/__pycache__/*|.venv/*|venv/*|.pytest_cache/*|node_modules/*|uploads/*) continue ;;
      .DS_Store|Thumbs.db|*/.DS_Store|*/Thumbs.db) continue ;;
    esac
    EXTRAS+=("$rel")
  done < <(cd "$CHOSEN" && find . \( -name .git -o -name __pycache__ -o -name .venv -o -name venv -o -name node_modules -o -name .pytest_cache \) -prune -o \( -type f -o -type l \) -print0 2>/dev/null)
  if [ "${#EXTRAS[@]}" -gt 0 ]; then
    mapfile -t EXTRAS < <(printf '%s\n' "${EXTRAS[@]}" | LC_ALL=C sort)
  fi

  if [ "$GIT_LINKED" = 1 ] && [ -n "$GIT_HEAD" ]; then
    if git -C "$TMP/repo" cat-file -e "${GIT_HEAD}^{commit}" 2>/dev/null; then
      counts="$(git -C "$TMP/repo" rev-list --left-right --count "HEAD...${GIT_HEAD}" 2>/dev/null || true)"
      if [ -n "$counts" ]; then
        behind="${counts%%[[:space:]]*}"
        ahead="${counts##*[[:space:]]}"
        if [ "$behind" = 0 ] && [ "$ahead" = 0 ]; then
          REL_TEXT="same commit as GitHub $REF"
        else
          REL_TEXT="$behind commit(s) behind GitHub $REF, $ahead local commit(s) not on GitHub"
        fi
      fi
    else
      REL_TEXT="local commit $GIT_HEAD_SHORT is not in GitHub $REF history"
    fi
  fi
fi

# ---------- Print the report
say "== 1. App folder =="
if [ "$SERVICE_FOUND" = 1 ]; then
  say "  Service unit '$SERVICE': found"
  [ -n "$SVC_WD" ] && say "  WorkingDirectory: $SVC_WD"
  [ -n "$SVC_EXEC" ] && say "  ExecStart: $SVC_EXEC"
else
  say "  Service unit '$SERVICE': not found (systemctl unavailable or unit missing)"
fi
say "  Folder: $CHOSEN"
say "  Found via: $CHOSEN_WHY"
say "  Local version in server.py: $local_ver"
if [ "${#CAND_DIR[@]}" -gt 1 ]; then
  say "  Other folders found:"
  for i in "${!CAND_DIR[@]}"; do
    [ "${CAND_DIR[$i]}" = "$CHOSEN" ] && continue
    say "    - ${CAND_DIR[$i]} (${CAND_WHY[$i]})"
  done
fi

say ""
say "== 2. Git link =="
if [ "$GIT_LINKED" = 1 ]; then
  say "  Linked to git: YES (its own .git)"
  if [ -n "$GIT_REMOTE" ]; then
    say "  Remote origin: $(human_url "$GIT_REMOTE")"
    if [ "$(norm_url "$GIT_REMOTE")" = "$(norm_url "$SOURCE")" ]; then
      say "  Remote match: YES, points at the GitHub repo"
    else
      say "  Remote match: NO, points somewhere else"
    fi
  else
    say "  Remote origin: (none)"
  fi
  if [ -n "$GIT_BRANCH" ]; then
    say "  Branch: $GIT_BRANCH (commit $GIT_HEAD_SHORT)"
  else
    say "  Branch: detached HEAD at $GIT_HEAD_SHORT (not on a branch)"
  fi
  say "  Upstream branch: ${GIT_UPSTREAM:-none}"
  if [ "$MOD_COUNT" = 0 ] && [ "$UNT_COUNT" = 0 ]; then
    say "  Working tree: clean"
  else
    say "  Working tree: $MOD_COUNT modified/staged file(s), $UNT_COUNT untracked file(s)"
  fi
else
  say "  Linked to git: NO"
  if [ -n "$GIT_NOTE" ]; then say "  Note: $GIT_NOTE"; else say "  It is a plain folder (no .git here)."; fi
fi
if command -v systemctl >/dev/null 2>&1; then
  timer_en="$(systemctl is-enabled gracie-update.timer 2>/dev/null || true)"
  timer_ac="$(systemctl is-active gracie-update.timer 2>/dev/null || true)"
  if [ -z "$timer_en" ] && [ -z "$timer_ac" ]; then
    say "  Auto-update timer: unknown (systemctl not answering)"
  else
    case "$timer_en $timer_ac" in
      *not-found*) say "  Auto-update timer: not installed" ;;
      *) say "  Auto-update timer (gracie-update.timer): enabled=${timer_en:-unknown}, active=${timer_ac:-unknown}" ;;
    esac
  fi
fi
if [ "$CLONE_OK" = 1 ] && [ "$GIT_LINKED" = 1 ] && [ -n "$REL_TEXT" ]; then
  say "  Compared with GitHub $REF: $REL_TEXT"
fi

say ""
say "== 3. Files that differ from GitHub $REF =="
if [ "$CLONE_OK" != 1 ]; then
  say "  Could not download a clean copy of GitHub $REF: $CLONE_MSG"
  say "  Check the network and the branch name (GRACIE_CHECK_REF), then run it again."
else
  say "  GitHub $REF version: $GH_VER   Files in GitHub: $FILE_COUNT"
  if [ "${#CHANGED[@]}" = 0 ] && [ "${#MISSING[@]}" = 0 ]; then
    say "  All $SAME_COUNT files match GitHub exactly."
  else
    say "  Same: $SAME_COUNT   Changed: ${#CHANGED[@]}   Missing locally: ${#MISSING[@]}"
  fi
  if [ "${#CHANGED[@]}" -gt 0 ]; then
    say "  Changed locally (different content):"
    for f in "${CHANGED[@]}"; do say "    - $f"; done
  fi
  if [ "${#MISSING[@]}" -gt 0 ]; then
    say "  Missing locally (on GitHub $REF, not in this folder):"
    for f in "${MISSING[@]}"; do say "    - $f"; done
  fi
  if [ "${#EXTRAS[@]}" -gt 0 ]; then
    say "  Extra local files (not on GitHub $REF, not private data): ${#EXTRAS[@]}"
    shown=0
    for f in "${EXTRAS[@]}"; do
      shown=$((shown + 1))
      if [ "$shown" -le 40 ]; then say "    - $f"; fi
    done
    if [ "${#EXTRAS[@]}" -gt 40 ]; then say "    ... and $(( ${#EXTRAS[@]} - 40 )) more"; fi
  fi
fi

PRIV=()
[ -f "$CHOSEN/.env" ] && PRIV+=(".env")
for f in "$CHOSEN"/*.db "$CHOSEN"/*.sqlite; do [ -e "$f" ] && PRIV+=("$(basename "$f")"); done
[ -d "$CHOSEN/uploads" ] && PRIV+=("uploads/")
if [ "${#PRIV[@]}" -gt 0 ]; then
  say "  Private/runtime files kept on the Pi (not compared): ${PRIV[*]}"
fi

say ""
say "== Result =="
if [ "$GIT_LINKED" = 1 ] && [ -n "$GIT_BRANCH" ] && [ "$GIT_BRANCH" = "$REF" ] && [ "$MOD_COUNT" = 0 ]; then
  say "  Clean git clone on branch $REF. Its files are listed above."
else
  say "  Not a clean git clone on branch $REF. Keep this folder as a backup before any sync work."
fi
say "  Nothing in $CHOSEN was changed. The temporary GitHub copy under /tmp was removed."
if [ "$CLONE_OK" != 1 ]; then exit 2; fi
exit 0
