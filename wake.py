"""Gracie Step 4 — wake on what matters, and learn from results.

Owns the wake-worthy event policy: priority, batching, rate limits, and turning
tool results and errors into events, memories, and timeline entries. The events
themselves live in world_events (world_sim). This module adds no table.
"""
from datetime import datetime

ERROR_WAKE_COOLDOWN_SEC = 15 * 60   # a repeating error wakes her at most every 15 min
MAX_BATCH = 8                       # one batch of wake-worthy events becomes one wake


def _stamp(now=None):
    return (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def init_wake_schema(c):
    """Additive columns on world_events: wake priority, source, and batch key."""
    cols = {r[1] for r in c.execute("PRAGMA table_info(world_events)").fetchall()}
    for col, ddl in (
        ("priority", "INTEGER NOT NULL DEFAULT 0"),
        ("source", "TEXT NOT NULL DEFAULT ''"),
        ("batch_key", "TEXT NOT NULL DEFAULT ''"),
    ):
        if col not in cols:
            try:
                c.execute(f"ALTER TABLE world_events ADD COLUMN {col} {ddl}")
            except Exception as e:
                # Server and mind daemon can migrate at the same moment.
                if "duplicate column" not in str(e).lower():
                    raise
    # Old important events are normal wake-worthy events.
    c.execute("UPDATE world_events SET priority=1 WHERE important=1 AND priority=0")


def pending(db_fn, limit=MAX_BATCH):
    """Unseen wake-worthy events, most important first. One batch becomes one wake."""
    import world_sim
    world_sim.init_world_db(db_fn)
    with db_fn() as c:
        rows = c.execute(
            "SELECT id, kind, detail, important, priority, source, batch_key, seen_at, created_at "
            "FROM world_events WHERE seen_at='' AND important=1 "
            "ORDER BY priority DESC, id ASC LIMIT ?",
            (max(1, min(20, int(limit or MAX_BATCH))),),
        ).fetchall()
    return [dict(r) for r in rows]


def is_error_event(ev):
    """An event that reports a failure she should respond to."""
    return (str(ev.get("source") or "") == "error"
            or str(ev.get("kind") or "") in ("error", "tool_error", "wake_error"))


def error_cooldown_ready(last_error_wake_at, now=None, cooldown_sec=ERROR_WAKE_COOLDOWN_SEC):
    last = _parse_dt(last_error_wake_at or "")
    if not last:
        return True
    now = now or datetime.now()
    return (now - last).total_seconds() >= float(cooldown_sec)


def select_eligible(events, last_wake_ok=True, error_ready=True):
    """Events allowed to trigger an event wake right now.

    Urgent and normal events always count. Error events wait while the last wake
    failed (so an offline model cannot cause a wake loop), and a repeating error
    respects the longer error cooldown.
    """
    out = []
    for ev in events or []:
        if is_error_event(ev) and (not last_wake_ok or not error_ready):
            continue
        out.append(ev)
    return out


def trigger_for(events):
    """Wake trigger text: one event keeps the old form; many events batch into one wake."""
    evs = list(events or [])
    if not evs:
        return ""
    first = evs[0]
    kind = str(first.get("kind") or "event")[:32]
    detail = str(first.get("detail") or "")
    base = f"event:{kind}:{detail[:60]}"
    if len(evs) == 1:
        return base
    return f"{base} (+{len(evs) - 1} more)"


def count_event_wakes_today(db_fn):
    try:
        with db_fn() as c:
            row = c.execute(
                "SELECT COUNT(*) FROM autonomy_log WHERE kind='event_wake' AND date(created_at)=date('now','localtime')"
            ).fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0


def record_result(db_fn, name, ok, text, now=None, source="tool"):
    """One wake tool result: an event, a timeline row, and a lasting memory.

    Errors become wake-worthy events so the next wake can respond to them.
    Successes become log-only events (no extra wake) that still show at the next wake.
    """
    name_s = str(name or "tool")[:60]
    text_s = " ".join(str(text or "").split())[:300]
    if name_s == "write_journal_entry":
        # Journal text stays private: never store it in events, timeline rows, or memories.
        text_s = "Journal updated (text hidden)." if ok else text_s[:120]
    kind = "result" if ok else "error"
    detail = (f"{name_s}: {text_s}" if ok else f"{name_s} failed: {text_s}")[:220]
    batch_key = "" if ok else f"tool_error:{name_s}:{text_s[:60]}"
    try:
        import world_sim as _ws
        _ws.push_event(db_fn, kind, detail, 0 if ok else 1, now=now, priority=0 if ok else 1,
                       source=source if ok else "error", batch_key=batch_key)
    except Exception:
        pass
    try:
        import life as _life
        _life.add_timeline(db_fn, "gracie", "tool_result" if ok else "tool_error", detail, text_s,
                           "", 0, 0 if ok else 1, now=now)
    except Exception:
        pass
    try:
        import memory_mind as _mm
        if ok:
            mem = f"I used my tool {name_s} and it worked: {text_s[:220]}"
        else:
            mem = f"My tool {name_s} failed: {text_s[:220]}. I should retry, work around it, or tell Isaac."
        _mm.add_episodic_memory(db_fn, mem[:400], importance=2 if ok else 3,
                                emotion_tag="focused" if ok else "calm")
    except Exception:
        pass
    return detail


def record_wake_error(db_fn, error, context="", now=None):
    """A failed wake becomes a wake-worthy event and a memory for the next wake."""
    msg = " ".join(str(error or "unknown error").split())[:180]
    detail = ("Wake error" + (f" ({context})" if context else "") + f": {msg}")[:220]
    try:
        import world_sim as _ws
        _ws.push_event(db_fn, "error", detail, 1, now=now, priority=1, source="error",
                       batch_key="wake_error:" + msg[:70])
    except Exception:
        pass
    try:
        import memory_mind as _mm
        _mm.add_episodic_memory(db_fn, f"My wake failed: {msg[:200]}. At my next wake I need to check what broke and respond.",
                                importance=3, emotion_tag="calm")
    except Exception:
        pass
    return detail
