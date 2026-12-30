#!/usr/bin/env python3
"""Read-only baseline report for Gracie's mind (Phase 0 of docs/asyncio-mind-design.md).

The report comes from the live SQLite database plus a live OS snapshot. It runs
only SELECT and read-only PRAGMA statements, opens the database with mode=ro,
makes no model or network calls, and writes nothing.

On the Pi, as the user that owns the database:

    python3 scripts/mind_baseline.py
    python3 scripts/mind_baseline.py --hours 24 --json

It shows: window summary, DB and WAL sizes, mind_feed rows by trigger, model
calls (latency, tokens, cost by provider and trigger), cost and pushes per day,
autonomy_log counts, sleep share from life_timeline, current state and settings,
and RSS, memory, load, uptime, and CPU temperature when the OS files exist.
"""
import argparse
import glob
import json
import math
import os
import re
import shutil
import sqlite3
import sys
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
    for key in ("GRACIE_DB_PATH", "GABRIEL_DB_PATH", "GRACIE_DB", "DB_PATH"):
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
    triggers = {}
    for c in calls:
        _add_call(total, c)
        prov = str(c.get("provider") or c.get("backend") or "unknown").strip() or "unknown"
        _add_call(providers.setdefault(prov, _new_bucket()), c)
        _add_call(triggers.setdefault(_trigger_group(c.get("trigger")), _new_bucket()), c)
    errors = []
    for c in calls:
        if not int(c.get("ok") or 0):
            errors.append({
                "created_at": c.get("created_at") or "",
                "trigger": str(c.get("trigger") or ""),
                "error": str(c.get("error") or "")[:160],
            })
    out = _finish_bucket(total)
    out["total"] = out.pop("calls")
    out["by_provider"] = {k: _finish_bucket(v) for k, v in sorted(providers.items(), key=lambda kv: (-kv[1]["calls"], kv[0]))}
    out["by_trigger"] = {k: _finish_bucket(v) for k, v in sorted(triggers.items(), key=lambda kv: (-kv[1]["calls"], kv[0]))}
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
    return {
        "counts": ordered,
        "pushes": {
            "proactive_pushed": pushed,
            "proactive_app_only": len(proactive_sent) - pushed,
            "proactive_blocked": blocked,
            "reminders": reminders,
            "container_alerts": alerts,
        },
    }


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


def _sleep_section(rows, start, end):
    """Sleep share from life_timeline rows (kind 'sleep' = fell asleep, 'wake' = woke up)."""
    if rows is None:
        return None
    asleep_since = None
    intervals = []
    last_sleep = last_wake = None
    for r in rows:
        at = _parse_ts(r.get("at"))
        if at is None:
            continue
        kind = str(r.get("kind") or "")
        if kind == "sleep":
            last_sleep = at if last_sleep is None or at > last_sleep else last_sleep
            if asleep_since is None:
                asleep_since = at
        elif kind == "wake":
            last_wake = at if last_wake is None or at > last_wake else last_wake
            if asleep_since is not None:
                if at > asleep_since:
                    intervals.append((asleep_since, at))
                asleep_since = None
    if asleep_since is not None and end > asleep_since:
        intervals.append((asleep_since, end))
    total = 0.0
    for a, b in intervals:
        lo, hi = max(a, start), min(b, end)
        if hi > lo:
            total += (hi - lo).total_seconds()
    window_sec = max(1.0, (end - start).total_seconds())
    return {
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
    timeline = _rows(conn, "SELECT at, kind FROM life_timeline WHERE kind IN ('sleep','wake') ORDER BY at, id")
    state_rows = _rows(conn, "SELECT key, value FROM self_state") or []
    setting_rows = _rows(conn, "SELECT key, value FROM settings") or []
    world_rows = _rows(conn, "SELECT * FROM world_state WHERE id=1 LIMIT 1") or []

    log = _log_section(logs_window)
    return {
        "generated_at": _fmt(now),
        "window": {"hours": float(hours), "start": start_s, "end": end_s},
        "db": {"journal_mode": journal_mode},
        "calls": _calls_section(calls_window),
        "feed": _feed_section(feed_window),
        "log_counts": log["counts"],
        "pushes": log["pushes"],
        "days": _days_section(calls_week, logs_week, end),
        "sleep": _sleep_section(timeline, start, end),
        "state": _state_section(state_rows),
        "settings": _settings_section(setting_rows),
        "world": _world_section(world_rows[0] if world_rows else None),
    }


# ----------------------------------------------------------------------- live

def _read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _load_processes():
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
        out.append({"service": service, "pid": int(name), "rss_bytes": rss, "peak_rss_bytes": peak, "cmd": cmd[:160]})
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


def live_snapshot():
    try:
        l1, l5, l15 = os.getloadavg()
        load = {"1m": round(l1, 2), "5m": round(l5, 2), "15m": round(l15, 2), "cores": os.cpu_count() or 0}
    except OSError:
        load = {}
    uptime_hours = None
    raw = _read_text("/proc/uptime").split()
    if raw:
        try:
            uptime_hours = round(float(raw[0]) / 3600.0, 1)
        except ValueError:
            pass
    return {"processes": _load_processes(), "mem": _load_meminfo(), "load": load,
            "temps": _load_thermal(), "uptime_hours": uptime_hours}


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
    if calls["by_trigger"]:
        L.append("  by trigger:")
        for trig, b in list(calls["by_trigger"].items())[:12]:
            L.append("    %-24s %3d calls  %-9s avg %s" % (
                trig[:24], b["calls"], _fmt_money(b["cost_usd"]), _fmt_dur(b["latency_ms"]["avg"])))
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
    L.append("  pushes: proactive %d (app only %d) | proactive blocked %d | reminders %d | container alerts %d" % (
        pushes["proactive_pushed"], pushes["proactive_app_only"], pushes["proactive_blocked"],
        pushes["reminders"], pushes["container_alerts"]))
    L.append("")

    sl = rep.get("sleep")
    if sl:
        L.append("Sleep (life_timeline, window): %.2f h asleep = %.1f%% of window" % (sl["asleep_hours"], sl["share_pct"]))
        L.append("  last sleep: %s | last wake: %s" % (sl["last_sleep"] or "-", sl["last_wake"] or "-"))
    else:
        L.append("Sleep: life_timeline table not found")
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
    L.append("")

    L.append("Live snapshot:")
    live = rep.get("live") or {}
    procs = live.get("processes") or []
    if procs:
        for p in procs:
            L.append("  %-11s pid %-7d RSS %s, peak %s" % (
                p["service"], p["pid"], _fmt_bytes(p["rss_bytes"]), _fmt_bytes(p["peak_rss_bytes"])))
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
    return "\n".join(L)


# ----------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only baseline report for Gracie's mind (Phase 0).")
    ap.add_argument("--db", help="path to the Gracie SQLite database (default: same rules as the app and .env)")
    ap.add_argument("--hours", type=float, default=24.0, help="window size in hours (default 24)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args(argv)
    if not (args.hours > 0):
        ap.error("--hours must be greater than 0")

    db_path = resolve_db(args.db)
    if not os.path.isfile(db_path):
        print("mind_baseline: database not found: %s" % db_path, file=sys.stderr)
        return 2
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
