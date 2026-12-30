#!/usr/bin/env python3
"""Read-only baseline report for Gracie's mind (Phase 0 of docs/asyncio-mind-design.md).

The report comes from the live SQLite database plus a live OS snapshot. It runs
only SELECT and read-only PRAGMA statements, opens the database with mode=ro,
makes no model or network calls, and writes nothing.

On the Pi, as the user that owns the database:

    python3 scripts/mind_baseline.py
    python3 scripts/mind_baseline.py --hours 24 --json

To pause or resume the mind (writes one setting and exits):

    python3 scripts/mind_baseline.py --pause
    python3 scripts/mind_baseline.py --resume

The report itself stays read-only. Only --pause and --resume write to the DB.

It shows: window summary, DB and WAL sizes, mind_feed rows by trigger, model
calls (latency, tokens, cost by provider, model and trigger; errors by type),
cost and pushes per day, autonomy_log counts, daemon restarts, error_log
entries, sleep share from life_sleep_log (fallback life_timeline), current
state and settings, the last
update result, signal warnings, and RSS, memory, load, uptime, and CPU
temperature when the OS files exist.
"""
import argparse
import glob
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TS_FMT = "%Y-%m-%d %H:%M:%S"

STATE_KEYS = (
    "mind_state", "door", "next_wake_at", "next_wake_chosen", "sleep_until_event",
    "last_agent_turn_at", "last_heartbeat_at", "last_user_chat_at", "last_proactive_at",
    "last_wake_ok", "last_down_alert", "last_clock_at", "current_activity",
)

# Defaults match autonomy.DEFAULT_CONFIG and server.py. Missing keys are shown
# with these values so the report reads the same on any database.
DEFAULT_SETTINGS = {
    "autonomy_mode": "auto",
    "proactive_interval_min": 120,
    "agent_turn_interval_min": 10,
    "agent_turn_daily_max": 150,
    "cloud_daily_cap_usd": 0.50,
    "event_wake_cooldown_sec": 120,
    "event_wake_daily_max": 24,
    "ntfy_enabled": True,
    "perm_docker_restart": True,
    "model": "qwen2.5:3b",
    "turbo_model": "gemini-flash-lite-latest",
    "num_ctx": 8192,
    "mind_living_provider": "cloud",
    "mind_living_model": "",
    "mind_deep_provider": "cloud",
    "mind_deep_model": "",
}


# --------------------------------------------------------------------------- db

def _parse_env_file(path):
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k:
                    out[k] = v
    except OSError:
        pass
    return out


def resolve_db(explicit=None, root=ROOT, env=None):
    """Find the DB the same way the app and the updater do."""
    if explicit:
        return explicit
    environ = os.environ if env is None else env
    envf = _parse_env_file(os.path.join(root, ".env"))
    for key in ("GRACIE_DB_PATH", "GABRIEL_DB_PATH"):
        for src in (environ, envf):
            val = src.get(key)
            if val:
                return os.path.expanduser(val)
    for name in ("gabriel.db", "gracie.db"):
        p = os.path.join(root, name)
        if os.path.exists(p):
            return p
    return os.path.join(root, "gracie.db")


def connect_ro(db_path):
    """Open SQLite strictly read-only (mode=ro); SELECTs can still see the live WAL."""
    uri = Path(os.path.abspath(db_path)).as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _rows(conn, sql, params=()):
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except sqlite3.Error:
        return None


# ------------------------------------------------------------------------ utils

def _fmt(dt):
    return dt.strftime(TS_FMT)


