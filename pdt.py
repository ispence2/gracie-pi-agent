"""Diagnostic PDT: whole-Pi health and log scanner for Gracie's handheld PDT.

Read-only. Collects:
  - her app error_log table (server, chat, heartbeat, wake, free-time, updater errors)
  - failed tool calls, autonomy errors, and wake error events
  - service logs for gracie, gracie-mind, gracie-update, maid-bot (journalctl, syslog fallback)
  - system-wide journal errors (-p err) and kernel warnings (thermal, I/O, MMC, OOM, voltage)
  - failed systemd units
  - Docker container state (restarting, unhealthy, non-zero exit) and recent container errors
  - disk and inode usage, memory, swap, load average
  - Pi CPU temperature and power throttle flags (vcgencmd get_throttled)

Each scan is saved in `pdt_scans`; every distinct finding is tracked in
`pdt_issues` (first/last seen, count, open/resolved). With auto_queue=True the
scanner files or updates one bug ticket per problem area in the Builder Queue
(`builder_requests`) that Grok Bot reads.

Everything is redacted through error_log.redact before it is stored or returned.
"""
import glob
import json
import os
import re
import subprocess
from datetime import datetime

import error_log

LOG_SINCE = "-6 hours"
MAX_SCANS = 40
MAX_ISSUES = 250
MAX_STORED_FINDINGS = 80
MAX_OUT_FINDINGS = 30

SEV_RANK = {"critical": 0, "error": 1, "warning": 2}
AREA_ORDER = ["app", "system", "kernel", "systemd", "docker", "storage", "hardware", "tools", "autonomy"]
AREA_LABELS = {
    "app": "App & Service Logs",
    "system": "System Logs",
    "kernel": "Kernel & Hardware Logs",
    "systemd": "Systemd Units",
    "docker": "Docker Containers",
    "storage": "Disk & Memory",
    "hardware": "Pi Heat & Power",
    "tools": "Failed Tool Calls",
    "autonomy": "Autonomy & Wake",
}
FOCUS_AREAS = {
    "all": None,
    "app": ["app", "tools", "autonomy"],
    "services": ["app", "systemd", "docker"],
    "logs": ["app", "system", "kernel", "systemd", "docker"],
    "system": ["system", "kernel", "systemd", "docker", "hardware", "storage"],
    "kernel": ["kernel"],
    "hardware": ["hardware", "storage"],
    "storage": ["storage"],
    "docker": ["docker"],
    "tools": ["tools", "autonomy"],
    "autonomy": ["autonomy", "tools"],
}
# Coverage entries that must work; if one fails, the scan records a visible blind-spot warning.
REQUIRED_SOURCES = ("app_journal", "system_journal", "kernel_journal", "systemd", "app_error_log", "storage", "memory", "hardware")
COVERAGE_LABELS = {
    "app_journal": "service logs (journalctl)",
    "system_journal": "system-wide journal errors",
    "kernel_journal": "kernel log",
    "systemd": "systemd unit state",
    "app_error_log": "app error_log table",
    "storage": "disk usage",
    "memory": "memory status",
    "hardware": "CPU temperature",
}

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_ERR_LINE_RE = re.compile(r"(?i)(\btraceback\b|\b[A-Za-z_]+(?:error|exception)\b|\b(?:error|exception|critical|fatal|panic|segfault)\b|\bfailed\b|\" 5\d\d )")
_STRONG_ERR_RE = re.compile(r"(?i)(\btraceback\b|\b[A-Za-z_]+(?:error|exception)\b|\b(?:error|exception|critical|fatal|panic|segfault)\b|\bfailed\b|out of memory|oom-kill)")
_TRACE_RE = re.compile(r"(?i)(traceback|exception|keyerror|typeerror|attributeerror|valueerror|runtimeerror|oserror)")
_SKIP_RE = re.compile(r"(?i)(connection refused|connection reset by peer|timed out|timeout|name or service not known|"
                      r"temporary failure in name resolution|no route to host|network is unreachable|rate limit|quota exceeded|"
                      r"too many requests|max retries exceeded)")
_KERNEL_RE = re.compile(r"(?i)(under-?voltage|throttl|thermal|overheat|temperature|i/o error|ext4|btrfs|mmc|out of memory|"
                        r"oom|killed process|hung task|soft lockup|watchdog|read-only|remount|hardware error|machine check|"
                        r"segfault|failed|error|corrupt)")
_KERNEL_CRIT_RE = re.compile(r"(?i)(i/o error|ext4-fs error|remount.*read-only|hardware error|machine check|out of memory|"
                             r"oom-kill|killed process|soft lockup|hung task|panic|segfault)")
_KERNEL_ERR_RE = re.compile(r"(?i)(error|fail|fault|corrupt|under-?voltage|throttl|thermal|overheat|timeout|timed out|hung|lockup)")
_TS_RE = re.compile(r"^(\S+)\s+(\S+)\s+([^\s:\[]+)(?:\[(\d+)\])?:\s?(.*)$")
_THROTTLE_BITS = [
    (0, "under-voltage now", True), (1, "ARM frequency capped now", True), (2, "throttled now", True),
    (3, "soft temperature limit now", True), (16, "under-voltage occurred", False),
    (17, "ARM frequency capping occurred", False), (18, "throttling occurred", False),
    (19, "soft temperature limit occurred", False),
]


class _PdtUnavailable(Exception):
    pass


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _app_version():
    try:
        import server
        return str(getattr(server, "VERSION", "") or "")
    except Exception:
        return ""


