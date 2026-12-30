"""Gracie Step 3 — standing wants and a continuous life.

Owns the long-running projects she chose, one shared timeline, one live state,
the zero-model body clock, sleep notes, and the local rule-based reflex layer.
All functions use the same SQLite database as the rest of her mind.
"""
import threading
from datetime import datetime

import mood_engine

PROJECT_STATUSES = ("active", "parked", "done", "dropped")
MAX_ACTIVE_PROJECTS = 3
PROJECT_STEP_DEFAULT = 20
BODY_DRIFT_STEP_SEC = 240       # needs move one step every 4 minutes
MOOD_SETTLE_SEC = 60            # slow mood change: a new mood must hold for 60 s
REFLEX_MIN_SEC = 30             # reflex layer runs at most every 30 s
TIMELINE_LIMIT = 500


def _stamp(now=None):
    return (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")


def _parse(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _clamp(v, lo=0, hi=100):
    try:
        return max(lo, min(hi, int(round(float(v)))))
    except Exception:
        return lo


def _tl(c, actor, kind, summary, detail="", mood="", project_id=0, importance=0, at=None):
    """Write one row to the shared timeline using an open connection."""
    c.execute(
        "INSERT INTO life_timeline(at, actor, kind, summary, detail, mood, project_id, importance) VALUES(?,?,?,?,?,?,?,?)",
        (str(at or _stamp())[:19], str(actor or "gracie")[:20], str(kind or "")[:40],
         str(summary or "")[:240], str(detail or "")[:500], str(mood or "")[:24],
         int(project_id or 0), 1 if importance else 0),
    )
    c.execute("DELETE FROM life_timeline WHERE id NOT IN (SELECT id FROM life_timeline ORDER BY id DESC LIMIT ?)", (TIMELINE_LIMIT,))


def _sleep_log(c, kind, at, until=""):
    """Append one durable sleep/wake row. life_timeline is capped; this log is kept.

    Best effort: a log failure must never block sleep or wake.
    """
    try:
        c.execute("INSERT INTO life_sleep_log(at, kind, until) VALUES(?,?,?)",
                  (str(at)[:19], str(kind)[:12], str(until or "")[:80]))
    except Exception:
        pass


def init_life_schema(c):
    """Create Step 3 tables and additive columns. Called from world_sim.init_world_db."""
    c.execute("""CREATE TABLE IF NOT EXISTS life_projects(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        why TEXT NOT NULL DEFAULT '',
        next_step TEXT NOT NULL DEFAULT '',
        progress INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active',
        step_count INTEGER NOT NULL DEFAULT 0,
        last_step TEXT NOT NULL DEFAULT '',
        outcome TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        last_worked_at TEXT NOT NULL DEFAULT '',
        finished_at TEXT NOT NULL DEFAULT ''
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS life_timeline(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        actor TEXT NOT NULL DEFAULT 'gracie',
        kind TEXT NOT NULL DEFAULT '',
        summary TEXT NOT NULL DEFAULT '',
        detail TEXT NOT NULL DEFAULT '',
        mood TEXT NOT NULL DEFAULT '',
        project_id INTEGER NOT NULL DEFAULT 0,
        importance INTEGER NOT NULL DEFAULT 0
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS life_sleep_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        kind TEXT NOT NULL DEFAULT '',
        until TEXT NOT NULL DEFAULT ''
    )""")
    if not c.execute("SELECT 1 FROM life_sleep_log LIMIT 1").fetchone():
        c.execute("INSERT INTO life_sleep_log(at, kind, until) VALUES(?, 'log_start', '')", (_stamp(),))
    st_cols = {r[1] for r in c.execute("PRAGMA table_info(world_state)").fetchall()}
    for col, ddl in (
        ("mood", "TEXT NOT NULL DEFAULT 'content'"),
        ("mood_at", "TEXT NOT NULL DEFAULT ''"),
        ("body_clock_at", "TEXT NOT NULL DEFAULT ''"),
        ("drift_sec", "INTEGER NOT NULL DEFAULT 0"),
        ("sleeping", "INTEGER NOT NULL DEFAULT 0"),
        ("sleep_started_at", "TEXT NOT NULL DEFAULT ''"),
        ("sleep_until", "TEXT NOT NULL DEFAULT ''"),
        ("woke_at", "TEXT NOT NULL DEFAULT ''"),
        ("sleep_update", "TEXT NOT NULL DEFAULT ''"),
        ("mood_candidate", "TEXT NOT NULL DEFAULT ''"),
        ("mood_candidate_since", "TEXT NOT NULL DEFAULT ''"),
        ("last_reflex_at", "TEXT NOT NULL DEFAULT ''"),
        ("reflex_count", "INTEGER NOT NULL DEFAULT 0"),
        ("last_reflex_kind", "TEXT NOT NULL DEFAULT ''"),
    ):
        if col not in st_cols:
            try:
                c.execute(f"ALTER TABLE world_state ADD COLUMN {col} {ddl}")
            except Exception as e:
                if "duplicate column" not in str(e).lower():
                    raise
    it_cols = {r[1] for r in c.execute("PRAGMA table_info(world_intentions)").fetchall()}
    if "project_id" not in it_cols:
        try:
            c.execute("ALTER TABLE world_intentions ADD COLUMN project_id INTEGER NOT NULL DEFAULT 0")
        except Exception as e:
            if "duplicate column" not in str(e).lower():
                raise


def init_life_db(db_fn):
    import world_sim
    world_sim.init_world_db(db_fn)


def _add_mem(db_fn, content, importance=2, emotion_tag="warm"):
    try:
        import memory_mind
        memory_mind.add_episodic_memory(db_fn, str(content)[:400], importance=importance, emotion_tag=emotion_tag)
    except Exception:
        pass


# ---------- shared timeline ----------

def add_timeline(db_fn, actor, kind, summary, detail="", mood="", project_id=0, importance=0, now=None):
    import world_sim
    world_sim.init_world_db(db_fn)
    try:
        with db_fn() as c:
            _tl(c, actor, kind, summary, detail, mood, project_id, importance, at=_stamp(now))
        return True
    except Exception:
        return False


def list_timeline(db_fn, limit=20, actor=None, project_id=None):
    import world_sim
    world_sim.init_world_db(db_fn)
    lim = max(1, min(200, int(limit or 20)))
    with db_fn() as c:
        q = "SELECT * FROM life_timeline WHERE 1=1"
        args = []
        if actor:
            q += " AND actor=?"
            args.append(str(actor))
        if project_id:
            q += " AND project_id=?"
            args.append(int(project_id))
        q += " ORDER BY id DESC LIMIT ?"
        args.append(lim)
        return [dict(r) for r in c.execute(q, tuple(args)).fetchall()]


# ---------- projects (standing wants) ----------

def _p_row(c, pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return None
    r = c.execute("SELECT * FROM life_projects WHERE id=?", (pid,)).fetchone()
    return dict(r) if r else None


def list_projects(db_fn, status="all", limit=20):
    import world_sim
    world_sim.init_world_db(db_fn)
    lim = max(1, min(100, int(limit or 20)))
    st = str(status or "all").strip().lower()
    with db_fn() as c:
        if st in PROJECT_STATUSES:
            rows = c.execute(
                "SELECT * FROM life_projects WHERE status=? ORDER BY updated_at DESC, id DESC LIMIT ?",
                (st, lim),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM life_projects ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'parked' THEN 1 ELSE 2 END, "
                "updated_at DESC, id DESC LIMIT ?",
                (lim,),
            ).fetchall()
    return [dict(r) for r in rows]


def get_project(db_fn, pid):
    import world_sim
    world_sim.init_world_db(db_fn)
    with db_fn() as c:
        return _p_row(c, pid)


def resolve_project(db_fn, project_id=None, title=""):
    """Find one project by id, exact-ish title, or fall back to the most recent active one."""
    rows = list_projects(db_fn, status="all", limit=50)
    if project_id:
        try:
            pid = int(project_id)
        except (TypeError, ValueError):
            pid = 0
        for r in rows:
            if r["id"] == pid:
                return r
        got = get_project(db_fn, pid)
        if got:
            return got
    title_s = " ".join(str(title or "").split()).strip().lower()
    if title_s:
        for r in rows:
            if r["title"].strip().lower() == title_s:
                return r
        for r in rows:
            if title_s in r["title"].strip().lower() or r["title"].strip().lower() in title_s:
                return r
    for r in rows:
        if r["status"] == "active":
            return r
    return None


def _active_count(c):
    return int(c.execute("SELECT COUNT(*) FROM life_projects WHERE status='active'").fetchone()[0])


def create_project(db_fn, title, why="", next_step="", now=None):
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    title_s = " ".join(str(title or "").split())[:120]
    if not title_s:
        raise ValueError("project title is required")
    why_s = str(why or "").strip()[:400]
    next_s = str(next_step or "").strip()[:240]
    with db_fn() as c:
        existing = c.execute(
            "SELECT * FROM life_projects WHERE status='active' AND lower(trim(title))=lower(?)", (title_s,)
        ).fetchone()
        if existing:
            if why_s or next_s:
                c.execute(
                    "UPDATE life_projects SET why=CASE WHEN ?!='' THEN ? ELSE why END, "
                    "next_step=CASE WHEN ?!='' THEN ? ELSE next_step END, updated_at=? WHERE id=?",
                    (why_s, why_s, next_s, next_s, stamp, existing["id"]),
                )
            return _p_row(c, existing["id"])
        if _active_count(c) >= MAX_ACTIVE_PROJECTS:
            raise ValueError(f"only {MAX_ACTIVE_PROJECTS} active projects at a time; park or finish one first")
        cur = c.execute(
            "INSERT INTO life_projects(title, why, next_step, progress, status, created_at, updated_at) VALUES(?,?,?,0,'active',?,?)",
            (title_s, why_s, next_s, stamp, stamp),
        )
        row = _p_row(c, cur.lastrowid)
        _tl(c, "gracie", "project_start", f"Started project: {title_s}", why_s, "", row["id"], 1, at=stamp)
    _add_mem(db_fn, f"I started a project: '{title_s}'" + (f", because {why_s}" if why_s else "")
             + (f". Next step: {next_s}." if next_s else "."), importance=3, emotion_tag="proud")
    return row


def update_project(db_fn, pid, now=None, **fields):
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    with db_fn() as c:
        row = _p_row(c, pid)
        if not row:
            raise ValueError("project not found")
        new = dict(row)
        for key in ("title", "why", "next_step", "outcome"):
            if key in fields and fields[key] is not None:
                new[key] = str(fields[key]).strip()[:400 if key in ("why", "outcome") else 240]
        if "progress" in fields and fields["progress"] is not None:
            new["progress"] = _clamp(fields["progress"])
        status_old = row["status"]
        if fields.get("status"):
            status_new = str(fields["status"]).strip().lower()
            if status_new not in PROJECT_STATUSES:
                raise ValueError(f"status must be one of {', '.join(PROJECT_STATUSES)}")
            if status_new == "active" and status_old != "active" and _active_count(c) >= MAX_ACTIVE_PROJECTS:
                raise ValueError(f"only {MAX_ACTIVE_PROJECTS} active projects at a time; park or finish one first")
            if status_new == "done":
                new["progress"] = 100
                new["finished_at"] = stamp
            elif status_new == "active":
                new["finished_at"] = ""
            new["status"] = status_new
        new["updated_at"] = stamp
        c.execute(
            "UPDATE life_projects SET title=?, why=?, next_step=?, outcome=?, progress=?, status=?, updated_at=?, finished_at=? WHERE id=?",
            (new["title"], new["why"], new["next_step"], new["outcome"], new["progress"], new["status"],
             new["updated_at"], new["finished_at"], new["id"]),
        )
        got = _p_row(c, new["id"])
        if new["status"] != status_old:
            k_in = {"parked": "project_park", "done": "project_done", "active": "project_resume", "dropped": "project_drop"}
            summary = {"parked": "Parked project", "done": "Finished project", "active": "Resumed project", "dropped": "Dropped project"}.get(new["status"], "Project updated")
            _tl(c, "gracie", k_in.get(new["status"], "project_update"), f"{summary}: {got['title']}",
                got["outcome"], "", got["id"], 1 if new["status"] in ("done", "parked", "dropped") else 0, at=stamp)
    return got


def step_project(db_fn, pid, step="", next_step=None, progress_delta=PROJECT_STEP_DEFAULT, why="", tool_summary="", now=None):
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    try:
        delta = max(1, min(60, int(progress_delta if progress_delta is not None else PROJECT_STEP_DEFAULT)))
    except (TypeError, ValueError):
        delta = PROJECT_STEP_DEFAULT
    with db_fn() as c:
        row = _p_row(c, pid)
        if not row:
            raise ValueError("project not found")
        if row["status"] != "active":
            raise ValueError(f"project '{row['title']}' is {row['status']}, not active")
        progress = _clamp(int(row["progress"] or 0) + delta)
        step_s = " ".join(str(step or row["next_step"] or "Advanced a small step").split())[:260]
        if tool_summary:
            step_s = (step_s + " Tools: " + " ".join(str(tool_summary).split()))[:380]
        if next_step is not None and str(next_step).strip():
            next_s = " ".join(str(next_step).split())[:240]
        elif progress >= 100:
            next_s = ""
        else:
            next_s = row["next_step"] or ""
        c.execute(
            "UPDATE life_projects SET progress=?, next_step=?, step_count=step_count+1, last_step=?, "
            "updated_at=?, last_worked_at=? WHERE id=?",
            (progress, next_s, step_s, stamp, stamp, row["id"]),
        )
        got = _p_row(c, row["id"])
        _tl(c, "gracie", "project_step", f"Project step: {got['title']} ({progress}%)", step_s, "", got["id"], 1, at=stamp)
    _add_mem(db_fn, f"I worked on my project '{got['title']}': {step_s} It is now {progress}% done."
             + (f" My reason: {why}." if why else "")
             + (f" Next step: {got['next_step']}." if got.get("next_step") else "."), importance=3, emotion_tag="proud")
    return got


def park_project(db_fn, pid, reason="", now=None):
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    reason_s = str(reason or "").strip()[:300] or "Set it aside for now"
    with db_fn() as c:
        row = _p_row(c, pid)
        if not row:
            raise ValueError("project not found")
        if row["status"] != "active":
            raise ValueError(f"project '{row['title']}' is {row['status']}, not active")
        c.execute("UPDATE life_projects SET status='parked', outcome=?, updated_at=? WHERE id=?", (reason_s, stamp, row["id"]))
        got = _p_row(c, row["id"])
        _tl(c, "gracie", "project_park", f"Parked project: {got['title']}", reason_s, "", got["id"], 1, at=stamp)
    _add_mem(db_fn, f"I parked my project '{got['title']}'. Reason: {reason_s}.", importance=3, emotion_tag="calm")
    return got


def finish_project(db_fn, pid, reason="", now=None):
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    reason_s = str(reason or "").strip()[:300] or "Finished it"
    with db_fn() as c:
        row = _p_row(c, pid)
        if not row:
            raise ValueError("project not found")
        if row["status"] not in ("active", "parked"):
            raise ValueError(f"project '{row['title']}' is already {row['status']}")
        c.execute(
            "UPDATE life_projects SET status='done', progress=100, outcome=?, updated_at=?, finished_at=? WHERE id=?",
            (reason_s, stamp, stamp, row["id"]),
        )
        got = _p_row(c, row["id"])
        _tl(c, "gracie", "project_done", f"Finished project: {got['title']}", reason_s, "proud", got["id"], 1, at=stamp)
    _add_mem(db_fn, f"I finished my project '{got['title']}'. Reason: {reason_s}.", importance=4, emotion_tag="proud")
    return got


def resume_project(db_fn, pid, now=None):
    return update_project(db_fn, pid, now=now, status="active")


def projects_brief(db_fn, include_parked=True):
    try:
        rows = list_projects(db_fn, status="active", limit=10)
        parked = list_projects(db_fn, status="parked", limit=3) if include_parked else []
    except Exception:
        return "No active projects right now."
    if not rows and not parked:
        return "No active projects right now."
    lines = []
    for p in rows:
        lines.append(
            f"- #{p['id']} {p['title']} — {p['progress']}% done — why: {p['why'] or 'not written yet'} — "
            f"next: {p['next_step'] or 'choose the next small step'}"
        )
    if not rows:
        lines.append("- No active projects right now.")
    if parked:
        lines.append("Parked: " + "; ".join(f"#{p['id']} {p['title']} ({p['outcome'] or 'waiting'})" for p in parked))
    return "\n".join(lines)


# ---------- live state and the body clock ----------

def get_live_state(db_fn, now=None):
    """One live state: current room, body clock, mood, needs, action in progress, projects, timeline."""
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    with db_fn() as c:
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        it_row = c.execute("SELECT * FROM world_intentions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        it = dict(it_row) if it_row else None
        projects = [dict(r) for r in c.execute(
            "SELECT * FROM life_projects WHERE status='active' ORDER BY updated_at DESC, id DESC LIMIT 10"
        ).fetchall()]
        tl = [dict(r) for r in c.execute("SELECT * FROM life_timeline ORDER BY id DESC LIMIT 12").fetchall()]
        try:
            events = [dict(r) for r in c.execute("SELECT * FROM world_events WHERE seen_at='' ORDER BY id DESC LIMIT 6").fetchall()]
        except Exception:
            events = []
        isaac_recent = [dict(r) for r in c.execute(
            "SELECT * FROM life_timeline WHERE actor='isaac' ORDER BY id DESC LIMIT 4"
        ).fetchall()]

    action = None
    if it:
        started = _parse(it.get("started_at") or "")
        dur_min = max(1, int(it.get("duration_min") or 1))
        dur_sec = dur_min * 60
        elapsed_sec = int(max(0.0, (now - started).total_seconds())) if started else 0
        pct = min(100, int(round(elapsed_sec * 100.0 / dur_sec))) if dur_sec else 0
        action = {
            "id": it["id"], "what": it["what"], "why": it.get("why") or "",
            "action": it.get("action") or "rest", "room": it.get("room") or st.get("room") or "couch",
            "project_id": int(it.get("project_id") or 0),
            "started_at": it.get("started_at") or "", "due_at": it.get("due_at") or "",
            "duration_min": dur_min, "duration_sec": dur_sec, "elapsed_sec": elapsed_sec,
            "remaining_sec": max(0, dur_sec - elapsed_sec), "progress_min": min(dur_min, elapsed_sec // 60),
            "progress_pct": pct, "status": "in_progress" if elapsed_sec < dur_sec else "finishing",
        }
    room = st.get("room") or "couch"
    if room not in world_sim.ROOMS:
        room = "couch"
    mood = st.get("mood") or "content"
    woke_at = st.get("woke_at") or ""
    while_slept = st.get("sleep_update") or ""
    if while_slept and woke_at:
        wa = _parse(woke_at)
        if wa and (now - wa).total_seconds() > 1800:
            while_slept = ""
    return {
        "as_of": _stamp(now),
        "time_str": now.strftime("%-I:%M %p ET"),
        "day_str": now.strftime("%A, %b %-d"),
        "phase": world_sim._sky_phase(now),
        "room": room,
        "room_label": world_sim.ROOMS[room]["label"],
        "activity": st.get("activity") or "",
        "thought": st.get("thought") or "",
        "mood": mood,
        "mood_at": st.get("mood_at") or "",
        "sleeping": bool(int(st.get("sleeping") or 0)),
        "sleep_until": st.get("sleep_until") or "",
        "while_slept": while_slept,
        "woke_at": woke_at,
        "needs": {
            "energy": _clamp(st.get("energy"), 0, 100),
            "cafecito": _clamp(st.get("cafecito"), 0, 100),
            "curiosity": _clamp(st.get("curiosity"), 0, 100),
            "vibe": _clamp(st.get("vibe"), 0, 100),
        },
        "music_on": bool(int(st.get("music_on") or 0)),
        "now_playing": st.get("now_playing") or "",
        "lighting": st.get("lighting") or "violet",
        "tv_on": bool(int(st.get("tv_on") or 0)),
        "tv_channel": st.get("tv_channel") or "",
        "action": action,
        "projects": projects,
        "timeline": tl,
        "events": events,
        "isaac_recent": isaac_recent,
        "body_clock": {
            "interval_sec": 1,
            "last_tick_at": st.get("body_clock_at") or "",
            "clock": _stamp(now),
            "zero_model_calls": True,
        },
    }


def body_clock_tick(db_fn, now=None, sleeping=None):
    """One zero-model body clock step: time, needs drift, current action progress, slow mood change."""
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    with db_fn() as c:
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        last = _parse(st.get("body_clock_at") or "")
        elapsed = 0.0
        if last:
            elapsed = max(0.0, (now - last).total_seconds())
            if elapsed > 12 * 3600:
                elapsed = 12 * 3600.0
        energy = _clamp(st.get("energy"))
        vibe = _clamp(st.get("vibe"))
        curiosity = _clamp(st.get("curiosity"))
        cafecito = _clamp(st.get("cafecito"))
        sleep_flag = bool(int(st.get("sleeping") or 0)) if sleeping is None else bool(sleeping)

        rem = int(st.get("drift_sec") or 0) + int(elapsed)
        steps = rem // BODY_DRIFT_STEP_SEC
        rem = rem % BODY_DRIFT_STEP_SEC
        if steps:
            if sleep_flag:
                energy += steps * 2
                cafecito -= steps // 2
                if steps >= 2:
                    vibe += (1 if vibe < 60 else -1) * (steps // 2)
            else:
                energy -= steps
                cafecito -= steps
                curiosity += steps // 2
                if steps >= 3:
                    vibe += (1 if vibe < 55 else -1) * (steps // 3)
        energy, vibe, curiosity, cafecito = _clamp(energy), _clamp(vibe), _clamp(curiosity), _clamp(cafecito)

        it_row = c.execute("SELECT * FROM world_intentions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        it = dict(it_row) if it_row else None
        action_progress = None
        if it:
            dur_min = max(1, int(it.get("duration_min") or 1))
            dur_sec = dur_min * 60
            started = _parse(it.get("started_at") or "")
            elapsed_act = int(max(0.0, (now - started).total_seconds())) if started else 0
            if started and not sleep_flag:
                prog = min(dur_min, elapsed_act // 60)
                if prog != int(it.get("progress_min") or 0):
                    c.execute("UPDATE world_intentions SET progress_min=? WHERE id=?", (prog, it["id"]))
            action_progress = {
                "id": it["id"], "progress_min": min(dur_min, elapsed_act // 60),
                "duration_min": dur_min, "elapsed_sec": elapsed_act,
                "progress_pct": min(100, int(round(elapsed_act * 100.0 / dur_sec))) if dur_sec else 0,
            }

        mood = st.get("mood") or "content"
        act = (it or {}).get("action") or ""
        target = None
        try:
            import soul as _soul
            target = _soul.grounded_mood_target(
                db_fn, {"energy": energy, "cafecito": cafecito, "curiosity": curiosity, "vibe": vibe},
                action=act, sleeping=sleep_flag, now=now, music_on=bool(int(st.get("music_on") or 0)),
            )
        except Exception:
            target = None
        if not target:
            if sleep_flag:
                target = "calm"
            elif act == "rest":
                target = "calm"
            elif act in ("read", "journal"):
                target = "thoughtful"
            elif act in ("work", "craft", "use_device"):
                target = "focused"
            elif act == "vinyl":
                target = "content"
            elif energy < 25:
                target = "calm"
            elif curiosity >= 85:
                target = "thoughtful"
            elif cafecito < 20:
                target = "calm"
            else:
                ma = _parse(st.get("mood_at") or "")
                if ma and mood != "content" and (now - ma).total_seconds() >= 1800:
                    target = "content"
        cand = st.get("mood_candidate") or ""
        cand_since = _parse(st.get("mood_candidate_since") or "")
        new_cand, new_cand_since = cand, st.get("mood_candidate_since") or ""
        mood_at = st.get("mood_at") or ""
        if target and target != mood:
            if cand == target and cand_since and (now - cand_since).total_seconds() >= MOOD_SETTLE_SEC:
                mood = target
                mood_at = stamp
                _tl(c, "body", "mood", f"Mood settled to {target}", "", target, 0, 0, at=stamp)
                new_cand, new_cand_since = "", ""
            else:
                if cand != target or not cand_since:
                    new_cand, new_cand_since = target, stamp
        else:
            new_cand, new_cand_since = "", ""

        c.execute(
            "UPDATE world_state SET body_clock_at=?, drift_sec=?, energy=?, vibe=?, curiosity=?, cafecito=?, "
            "mood=?, mood_at=?, mood_candidate=?, mood_candidate_since=?, updated_at=datetime('now','localtime') WHERE id=1",
            (stamp, rem, energy, vibe, curiosity, cafecito, mood, mood_at, new_cand, new_cand_since),
        )
    return {
        "ok": True, "now": stamp, "elapsed_sec": round(elapsed, 1), "steps": steps,
        "sleeping": sleep_flag, "mood": mood,
        "needs": {"energy": energy, "cafecito": cafecito, "curiosity": curiosity, "vibe": vibe},
        "action_progress": action_progress, "cloud_calls": 0,
    }


def set_mood(db_fn, mood, reason="", now=None, actor="gracie"):
    """Record a mood update from a real choice or body event."""
    import world_sim
    world_sim.init_world_db(db_fn)
    mood_s = str(mood or "").strip().lower()
    if mood_s not in mood_engine.ALLOWED_MOODS:
        return None
    now = now or datetime.now()
    stamp = _stamp(now)
    with db_fn() as c:
        c.execute(
            "UPDATE world_state SET mood=?, mood_at=?, mood_candidate='', mood_candidate_since='' WHERE id=1",
            (mood_s, stamp),
        )
        _tl(c, actor, "mood", f"Mood: {mood_s}", str(reason or "")[:200], mood_s, 0, 0, at=stamp)
    try:
        import soul as _soul
        _soul.record_appraisal(db_fn, kind=str(actor or "gracie"), what=str(reason or "")[:160], mood=mood_s,
                               why=str(reason or "")[:200], now=now)
    except Exception:
        pass
    return mood_s


def begin_sleep(db_fn, until="", now=None):
    """Mark real sleep in the live state. The body clock keeps running; no model calls."""
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    with db_fn() as c:
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        if int(st.get("sleeping") or 0):
            return {"ok": True, "already": True, "sleep_started_at": st.get("sleep_started_at") or stamp}
        c.execute(
            "UPDATE world_state SET sleeping=1, sleep_started_at=?, sleep_until=?, woke_at='', sleep_update='' WHERE id=1",
            (stamp, str(until or "")[:80]),
        )
        _tl(c, "body", "sleep", "Fell asleep", str(until or "")[:200], st.get("mood") or "calm", 0, 0, at=stamp)
        _sleep_log(c, "sleep", stamp, until)
    world_sim.set_sleep_occupancy(db_fn, True)
    return {"ok": True, "already": False, "sleep_started_at": stamp, "until": str(until or "")}


def end_sleep(db_fn, now=None):
    """End sleep and return the short 'while you slept' update for her next wake."""
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    with db_fn() as c:
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        was = int(st.get("sleeping") or 0)
        start_s = st.get("sleep_started_at") or ""
        if not was and not start_s:
            return ""
        started = _parse(start_s)
        dur = max(0, int((now - started).total_seconds())) if started else 0
        hrs, mins = dur // 3600, (dur % 3600) // 60
        span = (f"{hrs}h {mins}m" if hrs else f"{mins}m")
        bits = []
        if start_s:
            try:
                rows = c.execute(
                    "SELECT actor, summary FROM life_timeline WHERE at >= ? AND at <= ? "
                    "AND kind NOT IN ('sleep','mood','reflex','wake') AND (actor='isaac' OR importance>=1) "
                    "ORDER BY id ASC LIMIT 5",
                    (start_s, stamp),
                ).fetchall()
                seen = set()
                for r in rows:
                    txt = f"{r['actor']}: {r['summary']}"
                    if txt not in seen:
                        bits.append(txt)
                        seen.add(txt)
            except Exception:
                bits = []
        need_txt = f"Energy {st.get('energy', 0)}%, cafecito {st.get('cafecito', 0)}%."
        update = f"While you slept {span}: {need_txt}"
        if bits:
            update += " Also: " + "; ".join(bits[:3]) + "."
        else:
            update += " The loft stayed quiet."
        update = update[:300]
        c.execute(
            "UPDATE world_state SET sleeping=0, sleep_started_at='', sleep_until='', woke_at=?, sleep_update=? WHERE id=1",
            (stamp, update),
        )
        _tl(c, "body", "wake", "Woke up", update, st.get("mood") or "content", 0, 0, at=stamp)
        _sleep_log(c, "wake", stamp)
    world_sim.set_sleep_occupancy(db_fn, False)
    return update


# ---------- local rule-based reflex layer ----------

def reflex_tick(db_fn, now=None):
    """Small local rules under the living mind: stay on task, stretch, sip, notice the window. Zero cloud calls."""
    import world_sim
    world_sim.init_world_db(db_fn)
    now = now or datetime.now()
    stamp = _stamp(now)
    with db_fn() as c:
        st = dict(c.execute("SELECT * FROM world_state WHERE id=1").fetchone())
        if int(st.get("sleeping") or 0):
            return {"ok": True, "skipped": "sleeping", "cloud_calls": 0}
        last = _parse(st.get("last_reflex_at") or "")
        if last and (now - last).total_seconds() < REFLEX_MIN_SEC:
            return {"ok": True, "skipped": "too_soon", "cloud_calls": 0}
        it_row = c.execute("SELECT * FROM world_intentions WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
        it = dict(it_row) if it_row else None
        count = int(st.get("reflex_count") or 0)
        mood = st.get("mood") or "content"
        if it:
            act = it.get("action") or "rest"
            activity = st.get("activity") or it.get("what") or "my task"
            if act == "rest":
                kind, thought = "rest_guard", "Still resting. No rush."
            elif count % 3 == 0:
                kind, thought = "stay_on_task", f"Stay with it: {activity}"
            elif count % 3 == 1:
                kind, thought = "stretch", "Quick shoulder stretch, then back to it."
            else:
                kind, thought = "sip", "A slow sip of water, then back to it."
        else:
            phase = world_sim._sky_phase(now)
            if count % 3 == 0:
                kind = "notice_window"
                thought = ("The window light shifted." if phase in ("dawn", "day")
                           else "The neon glow looks soft on the glass tonight.")
            elif count % 3 == 1:
                kind, thought = "stretch", "A small stretch feels good."
            else:
                kind, thought = "sip", "A sip of water, then I can choose again."
        # Keep a brand-new Loft reaction visible for a bit instead of covering it with a reflex line.
        shown_thought = thought
        try:
            rrow = c.execute(
                "SELECT done_at FROM loft_cues WHERE done_at != '' AND outcome LIKE 'said:%' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            rdt = _parse(rrow["done_at"] or "") if rrow else None
            if rdt and (now - rdt).total_seconds() < 45:
                fresh = str(st.get("thought") or "").strip()
                if fresh:
                    shown_thought = fresh
        except Exception:
            pass
        c.execute(
            "UPDATE world_state SET last_reflex_at=?, reflex_count=?, last_reflex_kind=?, thought=?, "
            "updated_at=datetime('now','localtime') WHERE id=1",
            (stamp, count + 1, kind, shown_thought),
        )
        _tl(c, "reflex", kind, shown_thought, (it or {}).get("what") or "", mood,
            int((it or {}).get("project_id") or 0), 0, at=stamp)
    return {"ok": True, "kind": kind, "thought": shown_thought, "action_kept": it["id"] if it else None, "cloud_calls": 0}


def start_body_clock(db_fn, interval_sec=1):
    """Run the zero-model body clock every second in a background daemon thread."""
    interval = max(0.5, float(interval_sec or 1))
    stop = threading.Event()

    def _loop():
        while not stop.is_set():
            try:
                body_clock_tick(db_fn)
            except Exception:
                pass
            stop.wait(interval)

    th = threading.Thread(target=_loop, name="gracie-body-clock", daemon=True)
    th.stop_event = stop
    th.start()
    return th
