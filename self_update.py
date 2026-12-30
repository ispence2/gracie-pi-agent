"""Hands-off updates for Gracie running on the Pi.

The systemd timer installed by scripts/setup-gracie-update.sh is the first choice.
If that timer is missing, a server started by systemd checks GitHub every three
minutes itself and calls the same scripts/gracie-update.sh guardrails.

The script exits with code 10 after it has pulled, tested, and backed up new code.
This module then re-execs the server into the new code. No sudo or terminal is
needed for that path. Manual "Update now" runs use the same handshake, so every
update keeps the clean-tree, test, database-backup, and rollback checks.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

_LOCK = threading.RLock()
_RUNNING = {"on": False, "trigger": "", "started": 0.0}
_RESTARTING = False
_THREAD = None
_TIMER_LOCK = threading.Lock()
_TIMER_CACHE = {"at": 0.0, "value": {}}


def _env(name, default=""):
    for prefix in ("GRACIE_", "GABRIEL_"):
        value = os.environ.get(prefix + name)
        if value not in (None, ""):
            return value
    return default


def _env_from(env, name, default=""):
    for prefix in ("GRACIE_", "GABRIEL_"):
        value = env.get(prefix + name)
        if value not in (None, ""):
            return value
    return default


def branch_name(env=None):
    return _env_from(os.environ if env is None else env, "BRANCH", "main")


def _git(repo, args, timeout=8):
    try:
        p = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except Exception as exc:  # noqa: BLE001
        return 127, "", str(exc)


def repo_info(repo):
    info = {"repo": repo, "is_git": os.path.exists(os.path.join(repo, ".git")),
            "branch": "", "commit": "", "dirty": False}
    if not info["is_git"]:
        return info
    rc, branch, _ = _git(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
    if rc == 0:
        info["branch"] = branch
    rc, commit, _ = _git(repo, ["rev-parse", "--short", "HEAD"])
    if rc == 0:
        info["commit"] = commit
    rc, status, _ = _git(repo, ["status", "--porcelain", "--untracked-files=no"])
    info["dirty"] = rc == 0 and bool(status)
    return info


def _run_cmd(args, timeout=3):
    exe = args[0] if os.path.isabs(args[0]) else shutil.which(args[0])
    if not exe or not os.path.exists(exe):
        return None
    try:
        return subprocess.run([exe] + list(args[1:]), capture_output=True, text=True, timeout=timeout)
    except Exception:  # noqa: BLE001
        return None


def timer_status(force=False):
    now = time.time()
    with _TIMER_LOCK:
        if not force and _TIMER_CACHE["value"] and now - _TIMER_CACHE["at"] < 8:
            return dict(_TIMER_CACHE["value"])
    val = {"available": False, "active": False, "loaded": False, "service_result": ""}
    if os.path.isdir("/run/systemd/system"):
        p = _run_cmd(["systemctl", "show", "gracie-update.timer", "-p", "LoadState", "--value"])
        loaded = bool(p and p.returncode == 0 and (p.stdout or "").strip() == "loaded")
        val["available"] = loaded
        val["loaded"] = loaded
        if loaded:
            p = _run_cmd(["systemctl", "is-active", "--quiet", "gracie-update.timer"])
            val["active"] = bool(p and p.returncode == 0)
            p = _run_cmd(["systemctl", "show", "gracie-update.service", "-p", "Result", "--value"])
            if p and p.returncode == 0:
                val["service_result"] = (p.stdout or "").strip()
    with _TIMER_LOCK:
        _TIMER_CACHE.update(at=now, value=val)
    return dict(val)


def auto_decision(info, timer, env=None, branch=None):
    """Return (mode, message, automatic_updates_are_active)."""
    env = dict(os.environ) if env is None else env
    branch = branch or branch_name(env)
    if not info.get("is_git"):
        return "off", "Auto-update needs a git clone. Run scripts/migrate-pi-to-git.sh once.", False
    if info.get("branch") != branch:
        return "paused", "Automatic updates are paused: branch is '%s', not '%s'." % (
            info.get("branch") or "unknown", branch), False
    if info.get("dirty"):
        return "paused", "Automatic updates are paused: local file changes in the repo.", False
    if _env_from(env, "AUTO_UPDATE", "1") == "0":
        return "paused", "Automatic updates are turned off (GRACIE_AUTO_UPDATE=0).", False
    if timer and timer.get("active"):
        return "timer", "Automatic updates are on (Pi timer, every 3 minutes).", True
    if not (env.get("INVOCATION_ID") or env.get("JOURNAL_STREAM")):
        return "paused", "Built-in auto-update runs when Gracie starts under systemd. Use Update now after a merge.", False
    return "built-in", "Automatic updates are on (built in, every 3 minutes).", True


def _state_path(repo):
    override = _env("UPDATE_STATUS_FILE")
    if override:
        return override
    tag = hashlib.sha1(os.path.abspath(repo).encode("utf-8")).hexdigest()[:10]
    return os.path.join(tempfile.gettempdir(), "gracie-update-%s.json" % tag)


def _read_state(repo):
    try:
        with open(_state_path(repo), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:  # noqa: BLE001
        pass
    return {}


def _write_state(repo, data):
    path = _state_path(repo)
    try:
        folder = os.path.dirname(path) or "."
        fd, tmp = tempfile.mkstemp(prefix=".gracie-update-", suffix=".json", dir=folder)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def _run_problem(info, branch):
    if not info.get("is_git"):
        return "This folder is not a git clone, so updates cannot run here."
    if info.get("branch") != branch:
        return "Updates need the '%s' branch; the repo is on '%s'." % (branch, info.get("branch") or "unknown")
    if info.get("dirty"):
        return "Gracie has uncommitted local changes. Updates are paused so nothing is overwritten."
    return ""


def get_status(repo, version, running_commit=""):
    branch = branch_name()
    info = repo_info(repo)
    timer = timer_status()
    mode, message, auto_on = auto_decision(info, timer, branch=branch)
    with _LOCK:
        running = bool(_RUNNING["on"])
        trigger = _RUNNING["trigger"]
        restarting = bool(_RESTARTING)
    saved = _read_state(repo)
    last_check = saved.get("last_check")
    problem = _run_problem(info, branch)
    if running or restarting:
        run_reason = "An update is already running."
    else:
        run_reason = problem
    labels = {"timer": "System timer", "built-in": "Built in", "paused": "Paused", "off": "Off"}
    disk_commit = info.get("commit") or ""
    boot_commit = str(running_commit or "")
    return {
        "ok": True,
        "version": version,
        "repo": repo,
        "is_git": bool(info.get("is_git")),
        "branch": info.get("branch") or "",
        "commit": disk_commit,
        "running_commit": boot_commit,
        "code_changed": bool(disk_commit and boot_commit and disk_commit != boot_commit),
        "dirty": bool(info.get("dirty")),
        "under_systemd": bool(os.environ.get("INVOCATION_ID") or os.environ.get("JOURNAL_STREAM")),
        "mode": mode,
        "mode_label": labels.get(mode, mode),
        "auto": bool(auto_on),
        "message": message,
        "timer_active": bool(timer.get("active")),
        "timer_loaded": bool(timer.get("loaded")),
        "timer_result": timer.get("service_result") or "",
        "running": running,
        "trigger": trigger,
        "restarting": restarting,
        "can_run": not problem and not running and not restarting,
        "run_reason": run_reason,
        "last_check": float(last_check) if isinstance(last_check, (int, float)) else None,
        "last_result": str(saved.get("last_result") or ""),
        "last_error": str(saved.get("last_error") or ""),
    }


def _repo_version(repo):
    try:
        with open(os.path.join(repo, "server.py"), encoding="utf-8", errors="replace") as f:
            m = re.search(r'^VERSION\s*=\s*["\']([^"\']+)["\']', f.read(), re.M)
            return m.group(1) if m else ""
    except OSError:
        return ""


def _error_line(out):
    for line in reversed(out.splitlines()):
        if "ERROR:" in line:
            msg = line.split("ERROR:", 1)[1].strip()
            msg = re.sub(r"^\[gracie-update\]\s*", "", msg)
            return msg[:240]
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    return lines[-1][:240] if lines else ""


def _last_update_line(out):
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    for line in reversed(lines):
        if "[gracie-update]" in line:
            msg = line.split("] ", 1)[-1].strip()
            m = re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\s+(.*)$", msg)
            return m.group(1) if m else msg
    return lines[-1][:200] if lines else ""


def _worker(repo, version, on_restart, auto):
    global _RESTARTING
    try:
        env = dict(os.environ)
        env["GRACIE_REPO_DIR"] = repo
        env["GRACIE_SELF_RESTART"] = "1"
        env["GRACIE_PARENT_PID"] = str(os.getpid())
        env["GRACIE_BRANCH"] = branch_name()
        env.setdefault("GRACIE_UPDATE_STATUS_FILE", _state_path(repo))
        if auto:
            env["GRACIE_UPDATE_QUIET"] = "1"
        else:
            env["GRACIE_UPDATE_MANUAL"] = "1"
        script = _env("UPDATE_SCRIPT") or os.path.join(repo, "scripts", "gracie-update.sh")
        shell = "/bin/bash" if os.path.exists("/bin/bash") else "bash"
        p = subprocess.run([shell, script], cwd=repo, env=env, capture_output=True, text=True, timeout=600)
        out = ((p.stdout or "") + "\n" + (p.stderr or "")).strip()
        if out:
            text = "\n".join(out.splitlines()[-12:])
            print("[self-update] " + text.replace("\n", "\n[self-update] "), flush=True)
        if p.returncode == 10:
            new_version = _repo_version(repo) or version
            new_commit = repo_info(repo).get("commit") or ""
            tag = "v%s (%s)" % (new_version, new_commit) if new_commit else "v%s" % new_version
            # The detached watchdog started by the script confirms health after the re-exec
            # and writes the final result (or rolls back and writes the failure).
            if "stale app restart handed" in out:
                msg = "Restarted Gracie to load %s." % tag
            else:
                msg = "Updated to %s. Restarting now." % tag
            _write_state(repo, {"last_check": time.time(), "last_result": msg, "last_error": ""})
            with _LOCK:
                _RESTARTING = True
                _RUNNING["on"] = False
            time.sleep(0.6)
            try:
                on_restart()
            except Exception as exc:  # noqa: BLE001
                with _LOCK:
                    _RESTARTING = False
                msg = "Updated, but Gracie could not restart herself: %s" % str(exc)[:160]
                _write_state(repo, {"last_check": time.time(), "last_result": "Update failed", "last_error": msg})
                print("[self-update] ERROR: " + msg, flush=True)
            return
        if p.returncode == 0:
            line = _last_update_line(out)
            commit = repo_info(repo).get("commit") or ""
            if "another update is already running" in line:
                msg = "Another update is already running."
            elif "stale app restart" in line:
                msg = line or "Restarted Gracie."
            elif "already up to date" in line:
                msg = "Already up to date%s." % ((" (%s)" % commit) if commit else "")
            else:
                msg = line or "Update check finished."
            _write_state(repo, {"last_check": time.time(), "last_result": msg, "last_error": ""})
            return
        err = _error_line(out) or "Update failed (exit %s)." % p.returncode
        _write_state(repo, {"last_check": time.time(), "last_result": "Update failed", "last_error": err})
        print("[self-update] ERROR: " + err, flush=True)
    except subprocess.TimeoutExpired:
        err = "Update timed out after 10 minutes."
        _write_state(repo, {"last_check": time.time(), "last_result": "Update failed", "last_error": err})
        print("[self-update] ERROR: " + err, flush=True)
    except Exception as exc:  # noqa: BLE001
        err = "Update failed: %s" % str(exc)[:200]
        _write_state(repo, {"last_check": time.time(), "last_result": "Update failed", "last_error": err})
        print("[self-update] ERROR: " + err, flush=True)
    finally:
        with _LOCK:
            _RUNNING["on"] = False


def _spawn(repo, version, on_restart, auto):
    t = threading.Thread(target=_worker, args=(repo, version, on_restart, auto), name="gracie-self-update", daemon=True)
    t.start()
    return t


def trigger_update(repo, version, on_restart):
    """Start a manual update check. Returns (ok, message, http_status)."""
    info = repo_info(repo)
    problem = _run_problem(info, branch_name())
    with _LOCK:
        if _RUNNING["on"] or _RESTARTING:
            return False, "An update is already running.", 409
        if problem:
            return False, problem, 409
        _RUNNING.update(on=True, trigger="manual", started=time.time())
    _spawn(repo, version, on_restart, auto=False)
    return True, "Update started. Gracie tests the new code, then restarts.", 200


def auto_check_now(repo, version, on_restart):
    """Run one built-in update check when the systemd timer is not active."""
    info = repo_info(repo)
    timer = timer_status(force=True)
    mode, _, _ = auto_decision(info, timer, branch=branch_name())
    if mode != "built-in":
        return False
    with _LOCK:
        if _RUNNING["on"] or _RESTARTING:
            return False
        _RUNNING.update(on=True, trigger="auto", started=time.time())
    _spawn(repo, version, on_restart, auto=True)
    return True


def start_auto_update(repo, version, on_restart):
    """Start the background checker. Safe to call once from server.main()."""
    global _THREAD
    with _LOCK:
        if _THREAD and _THREAD.is_alive():
            return _THREAD
        try:
            delay = max(5.0, float(_env("UPDATE_START_DELAY", "60")))
            interval = max(30.0, float(_env("UPDATE_INTERVAL", "180")))
        except ValueError:
            delay, interval = 60.0, 180.0

        def loop():
            time.sleep(delay)
            while True:
                try:
                    auto_check_now(repo, version, on_restart)
                except Exception as exc:  # noqa: BLE001
                    print("[self-update] auto check failed: %s" % str(exc)[:160], flush=True)
                time.sleep(interval)

        _THREAD = threading.Thread(target=loop, name="gracie-auto-update", daemon=True)
        _THREAD.start()
        return _THREAD