def _default_run(cmd, timeout=6):
    """Run a read-only command. Returns (returncode, stdout, stderr). Never raises."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except FileNotFoundError:
        return 127, "", "not installed"
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    except Exception as e:  # noqa: BLE001
        return 126, "", str(e)[:140]


def _clean(text, limit=240):
    s = _ANSI_RE.sub("", str(text or ""))
    s = " ".join(s.split())
    return error_log.redact(s)[:limit]


def _finding(severity, area, source, summary, detail="", fingerprint=None, at=""):
    summary = _clean(summary, 240)
    detail = _clean(detail, 500)
    if severity not in SEV_RANK:
        severity = "warning"
    fp = fingerprint or error_log.make_fingerprint("pdt:%s:%s" % (area, source), severity, summary)
    return {"severity": severity, "area": area, "source": source, "summary": summary, "detail": detail,
            "fingerprint": fp, "at": at or now_str()}


def _cov(source, area, ok, note=""):
    return {"source": source, "area": area, "ok": bool(ok), "note": _clean(note, 160)}


def _noise_line(line):
    return bool(_SKIP_RE.search(line)) and not _TRACE_RE.search(line)


def _tail(path, max_bytes=64000):
    with open(path, "rb") as f:
        try:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
        except OSError:
            f.seek(0)
        return f.read().decode("utf-8", "replace")


def default_units():
    """Pick the app unit that is really running, not just whichever unit file exists."""
    app = ""
    for cand in ("gracie", "gabriel"):
        rc, _out, _err = _default_run(["systemctl", "is-active", "--quiet", cand], 2)
        if rc == 0:
            app = cand
            break
    if not app:
        for cand in ("gracie", "gabriel"):
            rc, out, _err = _default_run(["systemctl", "show", "-p", "LoadState", "--value", cand], 2)
            if rc == 0 and out.strip() == "loaded":
                app = cand
                break
    if not app:
        app = "gracie" if os.path.exists("/etc/systemd/system/gracie.service") else "gabriel"
    return [app, "gracie-mind", "gracie-update", "maid-bot"]


# --------------------------------------------------------------------------- collectors
def collect_db(db_fn):
    """Read her central error_log, failed tools, autonomy errors, and wake error events."""
    findings, coverage = [], []
    try:
        error_log.init_error_db(db_fn)
        with db_fn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT id, fingerprint, source, kind, message, traceback, context, count, last_at FROM error_log "
                "WHERE last_at >= datetime('now','localtime','-1 day') OR reported_at IS NULL ORDER BY last_at DESC LIMIT 15"
            ).fetchall()]
            total_24h = int(c.execute(
                "SELECT COUNT(*) FROM error_log WHERE last_at >= datetime('now','localtime','-1 day')"
            ).fetchone()[0])
            unreported = int(c.execute("SELECT COUNT(*) FROM error_log WHERE reported_at IS NULL").fetchone()[0])
        for r in rows:
            tb_lines = [x for x in str(r.get("traceback") or "").splitlines() if x.strip()]
            detail = " | ".join(tb_lines[-3:]) if tb_lines else (r.get("context") or "")
            if r.get("context") and tb_lines:
                detail = (r.get("context") or "") + " | " + detail
            findings.append(_finding(
                "error", "app", "error_log:" + str(r.get("source") or "error"),
                "%s error (%dx): %s" % (r.get("source") or "app", int(r.get("count") or 1), r.get("message") or r.get("kind") or ""),
                detail, fingerprint="errlog:" + str(r.get("fingerprint") or r.get("id")), at=str(r.get("last_at") or ""),
            ))
        coverage.append(_cov("app_error_log", "app", True,
                             "%d error row(s) in the last 24h, %d unreported" % (total_24h, unreported)))
    except Exception as e:  # noqa: BLE001
        coverage.append(_cov("app_error_log", "app", False, "error_log unreadable: %s" % str(e)[:100]))

    # Failed tool calls (last 24 hours, grouped by tool).
    try:
        with db_fn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT tool_name, COUNT(*) AS n, MAX(created_at) AS last_at, MAX(summary) AS sample "
                "FROM tool_audit_log WHERE ok=0 AND created_at >= datetime('now','localtime','-24 hours') "
                "GROUP BY tool_name ORDER BY n DESC LIMIT 8"
            ).fetchall()]
        for r in rows:
            findings.append(_finding(
                "error", "tools", "tool:" + str(r.get("tool_name") or "unknown"),
                "Tool %s failed %dx: %s" % (r.get("tool_name") or "unknown", int(r.get("n") or 1), r.get("sample") or ""),
                "last failure: %s" % (r.get("last_at") or ""),
                fingerprint=error_log.make_fingerprint("pdt:tools:" + str(r.get("tool_name") or ""), "failed", str(r.get("sample") or "")),
                at=str(r.get("last_at") or ""),
            ))
        coverage.append(_cov("tool_audit_log", "tools", True, "%d tool(s) with failures in 24h" % len(rows)))
    except Exception as e:  # noqa: BLE001
        coverage.append(_cov("tool_audit_log", "tools", False, "tool audit unreadable: %s" % str(e)[:100]))

    # Autonomy errors.
    try:
        with db_fn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT kind, substr(detail,1,220) AS detail, created_at FROM autonomy_log "
                "WHERE decision='ERROR' AND created_at >= datetime('now','localtime','-24 hours') ORDER BY id DESC LIMIT 8"
            ).fetchall()]
        for r in rows:
            findings.append(_finding(
                "error", "autonomy", "autonomy:" + str(r.get("kind") or "log"),
                "Autonomy error (%s): %s" % (r.get("kind") or "unknown", r.get("detail") or ""),
                "at %s" % (r.get("created_at") or ""),
                at=str(r.get("created_at") or ""),
            ))
        coverage.append(_cov("autonomy_log", "autonomy", True, "%d autonomy error(s) in 24h" % len(rows)))
    except Exception as e:  # noqa: BLE001
        coverage.append(_cov("autonomy_log", "autonomy", False, "autonomy_log unreadable: %s" % str(e)[:100]))

    # Wake error events (tool errors, failed wakes, failed results).
    try:
        with db_fn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT kind, substr(detail,1,220) AS detail, created_at FROM world_events "
                "WHERE kind IN ('error','tool_error','wake_error') "
                "AND created_at >= datetime('now','localtime','-24 hours') ORDER BY id DESC LIMIT 8"
            ).fetchall()]
        for r in rows:
            findings.append(_finding(
                "error", "autonomy", "wake_event:" + str(r.get("kind") or "error"),
                "Wake error event: %s" % (r.get("detail") or ""),
                "at %s" % (r.get("created_at") or ""),
                at=str(r.get("created_at") or ""),
            ))
        coverage.append(_cov("world_events", "autonomy", True, "%d error event(s) in 24h" % len(rows)))
    except Exception as e:  # noqa: BLE001
        coverage.append(_cov("world_events", "autonomy", False, "world_events unreadable: %s" % str(e)[:100]))
    return findings, coverage


def _scan_lines(lines, area, unit, max_findings=8):
    out, seen = [], {}
    for raw in lines:
        line = _clean(raw, 500)
        if not line or not _ERR_LINE_RE.search(line) or _noise_line(line):
            continue
        if "traceback (most recent call last)" in line.lower():
            continue  # the exception line below it carries the real detail
        m = _TS_RE.match(raw.strip())
        msg = m.group(5) if m else raw
        msg_clean = _clean(msg, 300)
        fp = error_log.make_fingerprint("pdt:%s:%s" % (area, unit), "log", msg_clean)
        if fp in seen:
            seen[fp]["count"] += 1
            if msg_clean not in seen[fp]["detail"] and len(seen[fp]["detail"]) < 420:
                seen[fp]["detail"] = (seen[fp]["detail"] + " | " + msg_clean[:180]).strip(" |")
            continue
        sev = "critical" if (area == "kernel" and _KERNEL_CRIT_RE.search(msg_clean)) else "error"
        f = _finding(sev, area, unit, "%s: %s" % (unit, msg_clean), msg_clean, fingerprint=fp)
        f["count"] = 1
        seen[fp] = f
        out.append(f)
    out.sort(key=lambda f: -int(f.get("count") or 1))
    return out[:max_findings]


def collect_app_journals(run, units, log_dir="/var/log"):
    """Read service logs for her app, mind daemon, updater, and Maid Bot."""
    findings, coverage, failed = [], [], []
    ok_units, empty_units = [], []
    for unit in units:
        rc, out, err = run(["journalctl", "-u", unit, "-n", "200", "--no-pager", "-o", "short-iso"], 6)
        if rc != 0:
            failed.append("%s: %s" % (unit, _clean(err or out or ("rc=%d" % rc), 60)))
            continue
        lines = out.splitlines()
        if not any(ln.strip() and "-- No entries --" not in ln for ln in lines):
            # journalctl exits 0 with "-- No entries --" for a missing or silent unit;
            # do not report that as readable app logs.
            empty_units.append(unit)
            continue
        ok_units.append(unit)
        findings += _scan_lines(lines, "app", unit, max_findings=6)
    if ok_units:
        note = "units: " + ", ".join(ok_units)
        if empty_units:
            note += "; no entries: " + ", ".join(empty_units)
        if failed:
            note += "; skipped: " + "; ".join(failed)[:160]
        coverage.append(_cov("app_journal", "app", True, note))
        return findings, coverage
    # Fallback for hosts without readable journalctl: tail classic log files.
    files_read = []
    for name in ("syslog", "messages", "kern.log"):
        path = os.path.join(log_dir, name)
        try:
            if os.path.isfile(path):
                text = _tail(path)
                files_read.append(name)
                findings += _scan_lines(text.splitlines()[-400:], "app", "file:" + name, max_findings=6)
        except Exception:  # noqa: BLE001
            continue
    if files_read:
        coverage.append(_cov("app_journal", "app", True,
                             "journalctl unavailable (%s); read %s" % ("; ".join(failed)[:80], ", ".join(files_read))))
    else:
        note = "; ".join(failed)[:120] if failed else ("no log entries for: " + ", ".join(empty_units)[:120] if empty_units else "no readable log source")
        coverage.append(_cov("app_journal", "app", False, "journalctl gave no usable output (%s) and no fallback log file was readable" % note))
    return findings, coverage


def collect_system_journal(run, skip_idents=()):
    """Every unit's error-level journal lines, grouped by process name."""
    rc, out, err = run(["journalctl", "-p", "err", "--since", LOG_SINCE, "-n", "120", "--no-pager", "-o", "short-iso"], 8)
    if rc != 0:
        return [], [_cov("system_journal", "system", False, (_clean(err or out, 110) or ("rc=%d" % rc)))]
    skip = {str(x).lower() for x in skip_idents}
    groups = {}
    for raw in out.splitlines():
        line = _clean(raw, 500)
        if not line or "-- No entries --" in line or _noise_line(line):
            continue
        m = _TS_RE.match(raw.strip())
        ts, ident, msg = "", "journal", raw.strip()
        if m:
            ts, ident, msg = m.group(1), m.group(3), m.group(5)
        if ident.lower() in skip or ident.lower() == "kernel":
            continue
        msg_clean = _clean(msg, 260)
        fp = error_log.make_fingerprint("pdt:system:%s" % ident, "log", msg_clean)
        g = groups.get(fp)
        if not g:
            g = _finding("error", "system", "journal:" + ident, "%s: %s" % (ident, msg_clean), _clean(raw, 300), fingerprint=fp)
            g["count"] = 0
            g["_lines"] = []
            groups[fp] = g
        g["count"] += 1
        if len(g["_lines"]) < 3:
            g["_lines"].append(_clean((ts + " " if ts else "") + msg, 150))
    findings = list(groups.values())
    for f in findings:
        lines = f.pop("_lines", [])
        if lines:
            f["detail"] = " | ".join(lines)[:480]
        if int(f.get("count") or 0) > 1:
            f["summary"] = _clean(f["summary"] + " (x%d)" % f["count"], 240)
    findings.sort(key=lambda f: -int(f.get("count") or 1))
    findings = findings[:10]
    coverage = [_cov("system_journal", "system", True, "%d error group(s) across all units" % len(findings))]
    return findings, coverage