def _parse_ts(s):
    s = str(s or "").strip()
    if not s:
        return None
    for fmt in (TS_FMT, "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s[:19], fmt)
        except ValueError:
            pass
    return None


def _pctl(sorted_vals, p):
    """Nearest-rank percentile on an already sorted list."""
    n = len(sorted_vals)
    if not n:
        return 0
    idx = max(0, min(n - 1, int(math.ceil(p / 100.0 * n)) - 1))
    return sorted_vals[idx]


def _trigger_group(trigger):
    t = str(trigger or "").strip() or "(none)"
    if t.startswith("event:"):
        parts = t.split(":", 2)
        return ("event:" + parts[1].strip()) if len(parts) > 1 and parts[1].strip() else "event"
    if t.startswith("open_loop"):
        return "open_loop"
    if t == "2h_proactive_pulse":
        return "proactive"
    return t[:60]


def _ntfy_true(detail):
    return "ntfy=True" in str(detail or "")


def _count_from_detail(detail):
    m = re.search(r"\bcount=(\d+)", str(detail or ""))
    return int(m.group(1)) if m else 0


def _load_json(raw):
    try:
        return json.loads(raw)
    except Exception:
        return raw


def _norm_error(msg):
    s = re.sub(r"\s+", " ", str(msg or "")).strip()
    return s[:120] or "(no message)"


def _fmt_span(sec):
    sec = max(1, int(round(float(sec or 0))))
    if sec < 90:
        return "%d s" % sec
    if sec < 5400:
        return "%d min" % int(round(sec / 60.0))
    return "%.1f h" % (sec / 3600.0)


def _short(v, n=70):
    if isinstance(v, bool):
        s = "true" if v else "false"
    elif v is None:
        s = "-"
    elif isinstance(v, (dict, list)):
        s = json.dumps(v, ensure_ascii=False)
    else:
        s = str(v)
    s = s.replace("\n", " ")
    return s if len(s) <= n else s[:n - 1] + "…"


# -------------------------------------------------------------------- sections

def _new_bucket():
    return {"calls": 0, "ok": 0, "errors": 0, "tokens": 0, "cost_usd": 0.0, "latency": []}


def _add_call(bucket, c):
    bucket["calls"] += 1
    ok = int(c.get("ok") or 0)
    bucket["ok"] += 1 if ok else 0
    bucket["errors"] += 0 if ok else 1
    bucket["tokens"] += int(c.get("total_tokens") or 0)
    bucket["cost_usd"] += float(c.get("cost_usd") or 0.0)
    bucket["latency"].append(max(0, int(c.get("latency_ms") or 0)))


def _finish_bucket(bucket):
    lat = sorted(bucket["latency"])
    n = len(lat)
    return {
        "calls": bucket["calls"],
        "ok": bucket["ok"],
        "errors": bucket["errors"],
        "tokens": bucket["tokens"],
        "cost_usd": round(bucket["cost_usd"], 6),
        "latency_ms": {
            "avg": int(round(sum(lat) / n)) if n else 0,
            "p50": _pctl(lat, 50),
            "p95": _pctl(lat, 95),
            "max": lat[-1] if lat else 0,
        },
    }


def _calls_section(calls):
    total = _new_bucket()
    providers = {}
    models = {}
    triggers = {}
    error_counts = {}
    error_by_provider = {}
    errors = []
    for c in calls:
        _add_call(total, c)
        prov = str(c.get("provider") or c.get("backend") or "unknown").strip() or "unknown"
        _add_call(providers.setdefault(prov, _new_bucket()), c)
        mod = str(c.get("model") or "(default)").strip() or "(default)"
        _add_call(models.setdefault(prov + "/" + mod, _new_bucket()), c)
        _add_call(triggers.setdefault(_trigger_group(c.get("trigger")), _new_bucket()), c)
        if not int(c.get("ok") or 0):
            msg = _norm_error(c.get("error"))
            error_counts[msg] = error_counts.get(msg, 0) + 1
            per = error_by_provider.setdefault(prov, {})
            per[msg] = per.get(msg, 0) + 1
            errors.append({
                "created_at": c.get("created_at") or "",
                "trigger": str(c.get("trigger") or ""),
                "error": str(c.get("error") or "")[:160],
            })
    out = _finish_bucket(total)
    out["total"] = out.pop("calls")
    out["by_provider"] = {k: _finish_bucket(v) for k, v in sorted(providers.items(), key=lambda kv: (-kv[1]["calls"], kv[0]))}
    out["by_model"] = {k: _finish_bucket(v) for k, v in sorted(models.items(), key=lambda kv: (-kv[1]["calls"], kv[0]))}
    out["by_trigger"] = {k: _finish_bucket(v) for k, v in sorted(triggers.items(), key=lambda kv: (-kv[1]["calls"], kv[0]))}
    out["error_summary"] = dict(sorted(error_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:12])
    out["errors_by_provider"] = {prov: dict(sorted(msgs.items(), key=lambda kv: (-kv[1], kv[0]))[:8])
                                 for prov, msgs in sorted(error_by_provider.items())}
    out["recent_errors"] = errors[-5:]
    return out


def _feed_section(feed):
    groups = {}
    for r in feed:
        g = _trigger_group(r.get("trigger"))
        bucket = groups.setdefault(g, {"count": 0, "kinds": {}})
        bucket["count"] += 1
        kind = str(r.get("kind") or "(none)").strip() or "(none)"
        bucket["kinds"][kind] = bucket["kinds"].get(kind, 0) + 1
    ordered = {k: {"count": v["count"], "kinds": dict(sorted(v["kinds"].items(), key=lambda kv: (-kv[1], kv[0])))}
               for k, v in sorted(groups.items(), key=lambda kv: (-kv[1]["count"], kv[0]))}
    return {"rows": len(feed), "by_trigger": ordered}


def _log_section(logs):
    counts = {}
    for r in logs:
        key = (str(r.get("kind") or ""), str(r.get("decision") or ""))
        counts[key] = counts.get(key, 0) + 1
    ordered = [{"kind": k, "decision": d, "count": n}
               for (k, d), n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    proactive_sent = [r for r in logs if r.get("kind") == "proactive" and r.get("decision") == "SENT"]
    pushed = sum(1 for r in proactive_sent if _ntfy_true(r.get("detail")))
    reminders = sum(_count_from_detail(r.get("detail")) for r in logs
                    if r.get("kind") == "reminder" and r.get("decision") == "FIRED")
    alerts = sum(1 for r in logs if r.get("kind") == "watchdog" and r.get("decision") == "ALERT")
    blocked = sum(1 for r in logs if r.get("kind") == "proactive" and r.get("decision") == "BLOCKED")
    starts = [r for r in logs if r.get("kind") == "mind_daemon" and r.get("decision") == "STARTED"]
    stops = [r for r in logs if r.get("kind") == "mind_daemon" and r.get("decision") == "STOPPED"]
    skipped = sum(1 for r in logs if r.get("kind") == "heartbeat" and r.get("decision") == "SKIPPED")
    return {
        "counts": ordered,
        "pushes": {
            "proactive_pushed": pushed,
            "proactive_app_only": len(proactive_sent) - pushed,
            "proactive_blocked": blocked,
            "reminders": reminders,
            "container_alerts": alerts,
        },
        "daemon": {
            "starts": len(starts),
            "clean_stops": len(stops),
            "no_stop_rows": max(0, len(starts) - len(stops)),
            "first_start": str(starts[0].get("created_at") or "") if starts else "",
            "last_start": str(starts[-1].get("created_at") or "") if starts else "",
            "heartbeat_skipped": skipped,
        },
    }


def _error_log_section(rows):
    if rows is None:
        return None
    items = []
    for r in rows:
        items.append({
            "source": str(r.get("source") or "")[:40],
            "kind": str(r.get("kind") or "")[:40],
            "message": _short(r.get("message"), 140),
            "count": int(r.get("count") or 0),
            "last_at": str(r.get("last_at") or ""),
        })
    items.sort(key=lambda x: (-x["count"], x["last_at"]))
    return {"entries": len(items), "occurrences": sum(x["count"] for x in items), "items": items[:20]}


def _signals(rep):
    out = []
    hours = float((rep.get("window") or {}).get("hours") or 24)
    calls = rep.get("calls") or {}
    total, errs = int(calls.get("total") or 0), int(calls.get("errors") or 0)
    daemon = rep.get("daemon") or {}
    starts = int(daemon.get("starts") or 0)
    if starts > max(2, int(round(hours / 6.0))):
        out.append("mind_daemon started %d times (about one restart every %s); check gracie-update.service and gracie-mind logs." % (
            starts, _fmt_span(hours * 3600.0 / starts)))
    no_stop = int(daemon.get("no_stop_rows") or 0)
    if starts >= 3 and no_stop >= 2:
        out.append("%d mind_daemon starts have no STOPPED row; they were likely killed mid-tick." % no_stop)
    if total and errs:
        rate = 100.0 * errs / total
        if rate >= 20.0:
            out.append("%d of %d model calls failed (%.0f%%)." % (errs, total, rate))
        for prov, b in (calls.get("by_provider") or {}).items():
            if b.get("calls", 0) >= 5 and b.get("errors", 0) / float(b["calls"]) >= 0.5:
                out.append("%s: %d of %d calls failed." % (prov, b["errors"], b["calls"]))
        cloud_429 = sum(n for msg, n in ((calls.get("errors_by_provider") or {}).get("cloud") or {}).items()
                        if "429" in msg)
        if cloud_429 >= 3:
            out.append("Cloud returned HTTP 429 %d times (rate limit or daily quota)." % cloud_429)
    sl = rep.get("sleep")
    if sl and not sl.get("complete", True):
        notes = sl.get("notes") or ["rows may be missing"]
        out.append("Sleep share is a lower bound: " + notes[0])
    elif sl and hours >= 20 and int(sl.get("asleep_seconds") or 0) == 0:
        out.append("No sleep recorded in the window (%s)." % sl.get("source", "life_timeline"))
    return out


def _days_section(calls_week, logs_week, end):
    days = {}
    d = (end - timedelta(days=6)).date()
    while d <= end.date():
        days[d.isoformat()] = {"day": d.isoformat(), "calls": 0, "errors": 0, "cost_usd": 0.0,
                               "proactive_pushes": 0, "reminder_pushes": 0, "container_alerts": 0}
        d += timedelta(days=1)
    for c in calls_week:
        key = str(c.get("created_at") or "")[:10]
        if key in days:
            days[key]["calls"] += 1
            if not int(c.get("ok") or 0):
                days[key]["errors"] += 1
            days[key]["cost_usd"] += float(c.get("cost_usd") or 0.0)
    for r in logs_week:
        key = str(r.get("created_at") or "")[:10]
        if key not in days:
            continue
        kind, decision, detail = r.get("kind"), r.get("decision"), r.get("detail")
        if kind == "proactive" and decision == "SENT" and _ntfy_true(detail):
            days[key]["proactive_pushes"] += 1
        elif kind == "reminder" and decision == "FIRED":
            days[key]["reminder_pushes"] += _count_from_detail(detail)
        elif kind == "watchdog" and decision == "ALERT":
            days[key]["container_alerts"] += 1
    out = [days[k] for k in sorted(days)]
    for row in out:
        row["cost_usd"] = round(row["cost_usd"], 6)
    return out


def _sleep_section(rows, start, end, source="life_sleep_log", world=None, timeline_info=None):
    """Sleep share from life_sleep_log (durable) or the capped life_timeline fallback."""
    if rows is None:
        return None
    world = world or {}
    asleep_since = None
    intervals = []
    wake_times = []
    orphan_wakes = []
    marker_at = None
    first_real_at = None
    last_sleep = last_wake = None
    for r in rows:
        at = _parse_ts(r.get("at"))
        if at is None:
            continue
        kind = str(r.get("kind") or "")
        if kind == "log_start":
            marker_at = at if marker_at is None or at < marker_at else marker_at
            continue
        if kind not in ("sleep", "wake"):
            continue
        if first_real_at is None or at < first_real_at:
            first_real_at = at
        if kind == "sleep":
            last_sleep = at if last_sleep is None or at > last_sleep else last_sleep
            if asleep_since is None:
                asleep_since = at
        else:
            last_wake = at if last_wake is None or at > last_wake else last_wake
            wake_times.append(at)
            if asleep_since is not None:
                if at > asleep_since:
                    intervals.append((asleep_since, at))
                asleep_since = None
            else:
                orphan_wakes.append(at)
    sleeping = str(world.get("sleeping", "")).strip().lower() in ("1", "true")
    if sleeping and asleep_since is None:
        started = _parse_ts(world.get("sleep_started_at"))
        if started is not None:
            asleep_since = started
            last_sleep = started if last_sleep is None or started > last_sleep else last_sleep
    if asleep_since is not None and end > asleep_since:
        intervals.append((asleep_since, end))
    total = 0.0
    for a, b in intervals:
        lo, hi = max(a, start), min(b, end)
        if hi > lo:
            total += (hi - lo).total_seconds()
    notes = []
    complete = True
    woke_at = _parse_ts(world.get("woke_at"))
    if woke_at is not None and start <= woke_at <= end:
        if not any(abs((w - woke_at).total_seconds()) <= 1 for w in wake_times):
            complete = False
            notes.append("wake at %s has no wake row in %s; sleep before that wake is not counted" % (_fmt(woke_at), source))
    for at in orphan_wakes:
        if start <= at <= end:
            complete = False
            notes.append("wake at %s has no sleep row before it; sleep before that wake is not counted" % _fmt(at))
    if source == "life_sleep_log":
        coverage_start = marker_at or first_real_at
        if coverage_start is None:
            complete = False
            notes.append("life_sleep_log has no sleep or wake rows yet")
        elif coverage_start > start:
            complete = False
            notes.append("life_sleep_log starts at %s, after the window start; sleep before that time is not counted" % _fmt(coverage_start))
    if source == "life_timeline":
        info = timeline_info or {}
        n = int(info.get("n") or 0)
        first_at = _parse_ts(info.get("first_at"))
        if n >= 500 and (first_at is None or first_at > start):
            complete = False
            notes.append("life_timeline keeps only the last 500 rows (first kept row %s); sleep share is a lower bound" % (
                info.get("first_at") or "?"))
    window_sec = max(1.0, (end - start).total_seconds())
    return {
        "source": source,
        "complete": complete,
        "notes": notes,
        "intervals": len(intervals),
        "asleep_seconds": int(round(total)),
        "asleep_hours": round(total / 3600.0, 2),
        "share_pct": round(100.0 * total / window_sec, 1),
        "last_sleep": _fmt(last_sleep) if last_sleep else "",
        "last_wake": _fmt(last_wake) if last_wake else "",
    }


def _state_section(state_rows):
    raw = {r["key"]: _load_json(r["value"]) for r in (state_rows or [])}
    return {k: raw[k] for k in STATE_KEYS if k in raw}


def _settings_section(setting_rows):
    raw = {r["key"]: _load_json(r["value"]) for r in (setting_rows or [])}
    return {k: raw.get(k, default) for k, default in DEFAULT_SETTINGS.items()}


def _world_section(world_row):
    if not world_row:
        return {}
    keys = ("sleeping", "mood", "sleep_started_at", "sleep_until", "woke_at")
    return {k: world_row.get(k) for k in keys}


# ----------------------------------------------------------------------- build

def build_report(conn, now, hours):
    end = now
    start = end - timedelta(hours=float(hours))
    start_s, end_s = _fmt(start), _fmt(end)
    ctx = (start_s, end_s)
    week_start = (end - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    week_start_s = _fmt(week_start)

    try:
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    except sqlite3.Error:
        journal_mode = ""

    calls_cols = "created_at, trigger, role, provider, backend, model, total_tokens, cost_usd, latency_ms, ok, error"
    calls_window = _rows(conn, "SELECT %s FROM mind_calls WHERE created_at >= ? AND created_at <= ? ORDER BY id" % calls_cols, ctx) or []
    calls_week = _rows(conn, "SELECT %s FROM mind_calls WHERE created_at >= ? AND created_at <= ? ORDER BY id" % calls_cols, (week_start_s, end_s)) or []
    feed_window = _rows(conn, "SELECT created_at, trigger, kind, calls, tokens, cost_usd, latency_ms "
                              "FROM mind_feed WHERE created_at >= ? AND created_at <= ? ORDER BY id", ctx) or []
    logs_window = _rows(conn, "SELECT created_at, kind, decision, detail FROM autonomy_log "
                              "WHERE created_at >= ? AND created_at <= ? ORDER BY id", ctx) or []
    logs_week = _rows(conn, "SELECT created_at, kind, decision, detail FROM autonomy_log "
                            "WHERE created_at >= ? AND created_at <= ? ORDER BY id", (week_start_s, end_s)) or []
    sleep_rows = _rows(conn, "SELECT at, kind FROM life_sleep_log ORDER BY at, id")
    sleep_source = "life_sleep_log"
    if sleep_rows is None:
        sleep_rows = _rows(conn, "SELECT at, kind FROM life_timeline WHERE kind IN ('sleep','wake') ORDER BY at, id")
        sleep_source = "life_timeline"
    timeline_info = _rows(conn, "SELECT COUNT(*) AS n, MIN(at) AS first_at, MAX(at) AS last_at FROM life_timeline")
    timeline_info = timeline_info[0] if timeline_info else None
    state_rows = _rows(conn, "SELECT key, value FROM self_state") or []
    setting_rows = _rows(conn, "SELECT key, value FROM settings") or []
    world_rows = _rows(conn, "SELECT * FROM world_state WHERE id=1 LIMIT 1") or []
    world = _world_section(world_rows[0] if world_rows else None)
    err_rows = _rows(conn, "SELECT source, kind, message, count, last_at FROM error_log "
                         "WHERE last_at >= ? AND last_at <= ? ORDER BY last_at DESC LIMIT 100", ctx)

    log = _log_section(logs_window)
    rep = {
        "generated_at": _fmt(now),
        "window": {"hours": float(hours), "start": start_s, "end": end_s},
        "db": {"journal_mode": journal_mode},
        "calls": _calls_section(calls_window),
        "feed": _feed_section(feed_window),
        "log_counts": log["counts"],
        "pushes": log["pushes"],
        "daemon": log["daemon"],
        "error_log": _error_log_section(err_rows),
        "days": _days_section(calls_week, logs_week, end),
        "sleep": _sleep_section(sleep_rows, start, end, source=sleep_source, world=world, timeline_info=timeline_info),
        "state": _state_section(state_rows),
        "settings": _settings_section(setting_rows),
        "world": world,
    }
    rep["signals"] = _signals(rep)
    return rep


# ----------------------------------------------------------------------- live

def _read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _uptime_seconds():
    raw = _read_text("/proc/uptime").split()
    try:
        return float(raw[0])
    except (IndexError, ValueError):
        return None


def _process_age_seconds(pid, uptime_sec):
    if uptime_sec is None:
        return None
    try:
        stat = _read_text("/proc/%d/stat" % int(pid))
        rest = stat[stat.rfind(")") + 1:].split()
        start_ticks = int(rest[19])
        return max(0.0, float(uptime_sec) - start_ticks / float(os.sysconf("SC_CLK_TCK")))
    except (OSError, ValueError, IndexError):
        return None


def _load_processes(uptime_sec=None):
    out = []
    if not os.path.isdir("/proc"):
        return out
    try:
        names = os.listdir("/proc")
    except OSError:
        return out
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(os.path.join("/proc", name, "cmdline"), "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        except OSError:
            continue
        if "mind_daemon.py" in cmd:
            service = "gracie-mind"
        elif "server.py" in cmd:
            service = "gracie"
        else:
            continue
        rss = peak = 0
        for line in _read_text(os.path.join("/proc", name, "status")).splitlines():
            if line.startswith("VmRSS:"):
                rss = int(line.split()[1]) * 1024
            elif line.startswith("VmHWM:"):
                peak = int(line.split()[1]) * 1024
        out.append({"service": service, "pid": int(name), "rss_bytes": rss, "peak_rss_bytes": peak,
                    "age_seconds": _process_age_seconds(int(name), uptime_sec), "cmd": cmd[:160]})
    out.sort(key=lambda p: (p["service"], p["pid"]))
    return out


def _load_meminfo():
    vals = {}
    for line in _read_text("/proc/meminfo").splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        parts = v.split()
        if parts and parts[0].isdigit():
            vals[k.strip()] = int(parts[0]) * 1024
    total = vals.get("MemTotal")
    if not total:
        return {}
    return {"total_bytes": total, "available_bytes": vals.get("MemAvailable", 0)}


def _load_thermal():
    out = []
    for temp_path in sorted(glob.glob("/sys/class/thermal/thermal_zone*/temp")):
        try:
            c = float(_read_text(temp_path).strip()) / 1000.0
        except ValueError:
            continue
        zone_dir = os.path.dirname(temp_path)
        zone = os.path.basename(zone_dir)
        ztype = _read_text(os.path.join(zone_dir, "type")).strip()
        out.append({"zone": ("%s (%s)" % (zone, ztype)) if ztype else zone,
                    "c": round(c, 1), "f": round(c * 9.0 / 5.0 + 32.0, 1)})
    return out


def _load_update_status(root=ROOT):
    """Last update result written by self_update.py and scripts/gracie-update.sh."""
    envf = _parse_env_file(os.path.join(root, ".env"))
    path = (os.environ.get("GRACIE_UPDATE_STATUS_FILE") or os.environ.get("GABRIEL_UPDATE_STATUS_FILE")
            or envf.get("GRACIE_UPDATE_STATUS_FILE") or envf.get("GABRIEL_UPDATE_STATUS_FILE")
            or os.path.join(tempfile.gettempdir(), "gracie-update-%s.json" % hashlib.sha1(
                os.path.abspath(root).encode("utf-8")).hexdigest()[:10]))
    raw = _read_text(path)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    check = data.get("last_check")
    try:
        when = datetime.fromtimestamp(float(check)).strftime(TS_FMT) if check else ""
    except (TypeError, ValueError, OSError, OverflowError):
        when = ""
    return {"path": path, "last_check": when, "last_result": str(data.get("last_result") or "")[:160],
            "last_error": str(data.get("last_error") or "")[:200]}


def live_snapshot():
    try:
        l1, l5, l15 = os.getloadavg()
        load = {"1m": round(l1, 2), "5m": round(l5, 2), "15m": round(l15, 2), "cores": os.cpu_count() or 0}
    except OSError:
        load = {}
    uptime_sec = _uptime_seconds()
    uptime_hours = round(uptime_sec / 3600.0, 1) if uptime_sec is not None else None
    return {"processes": _load_processes(uptime_sec), "mem": _load_meminfo(), "load": load,
            "temps": _load_thermal(), "uptime_hours": uptime_hours, "update": _load_update_status()}


def _file_size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _db_snapshot(db_path):
    try:
        usage = shutil.disk_usage(os.path.dirname(os.path.abspath(db_path)) or ".")
        free, total = usage.free, usage.total
    except OSError:
        free = total = 0
    return {"path": os.path.abspath(db_path), "db_bytes": _file_size(db_path),
            "wal_bytes": _file_size(db_path + "-wal"), "shm_bytes": _file_size(db_path + "-shm"),
            "free_bytes": free, "total_bytes": total}


def set_autonomy_mode(db_path, mode):
    """Write autonomy_mode in settings (same key and JSON value as the app). Returns the previous mode."""
    if mode not in ("auto", "quiet", "paused"):
        raise ValueError("autonomy_mode must be auto, quiet or paused")
    conn = sqlite3.connect(os.path.abspath(db_path), timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout=10000")
        row = conn.execute("SELECT value FROM settings WHERE key='autonomy_mode'").fetchone()
        previous = _load_json(row[0]) if row else "auto"
        if previous not in ("auto", "quiet", "paused"):
            previous = "auto"
        conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('autonomy_mode', ?)", (json.dumps(mode),))
        conn.commit()
    finally:
        conn.close()
    return previous


def _engine_label(root=ROOT):
    val = os.environ.get("GRACIE_MIND_ENGINE") or _parse_env_file(os.path.join(root, ".env")).get("GRACIE_MIND_ENGINE") or ""
    return val.strip() or "not set (legacy loop today)"


# ----------------------------------------------------------------------- text

def _fmt_dur(ms):
    ms = int(ms or 0)
    return ("%d ms" % ms) if ms < 1000 else ("%.1f s" % (ms / 1000.0))


def _fmt_money(x):
    return "$%.4f" % float(x or 0.0)


def _fmt_bytes(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%d B" % n) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0
    return "%.1f TB" % n


def format_text(rep):
    L = []
    w, db, calls, feed, pushes = rep["window"], rep["db"], rep["calls"], rep["feed"], rep["pushes"]
    lat = calls["latency_ms"]
    L.append("Gracie mind baseline (read-only)")
    L.append("Now: %s local | Window: last %g h (%s -> %s)" % (rep["generated_at"], w["hours"], w["start"], w["end"]))
    L.append("DB: %s (%s; WAL %s; SHM %s; journal=%s; free %s)" % (
        db.get("path", "?"), _fmt_bytes(db.get("db_bytes")), _fmt_bytes(db.get("wal_bytes")),
        _fmt_bytes(db.get("shm_bytes")), db.get("journal_mode") or "?", _fmt_bytes(db.get("free_bytes"))))
    L.append("Mind engine env: %s" % rep.get("engine", "?"))
    signals = rep.get("signals") or []
    if signals:
        L.append("Signals to check:")
        for sig in signals:
            L.append("  - %s" % sig)
    else:
        L.append("Signals: none")
    L.append("")

    L.append("Wakes and mind feed (window): %d rows" % feed["rows"])
    if feed["by_trigger"]:
        width = max(16, min(30, max(len(k) for k in feed["by_trigger"])))
        for trig, info in feed["by_trigger"].items():
            kinds = ", ".join("%s=%d" % (k, n) for k, n in info["kinds"].items())
            L.append("  %-*s  %3d  %s" % (width, trig[:30], info["count"], kinds))
    else:
        L.append("  (no mind_feed rows in this window)")
    L.append("")

    L.append("Model calls (window): %d total | %d ok | %d errors | %s tokens | %s | latency avg %s, p50 %s, p95 %s, max %s" % (
        calls["total"], calls["ok"], calls["errors"], format(calls["tokens"], ","), _fmt_money(calls["cost_usd"]),
        _fmt_dur(lat["avg"]), _fmt_dur(lat["p50"]), _fmt_dur(lat["p95"]), _fmt_dur(lat["max"])))
    if calls["by_provider"]:
        L.append("  provider   calls  ok    err   avg       p95       cost")
        for prov, b in calls["by_provider"].items():
            bl = b["latency_ms"]
            L.append("  %-9s  %5d  %-4d  %-4d  %-8s  %-8s  %s" % (
                prov[:9], b["calls"], b["ok"], b["errors"], _fmt_dur(bl["avg"]), _fmt_dur(bl["p95"]), _fmt_money(b["cost_usd"])))
    if calls.get("by_model"):
        L.append("  by provider/model:")
        for name, b in list(calls["by_model"].items())[:8]:
            L.append("    %-40s %3d calls  %d ok  %d err  avg %s" % (
                name[:40], b["calls"], b["ok"], b["errors"], _fmt_dur(b["latency_ms"]["avg"])))
    if calls["by_trigger"]:
        L.append("  by trigger:")
        for trig, b in list(calls["by_trigger"].items())[:12]:
            L.append("    %-24s %3d calls  %-9s avg %s" % (
                trig[:24], b["calls"], _fmt_money(b["cost_usd"]), _fmt_dur(b["latency_ms"]["avg"])))
    if calls.get("error_summary"):
        L.append("  errors by type:")
        for msg, n in list(calls["error_summary"].items())[:8]:
            L.append("    %4d  %s" % (n, msg[:100]))
    if calls["recent_errors"]:
        L.append("  recent errors:")
        for e in calls["recent_errors"]:
            L.append("    %s  %-18s %s" % (e["created_at"], e["trigger"][:18], e["error"][:90]))
    L.append("")

    L.append("Per day (last 7 local days):")
    L.append("  day         calls  err  cost       proactive  reminders  alerts")
    for d in rep["days"]:
        L.append("  %s  %5d  %3d  %-9s  %9d  %9d  %6d" % (
            d["day"], d["calls"], d["errors"], _fmt_money(d["cost_usd"]),
            d["proactive_pushes"], d["reminder_pushes"], d["container_alerts"]))
    L.append("  (proactive = autonomy push sent; reminders = pushed reminder count; alerts = container-down alerts, pushed only in auto mode)")
    L.append("  (routine pushes from the web app are not in these tables)")
    L.append("")

    total_logs = sum(x["count"] for x in rep["log_counts"])
    L.append("Autonomy log (window): %d rows" % total_logs)
    for x in rep["log_counts"][:20]:
        L.append("  %-16s %-18s %3d" % (x["kind"][:16], x["decision"][:18], x["count"]))
    if not rep["log_counts"]:
        L.append("  (none)")
    d = rep.get("daemon") or {}
    if d.get("starts"):
        L.append("  mind_daemon: %d starts, %d clean stops, %d starts with no STOPPED row | last start %s" % (
            d["starts"], d.get("clean_stops", 0), d.get("no_stop_rows", 0), d.get("last_start") or "-"))
    L.append("  pushes: proactive %d (app only %d) | proactive blocked %d | reminders %d | container alerts %d" % (
        pushes["proactive_pushed"], pushes["proactive_app_only"], pushes["proactive_blocked"],
        pushes["reminders"], pushes["container_alerts"]))
    L.append("")

    el = rep.get("error_log")
    if el is None:
        L.append("Error log: table not found")
    else:
        L.append("Error log (window): %d entries, %d occurrences (lifetime count per row)" % (
            el["entries"], el["occurrences"]))
        for it in el["items"][:8]:
            L.append("  %-14s %4d  %s  (last %s)" % (
                it["source"][:14], it["count"], it["message"][:90], it["last_at"]))
    L.append("")

    sl = rep.get("sleep")
    if sl:
        L.append("Sleep (%s, window): %.2f h asleep = %.1f%% of window%s" % (
            sl.get("source", "life_timeline"), sl["asleep_hours"], sl["share_pct"],
            "" if sl.get("complete", True) else " (lower bound)"))
        L.append("  last sleep: %s | last wake: %s" % (sl["last_sleep"] or "-", sl["last_wake"] or "-"))
        for note in sl.get("notes") or []:
            L.append("  note: %s" % note)
    else:
        L.append("Sleep: no sleep log or life_timeline table found")
    world = rep.get("world") or {}
    L.append("  world_state: sleeping=%s | sleep_started_at=%s | woke_at=%s | mood=%s" % (
        _short(world.get("sleeping", "?")), world.get("sleep_started_at") or "-",
        world.get("woke_at") or "-", world.get("mood") or "-"))
    L.append("")

    L.append("State now:")
    for k in STATE_KEYS:
        if k in rep["state"]:
            L.append("  %-20s %s" % (k, _short(rep["state"][k])))
    if not rep["state"]:
        L.append("  (no self_state rows)")
    L.append("")

    s = rep["settings"]
    L.append("Settings:")
    L.append("  autonomy_mode=%s | proactive_interval_min=%s | agent_turn_interval_min=%s | agent_turn_daily_max=%s" % (
        _short(s["autonomy_mode"]), _short(s["proactive_interval_min"]), _short(s["agent_turn_interval_min"]), _short(s["agent_turn_daily_max"])))
    L.append("  event_wake_daily_max=%s | event_wake_cooldown_sec=%s | cloud_daily_cap_usd=%s | ntfy_enabled=%s" % (
        _short(s["event_wake_daily_max"]), _short(s["event_wake_cooldown_sec"]), _short(s["cloud_daily_cap_usd"]), _short(s["ntfy_enabled"])))
    L.append("  mind living=%s/%s | mind deep=%s/%s | perm_docker_restart=%s" % (
        _short(s["mind_living_provider"]), _short(s["mind_living_model"] or "(default)"),
        _short(s["mind_deep_provider"]), _short(s["mind_deep_model"] or "(default)"), _short(s["perm_docker_restart"])))
    L.append("  local model=%s | cloud model=%s | num_ctx=%s" % (
        _short(s["model"]), _short(s["turbo_model"]), _short(s["num_ctx"])))
    L.append("")

    L.append("Live snapshot:")
    live = rep.get("live") or {}
    procs = live.get("processes") or []
    if procs:
        for p in procs:
            age = p.get("age_seconds")
            extra = (" | up %s" % _fmt_span(age)) if age is not None else ""
            L.append("  %-11s pid %-7d RSS %s, peak %s%s" % (
                p["service"], p["pid"], _fmt_bytes(p["rss_bytes"]), _fmt_bytes(p["peak_rss_bytes"]), extra))
    else:
        L.append("  gracie / gracie-mind: not found (run this on the Pi)")
    mem = live.get("mem") or {}
    if mem:
        L.append("  memory: %s available of %s" % (_fmt_bytes(mem.get("available_bytes")), _fmt_bytes(mem.get("total_bytes"))))
    ld = live.get("load") or {}
    if ld:
        L.append("  load: %.2f %.2f %.2f on %s cores" % (ld["1m"], ld["5m"], ld["15m"], ld["cores"]))
    if live.get("uptime_hours") is not None:
        L.append("  uptime: %.1f h" % live["uptime_hours"])
    temps = live.get("temps") or []
    if temps:
        L.append("  temp: " + " | ".join("%s %.1f C (%.1f F)" % (t["zone"], t["c"], t["f"]) for t in temps))
    else:
        L.append("  temp: n/a (no readable thermal zone)")
    upd = live.get("update")
    if upd:
        err = (" | error: " + upd["last_error"]) if upd.get("last_error") else ""
        L.append("  update: %s%s | checked %s" % (upd.get("last_result") or "(no result)", err, upd.get("last_check") or "-"))
    else:
        L.append("  update: no status file found")
    return "\n".join(L)


# ----------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only baseline report for Gracie's mind (Phase 0).")
    ap.add_argument("--db", help="path to the Gracie SQLite database (default: same rules as the app and .env)")
    ap.add_argument("--hours", type=float, default=24.0, help="window size in hours (default 24)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    mode_grp = ap.add_mutually_exclusive_group()
    mode_grp.add_argument("--pause", action="store_true",
                          help="set autonomy_mode=paused (stops autonomous calls at the next tick) and exit; writes one setting")
    mode_grp.add_argument("--resume", action="store_true",
                          help="set autonomy_mode=auto and exit; writes one setting")
    args = ap.parse_args(argv)
    if not (args.hours > 0):
        ap.error("--hours must be greater than 0")

    db_path = resolve_db(args.db)
    if not os.path.isfile(db_path):
        print("mind_baseline: database not found: %s" % db_path, file=sys.stderr)
        return 2
    if args.pause or args.resume:
        target = "paused" if args.pause else "auto"
        try:
            previous = set_autonomy_mode(db_path, target)
        except (sqlite3.Error, ValueError) as e:
            print("mind_baseline: cannot change autonomy_mode: %s" % e, file=sys.stderr)
            return 2
        if previous == target:
            print("autonomy_mode: %s (unchanged)" % target)
        else:
            print("autonomy_mode: %s -> %s" % (previous, target))
        if target == "paused":
            print("Autonomous mind calls stop at the next tick (up to about 4 min if a model call is running now).")
            print("Chat and manual buttons still call models.")
        else:
            print("The mind reads the new mode at its next tick and starts waking again.")
        return 0
    conn = None
    try:
        conn = connect_ro(db_path)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
    except sqlite3.Error as e:
        if conn is not None:
            conn.close()
        print("mind_baseline: cannot open %s read-only: %s" % (db_path, e), file=sys.stderr)
        print("Run as the user that owns the database (for example: sudo -u pi ...), or pass --db.", file=sys.stderr)
        return 2
    try:
        rep = build_report(conn, datetime.now().replace(microsecond=0), args.hours)
    finally:
        conn.close()

    snap = _db_snapshot(db_path)
    snap["journal_mode"] = rep["db"].get("journal_mode", "")
    rep["db"] = snap
    rep["engine"] = _engine_label()
    rep["live"] = live_snapshot()

    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(format_text(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