def collect_kernel_journal(run):
    """Kernel warnings: heat, voltage, MMC/SD, I/O, filesystem, OOM, lockups."""
    rc, out, err = run(["journalctl", "-k", "-p", "warning", "--since", LOG_SINCE, "-n", "80", "--no-pager", "-o", "short-iso"], 8)
    if rc != 0:
        return [], [_cov("kernel_journal", "kernel", False, (_clean(err or out, 110) or ("rc=%d" % rc)))]
    groups = {}
    for raw in out.splitlines():
        line = _clean(raw, 500)
        if not line or "-- No entries --" in line:
            continue
        m = _TS_RE.match(raw.strip())
        msg = m.group(5) if m else raw.strip()
        msg_clean = _clean(msg, 300)
        if not _KERNEL_RE.search(msg_clean):
            continue
        fp = error_log.make_fingerprint("pdt:kernel:log", "kernel", msg_clean)
        g = groups.get(fp)
        if not g:
            sev = "critical" if _KERNEL_CRIT_RE.search(msg_clean) else ("error" if _KERNEL_ERR_RE.search(msg_clean) else "warning")
            g = _finding(sev, "kernel", "kernel", "Kernel: %s" % msg_clean, _clean(raw, 320), fingerprint=fp)
            g["count"] = 0
            groups[fp] = g
        g["count"] += 1
    findings = list(groups.values())
    for f in findings:
        if int(f.get("count") or 0) > 1:
            f["summary"] = _clean(f["summary"] + " (x%d)" % f["count"], 240)
    findings.sort(key=lambda f: (SEV_RANK.get(f["severity"], 2), -int(f.get("count") or 1)))
    findings = findings[:8]
    coverage = [_cov("kernel_journal", "kernel", True, "%d kernel warning group(s) in %s" % (len(findings), LOG_SINCE))]
    return findings, coverage


def collect_systemd(run):
    rc, out, err = run(["systemctl", "--failed", "--no-legend", "--plain", "--no-pager"], 6)
    if rc != 0:
        return [], [_cov("systemd", "systemd", False, (_clean(err or out, 110) or ("rc=%d" % rc)))]
    findings = []
    for raw in out.splitlines():
        line = _clean(raw, 240)
        if not line or line.lower().startswith("0 loaded units"):
            continue
        parts = line.split()
        unit = parts[0]
        desc = line[len(unit):].strip()
        findings.append(_finding("error", "systemd", "systemd", "Failed unit: %s" % unit, desc,
                                 fingerprint=error_log.make_fingerprint("pdt:systemd:failed", "unit", unit)))
    findings = findings[:12]
    coverage = [_cov("systemd", "systemd", True, "%d failed unit(s)" % len(findings))]
    return findings, coverage


def collect_docker(run):
    """Container state and recent container error lines."""
    rc, out, err = run(["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}\t{{.Image}}"], 8)
    if rc != 0:
        return [], [_cov("docker", "docker", False, "docker unavailable: " + (_clean(err or out, 90) or ("rc=%d" % rc)))]
    findings, running = [], []
    for raw in out.splitlines():
        parts = [p.strip() for p in raw.split("\t")]
        if len(parts) < 2 or not parts[0]:
            continue
        name, status = parts[0], parts[1]
        sl = status.lower()
        fp = None
        if "unhealthy" in sl:
            findings.append(_finding("error", "docker", "docker:" + name, "Container %s is unhealthy (%s)" % (name, status),
                                     "image: " + (parts[2] if len(parts) > 2 else "?"), fingerprint=error_log.make_fingerprint("pdt:docker:health", "container", name)))
        elif "restarting" in sl:
            m = re.search(r"restarting\s*\((\d+)\)", sl)
            findings.append(_finding("error", "docker", "docker:" + name,
                                     "Container %s keeps restarting%s (%s)" % (name, (" x" + m.group(1)) if m else "", status),
                                     "image: " + (parts[2] if len(parts) > 2 else "?"), fingerprint=error_log.make_fingerprint("pdt:docker:restart", "container", name)))
        elif sl.startswith(("exited", "dead")):
            m = re.search(r"exited\s*\((\d+)\)", sl)
            code = int(m.group(1)) if m else 1
            if code != 0:
                findings.append(_finding("error", "docker", "docker:" + name,
                                         "Container %s exited with code %d (%s)" % (name, code, status),
                                         "image: " + (parts[2] if len(parts) > 2 else "?"), fingerprint=error_log.make_fingerprint("pdt:docker:exit", "container", "%s:%d" % (name, code))))
        if sl.startswith("up"):
            running.append(name)
    for name in running[:6]:
        lrc, lout, lerr = run(["docker", "logs", "--since", "6h", "--tail", "40", name], 4)
        text = (lout or "") + "\n" + (lerr or "")
        err_lines = []
        for ln in text.splitlines():
            cl = _clean(ln, 400)
            if cl and _STRONG_ERR_RE.search(cl) and not _noise_line(cl):
                if "traceback (most recent call last)" not in cl.lower():
                    err_lines.append(cl)
        if err_lines:
            sample = err_lines[-1][:160]
            findings.append(_finding("error", "docker", "docker:" + name,
                                     "Container %s: %d error line(s), latest: %s" % (name, len(err_lines), sample),
                                     " | ".join(err_lines[-3:])[:460],
                                     fingerprint=error_log.make_fingerprint("pdt:docker:logs:" + name, "log", sample),
                                     at=now_str()))
    findings = findings[:14]
    coverage = [_cov("docker", "docker", True, "%d running container(s) checked, %d finding(s)" % (len(running), len(findings)))]
    return findings, coverage


def collect_storage(run, proc_root="/proc"):
    """Disk and inode usage, memory, swap, load average."""
    findings, coverage = [], []
    rrc, out, err = run(["df", "-P", "-k"], 5)
    if rrc != 0:
        coverage.append(_cov("storage", "storage", False, "df failed: " + (_clean(err or out, 90) or ("rc=%d" % rrc))))
    else:
        n = 0
        for line in out.splitlines()[1:]:
            parts = line.split()
            if len(parts) < 6:
                continue
            fs, blocks, avail, cap, mount = parts[0], parts[1], parts[3], parts[4].rstrip("%"), parts[5]
            if fs in ("tmpfs", "devtmpfs", "udev", "squashfs") or mount.startswith("/snap"):
                continue
            try:
                pct, b, av = int(cap), int(blocks), int(avail)
            except ValueError:
                continue
            if pct >= 95:
                sev = "critical"
            elif pct >= 90:
                sev = "error"
            elif pct >= 82:
                sev = "warning"
            else:
                continue
            n += 1
            findings.append(_finding(sev, "storage", "df", "Disk %s is %d%% full (%.1f GB free of %.1f GB)" % (mount, pct, av / 1048576.0, b / 1048576.0),
                                     "filesystem %s, %d%% used" % (fs, pct), fingerprint=error_log.make_fingerprint("pdt:storage:disk", "usage", mount)))
        # Inode usage
        irc, iout, _ierr = run(["df", "-P", "-i"], 5)
        if irc == 0:
            for line in iout.splitlines()[1:]:
                parts = line.split()
                if len(parts) < 6:
                    continue
                fs, cap, mount = parts[0], parts[4].rstrip("%"), parts[5]
                if fs in ("tmpfs", "devtmpfs", "udev", "squashfs") or mount.startswith("/snap"):
                    continue
                try:
                    pct = int(cap)
                except ValueError:
                    continue
                if pct >= 95:
                    sev = "critical"
                elif pct >= 90:
                    sev = "error"
                elif pct >= 85:
                    sev = "warning"
                else:
                    continue
                n += 1
                findings.append(_finding(sev, "storage", "df-inodes", "Inodes on %s are %d%% used" % (mount, pct),
                                         "filesystem %s" % fs, fingerprint=error_log.make_fingerprint("pdt:storage:inodes", "usage", mount)))
        coverage.append(_cov("storage", "storage", True, "disk and inode usage checked"))

    # Memory, swap, load.
    try:
        mem = {}
        with open(os.path.join(proc_root, "meminfo"), encoding="utf-8", errors="replace") as f:
            for ln in f:
                k, _, rest = ln.partition(":")
                bits = rest.split()
                if bits and bits[0].isdigit():
                    mem[k.strip()] = int(bits[0])  # kB
        total, avail = mem.get("MemTotal", 0), mem.get("MemAvailable", 0)
        if total > 0:
            free_pct = 100.0 * avail / total
            if free_pct < 6:
                sev = "critical"
            elif free_pct < 10:
                sev = "error"
            elif free_pct < 15:
                sev = "warning"
            else:
                sev = ""
            if sev:
                findings.append(_finding(sev, "storage", "memory", "Low memory: %.0f MB available of %.1f GB (%.1f%% free)" % (avail / 1024.0, total / 1048576.0, free_pct),
                                         "MemAvailable=%d kB, MemTotal=%d kB" % (avail, total), fingerprint=error_log.make_fingerprint("pdt:storage:memory", "low", "mem")))
            st, sf = mem.get("SwapTotal", 0), mem.get("SwapFree", 0)
            if st > 0 and (100.0 * (st - sf) / st) >= 90:
                findings.append(_finding("warning", "storage", "swap", "Swap is %.0f%% used" % (100.0 * (st - sf) / st),
                                         "SwapTotal=%d kB, SwapFree=%d kB" % (st, sf), fingerprint=error_log.make_fingerprint("pdt:storage:swap", "full", "swap")))
        # Load average vs cores.
        cores = os.cpu_count() or 1
        try:
            with open(os.path.join(proc_root, "loadavg"), encoding="utf-8") as lf:
                la1 = float(lf.read().split()[0])
            if la1 > cores * 2:
                findings.append(_finding("warning", "storage", "loadavg", "High load average: %.1f on %d core(s)" % (la1, cores),
                                         "1-minute load from %s/loadavg" % proc_root, fingerprint=error_log.make_fingerprint("pdt:storage:load", "high", "loadavg")))
        except Exception:  # noqa: BLE001
            pass
        coverage.append(_cov("memory", "storage", True, "%.1f%% memory free" % (100.0 * avail / total) if total else "memory info read"))
    except Exception as e:  # noqa: BLE001
        coverage.append(_cov("memory", "storage", False, "meminfo unreadable: " + str(e)[:90]))
    return findings, coverage


def collect_hardware(run, sys_root="/sys"):
    """Pi CPU temperature, power/throttle flags."""
    findings, coverage = [], []
    temp_c = None
    temps = []
    for path in sorted(glob.glob(os.path.join(sys_root, "class", "thermal", "thermal_zone*", "temp"))):
        try:
            with open(path, encoding="utf-8") as f:
                raw = f.read().strip()
            if raw.lstrip("-").isdigit():
                temps.append(int(raw) / 1000.0)
        except Exception:  # noqa: BLE001
            continue
    if temps:
        temp_c = max(temps)
    if temp_c is None:
        rc, out, _ = run(["vcgencmd", "measure_temp"], 3)
        if rc == 0:
            m = re.search(r"([0-9]+(?:\.[0-9]+)?)", out or "")
            if m:
                temp_c = float(m.group(1))
    if temp_c is None:
        coverage.append(_cov("hardware", "hardware", False, "no readable CPU temperature sensor"))
    else:
        sev = "critical" if temp_c >= 85 else ("error" if temp_c >= 82 else ("warning" if temp_c >= 78 else ""))
        if sev:
            findings.append(_finding(sev, "hardware", "thermal", "Pi CPU temperature is %.1f°C" % temp_c,
                                     "Pi 5 soft limit is 80°C and hard throttle is 85°C; check airflow and the case.",
                                     fingerprint=error_log.make_fingerprint("pdt:hardware:temp", "hot", "cpu")))
        coverage.append(_cov("hardware", "hardware", True, "CPU %.1f°C" % temp_c))
    # Throttle / under-voltage flags.
    rc, out, _ = run(["vcgencmd", "get_throttled"], 3)
    if rc == 0:
        m = re.search(r"throttled=(0x[0-9a-fA-F]+|\d+)", out or "")
        if m:
            val = int(m.group(1), 16) if m.group(1).lower().startswith("0x") else int(m.group(1))
            if val:
                now_flags = [lbl for bit, lbl, cur in _THROTTLE_BITS if cur and (val & (1 << bit))]
                past_flags = [lbl for bit, lbl, cur in _THROTTLE_BITS if (not cur) and (val & (1 << bit))]
                if now_flags:
                    findings.append(_finding("critical", "hardware", "vcgencmd", "Pi power problem NOW: %s (throttled=%s)" % (", ".join(now_flags), m.group(1)),
                                             "Current flags: %s. Check the power supply (5V/5A USB-C PSU) and cable." % ", ".join(now_flags),
                                             fingerprint=error_log.make_fingerprint("pdt:hardware:throttle-now", "power", "now")))
                elif past_flags:
                    findings.append(_finding("warning", "hardware", "vcgencmd", "Pi power flags since boot: %s (throttled=%s)" % (", ".join(past_flags), m.group(1)),
                                             "Past flags: %s. A weak supply or heat likely caused this." % ", ".join(past_flags),
                                             fingerprint=error_log.make_fingerprint("pdt:hardware:throttle-past", "power", "past")))
            coverage.append(_cov("pi_throttle", "hardware", True, "throttled=" + m.group(1)))
    else:
        coverage.append(_cov("pi_throttle", "hardware", True, "vcgencmd not available; skipped power flags"))
    return findings, coverage


# --------------------------------------------------------------------------- storage
def init_pdt_db(db_fn):
    with db_fn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS pdt_scans(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            focus TEXT NOT NULL DEFAULT 'all',
            version TEXT NOT NULL DEFAULT '',
            healthy INTEGER NOT NULL DEFAULT 1,
            critical INTEGER NOT NULL DEFAULT 0,
            errors INTEGER NOT NULL DEFAULT 0,
            warnings INTEGER NOT NULL DEFAULT 0,
            summary TEXT NOT NULL DEFAULT '',
            coverage TEXT NOT NULL DEFAULT '[]',
            findings TEXT NOT NULL DEFAULT '[]',
            tickets TEXT NOT NULL DEFAULT '[]'
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS pdt_issues(
            fingerprint TEXT PRIMARY KEY,
            area TEXT NOT NULL DEFAULT '',
            severity TEXT NOT NULL DEFAULT 'warning',
            source TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            detail TEXT NOT NULL DEFAULT '',
            first_seen TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            last_seen TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            seen_count INTEGER NOT NULL DEFAULT 1,
            last_scan_id INTEGER NOT NULL DEFAULT 0,
            ticket_id INTEGER,
            open INTEGER NOT NULL DEFAULT 1,
            resolved_at TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_pdt_issues_open ON pdt_issues(open, severity)")


def _ticket_spec(scan_id, focus, version, at, area, flist):
    crit = sum(1 for f in flist if f["severity"] == "critical")
    errs = sum(1 for f in flist if f["severity"] == "error")
    head = "PDT scan #%s on Gracie v%s at %s (focus=%s). Area: %s. %d critical, %d error finding(s)." % (
        scan_id, version or "?", at, focus, AREA_LABELS.get(area, area), crit, errs)
    lines, used = [head], len(head)
    for f in sorted(flist, key=lambda x: SEV_RANK.get(x["severity"], 2)):
        bit = "\n- [%s] %s: %s" % (f["severity"], f["source"], f["summary"])
        det = (f.get("detail") or "").strip()
        if det:
            bit += " | " + det[:140]
        if used + len(bit) > 1150:
            break
        lines.append(bit)
        used += len(bit)
    fps = ", ".join(str(f.get("fingerprint") or "") for f in flist[:4])
    foot = "\nFingerprints: " + fps
    body = "".join(lines)
    if len(body) + len(foot) <= 1185:
        body += foot
    return error_log.redact(body)[:1190]


def _normalize_focus(focus):
    key = str(focus or "all").strip().lower()
    return key if key in FOCUS_AREAS else "all"


def scan(db_fn, focus="all", auto_queue=False, run=None, units=None, log_dir="/var/log",
         proc_root="/proc", sys_root="/sys", now=None):
    """Run one read-only whole-Pi scan, save it in the PDT log, and optionally queue tickets."""
    import memory_mind as _mm
    run = run or _default_run
    focus_key = _normalize_focus(focus)
    allowed = FOCUS_AREAS.get(focus_key)
    units = units or default_units()
    at = now or now_str()

    raw, coverage = [], []

    def _safe(fn, *fn_args, **fn_kwargs):
        try:
            f, cov = fn(*fn_args, **fn_kwargs)
            raw.extend(f or [])
            coverage.extend(cov or [])
        except Exception as e:  # noqa: BLE001
            coverage.append(_cov("collector:" + getattr(fn, "__name__", "?"), "app", False, "collector failed: %s" % str(e)[:100]))

    _safe(collect_db, db_fn)
    _safe(collect_app_journals, run, units, log_dir=log_dir)
    _safe(collect_system_journal, run, skip_idents=tuple(units))
    _safe(collect_kernel_journal, run)
    _safe(collect_systemd, run)
    _safe(collect_docker, run)
    _safe(collect_storage, run, proc_root=proc_root)
    _safe(collect_hardware, run, sys_root=sys_root)

    # A blind spot in a required source is itself a warning finding, so the PDT never says "healthy" when it could not see.
    for cv in list(coverage):
        src = cv.get("source")
        if src in REQUIRED_SOURCES and not cv.get("ok"):
            raw.append(_finding("warning", cv.get("area") or "app", "coverage",
                                "PDT blind spot: could not read %s (%s)" % (COVERAGE_LABELS.get(src, src), cv.get("note") or "unavailable"),
                                "Coverage note: %s" % json.dumps(cv, ensure_ascii=False),
                                fingerprint=error_log.make_fingerprint("pdt:coverage:" + src, "blindspot", src)))

    if allowed is not None:
        raw = [f for f in raw if f["area"] in allowed]
        coverage = [c for c in coverage if c.get("area") in allowed]

    merged = {}
    for f in raw:
        fp = f["fingerprint"]
        if fp in merged:
            merged[fp]["count"] = int(merged[fp].get("count") or 1) + int(f.get("count") or 1)
            if not merged[fp].get("detail") and f.get("detail"):
                merged[fp]["detail"] = f["detail"]
        else:
            g = dict(f)
            g["count"] = int(g.get("count") or 1)
            merged[fp] = g
    findings = sorted(merged.values(), key=lambda x: (SEV_RANK.get(x["severity"], 2),
                                                      AREA_ORDER.index(x["area"]) if x["area"] in AREA_ORDER else 99,
                                                      x["source"], x["summary"]))[:MAX_STORED_FINDINGS]
    counts = {
        "critical": sum(1 for f in findings if f["severity"] == "critical"),
        "errors": sum(1 for f in findings if f["severity"] == "error"),
        "warnings": sum(1 for f in findings if f["severity"] == "warning"),
    }
    counts["total"] = len(findings)
    healthy = (counts["critical"] == 0 and counts["errors"] == 0)
    version = _app_version()

    init_pdt_db(db_fn)
    new_fps, resolved_n = [], 0
    with db_fn() as c:
        cur = c.execute(
            "INSERT INTO pdt_scans(created_at, focus, version, healthy, critical, errors, warnings, coverage) VALUES(?,?,?,?,?,?,?,?)",
            (at, focus_key, version, 1 if healthy else 0, counts["critical"], counts["errors"], counts["warnings"], json.dumps(coverage)),
        )
        scan_id = cur.lastrowid
        for f in findings:
            row = c.execute("SELECT first_seen, ticket_id FROM pdt_issues WHERE fingerprint=?", (f["fingerprint"],)).fetchone()
            if row:
                f["first_seen"] = row["first_seen"]
                f["ticket_id"] = row["ticket_id"]
                c.execute(
                    "UPDATE pdt_issues SET area=?, severity=?, source=?, summary=?, detail=?, last_seen=?, seen_count=seen_count+1, "
                    "last_scan_id=?, open=1, resolved_at='' WHERE fingerprint=?",
                    (f["area"], f["severity"], f["source"], f["summary"], f["detail"], at, scan_id, f["fingerprint"]),
                )
            else:
                f["first_seen"] = at
                f["ticket_id"] = None
                new_fps.append(f["fingerprint"])
                c.execute(
                    "INSERT INTO pdt_issues(fingerprint, area, severity, source, summary, detail, first_seen, last_seen, seen_count, last_scan_id, open) "
                    "VALUES(?,?,?,?,?,?,?,?,1,?,1)",
                    (f["fingerprint"], f["area"], f["severity"], f["source"], f["summary"], f["detail"], at, at, scan_id),
                )
            f["is_new"] = f["fingerprint"] in new_fps
            f["last_seen"] = at
        # Resolve old issues only in areas where every collector ran cleanly.
        failed_areas = {cv.get("area") for cv in coverage if not cv.get("ok")}
        ok_areas = {cv.get("area") for cv in coverage if cv.get("ok")}
        resolvable = sorted(a for a in ok_areas if a not in failed_areas)
        seen = {f["fingerprint"] for f in findings}
        if resolvable:
            qmarks = ",".join("?" for _ in resolvable)
            open_rows = c.execute("SELECT fingerprint FROM pdt_issues WHERE open=1 AND area IN (%s)" % qmarks, resolvable).fetchall()
            for r in open_rows:
                if r["fingerprint"] not in seen:
                    c.execute("UPDATE pdt_issues SET open=0, resolved_at=? WHERE fingerprint=?", (at, r["fingerprint"]))
                    resolved_n += 1
        c.execute("DELETE FROM pdt_scans WHERE id NOT IN (SELECT id FROM pdt_scans ORDER BY id DESC LIMIT ?)", (MAX_SCANS,))
        c.execute("DELETE FROM pdt_issues WHERE open=0 AND fingerprint NOT IN (SELECT fingerprint FROM pdt_issues ORDER BY open DESC, last_seen DESC LIMIT ?)", (MAX_ISSUES,))
        open_issues = int(c.execute("SELECT COUNT(*) FROM pdt_issues WHERE open=1").fetchone()[0])

    # File or update one ticket per problem area (critical/error findings only).
    tickets = []
    if auto_queue:
        by_area = {}
        for f in findings:
            if f["severity"] in ("critical", "error"):
                by_area.setdefault(f["area"], []).append(f)
        ordered = sorted(by_area.items(), key=lambda kv: (0 if any(x["severity"] == "critical" for x in kv[1]) else 1,
                                                          AREA_ORDER.index(kv[0]) if kv[0] in AREA_ORDER else 99))
        for area, flist in ordered:
            title = "PDT Bug Report: " + AREA_LABELS.get(area, area)
            prio = 5 if any(x["severity"] == "critical" for x in flist) else 4
            spec = _ticket_spec(scan_id, focus_key, version, at, area, flist)
            try:
                req = _mm.add_builder_request(db_fn, title, category="bug", spec=spec, priority=prio)
            except Exception:  # noqa: BLE001
                continue
            tickets.append({"id": req.get("id"), "title": title, "area": area, "priority": prio, "status": req.get("status") or "pending"})
            for f in flist:
                f["ticket_id"] = req.get("id")
            with db_fn() as c:
                for f in flist:
                    c.execute("UPDATE pdt_issues SET ticket_id=? WHERE fingerprint=?", (req.get("id"), f["fingerprint"]))
    if healthy and counts["warnings"] == 0:
        verdict = "no errors or warnings"
    else:
        verdict = "%d critical, %d error, %d warning" % (counts["critical"], counts["errors"], counts["warnings"])
    summary = "PDT scan #%d: %s; %d ticket(s)." % (scan_id, verdict, len(tickets))
    with db_fn() as c:
        c.execute("UPDATE pdt_scans SET summary=?, findings=?, tickets=? WHERE id=?",
                  (summary, json.dumps(findings, ensure_ascii=False), json.dumps(tickets), scan_id))

    out_findings = []
    for f in findings[:MAX_OUT_FINDINGS]:
        out_findings.append({
            "severity": f["severity"], "area": f["area"], "source": f["source"], "summary": f["summary"],
            "detail": (f.get("detail") or "")[:360], "count": int(f.get("count") or 1), "is_new": bool(f.get("is_new")),
            "first_seen": f.get("first_seen") or at, "last_seen": at, "fingerprint": f["fingerprint"],
            "ticket_id": f.get("ticket_id"),
        })
    notes = [cv for cv in coverage if not cv.get("ok")]
    msg = "PDT scan #%d complete: %s. Saved to the PDT log." % (scan_id, verdict)
    if tickets:
        msg += " Queued/updated %d ticket(s) for Grok Bot: %s." % (len(tickets), ", ".join(t["title"] for t in tickets))
    if len(findings) > len(out_findings):
        msg += " Showing the top %d of %d findings; use action='history' for the rest." % (len(out_findings), len(findings))
    if notes:
        msg += " Coverage gaps: " + "; ".join("%s (%s)" % (cv.get("source"), cv.get("note")) for cv in notes[:4]) + "."
    return {
        "ok": True, "read_only": True, "scan_id": scan_id, "at": at, "focus": focus_key, "version": version,
        "healthy": healthy, "counts": counts, "findings": out_findings,
        "total_findings": len(findings), "new_issues": len(new_fps), "resolved_issues": resolved_n,
        "open_issues": open_issues,
        "coverage": coverage,
        "tickets": tickets, "queued_bug": tickets[0] if tickets else None,
        "summary": summary, "message": msg,
        # Backwards-compatible fields from the first PDT version:
        "service_errors": [f["summary"] for f in findings if f["area"] in ("app", "system", "kernel", "systemd", "docker")][:8],
        "failed_tools": [{"tool_name": f["source"].replace("tool:", ""), "summary": f["summary"], "created_at": f.get("last_seen") or at}
                         for f in findings if f["area"] == "tools"][:6],
        "autonomy_errors": [{"kind": f["source"], "decision": "ERROR", "detail": f["summary"], "created_at": f.get("last_seen") or at}
                            for f in findings if f["area"] == "autonomy"][:6],
    }


def history(db_fn, limit=8):
    """Return recent PDT scans, open issues, and recently resolved issues."""
    init_pdt_db(db_fn)
    try:
        lim = max(1, min(30, int(limit or 8)))
    except (TypeError, ValueError):
        lim = 8
    with db_fn() as c:
        scans = [dict(r) for r in c.execute(
            "SELECT id, created_at, focus, version, healthy, critical, errors, warnings, summary, tickets "
            "FROM pdt_scans ORDER BY id DESC LIMIT ?", (lim,)).fetchall()]
        for s in scans:
            try:
                s["tickets"] = json.loads(s.get("tickets") or "[]")
            except Exception:  # noqa: BLE001
                s["tickets"] = []
        order = "CASE severity WHEN 'critical' THEN 0 WHEN 'error' THEN 1 ELSE 2 END, last_seen DESC"
        open_rows = [dict(r) for r in c.execute(
            "SELECT fingerprint, area, severity, source, summary, detail, first_seen, last_seen, seen_count, ticket_id "
            "FROM pdt_issues WHERE open=1 ORDER BY " + order + " LIMIT 40").fetchall()]
        for r in open_rows:
            r["detail"] = (r.get("detail") or "")[:360]
        resolved = [dict(r) for r in c.execute(
            "SELECT fingerprint, area, severity, source, summary, first_seen, last_seen, resolved_at, ticket_id "
            "FROM pdt_issues WHERE open=0 ORDER BY resolved_at DESC LIMIT 10").fetchall()]
        counts = {
            "critical": int(c.execute("SELECT COUNT(*) FROM pdt_issues WHERE open=1 AND severity='critical'").fetchone()[0]),
            "errors": int(c.execute("SELECT COUNT(*) FROM pdt_issues WHERE open=1 AND severity='error'").fetchone()[0]),
            "warnings": int(c.execute("SELECT COUNT(*) FROM pdt_issues WHERE open=1 AND severity='warning'").fetchone()[0]),
            "scans": int(c.execute("SELECT COUNT(*) FROM pdt_scans").fetchone()[0]),
        }
    return {"ok": True, "read_only": True, "counts": counts, "scans": scans, "open_issues": open_rows,
            "resolved_recent": resolved,
            "message": "PDT log: %d scan(s) saved, %d open issue(s) (%d critical, %d error, %d warning), %d resolved recently." % (
                counts["scans"], len(open_rows), counts["critical"], counts["errors"], counts["warnings"], len(resolved))}
