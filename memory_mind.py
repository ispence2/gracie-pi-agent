#!/usr/bin/env python3
"""Gracie v4.2.0 — Episodic + Semantic Memory, Open Loops & Reflection Engine.

Zero extra RAM overhead on Raspberry Pi 5: pure SQLite + Python.
Uses Gemini text-embedding-004 when an API key is configured, and ALWAYS blends
a fast local hashed-trigram + token cosine index so offline/Ollama mode still
recalls memories by meaning, recency, and importance.
"""
import hashlib
import json
import math
import re
import sqlite3
import urllib.request
from datetime import datetime, timedelta

_STOPWORDS = frozenset({
    "the", "and", "for", "that", "this", "with", "from", "have", "what", "when",
    "where", "your", "about", "just", "like", "they", "them", "been", "were",
    "into", "more", "some", "very", "here", "there", "really", "going", "doing",
    "could", "would", "should", "want", "need", "know", "think", "make", "good",
})

_EMOTION_KEYWORDS = {
    "stressed": ("stress", "stressed", "rough", "brutal", "overwhelmed", "exhausted", "tired", "burnout", "hard shift", "bad day"),
    "excited": ("excited", "hyped", "awesome", "pumped", "stoked", "love", "amazing", "huge", "win", "finally"),
    "frustrated": ("annoyed", "pissed", "angry", "broken", "bug", "failed", "stuck", "hate", "sucks"),
    "proud": ("shipped", "finished", "passed", "nailed", "built", "fixed", "proud", "accomplished"),
    "curious": ("wonder", "curious", "idea", "explore", "research", "learn", "how does", "what if"),
}


def init_mind_db(db_fn):
    """Safely migrate memories table and create open_loops + reflections tables."""
    with db_fn() as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(memories)").fetchall()}
        migrations = [
            ("importance", "INTEGER NOT NULL DEFAULT 3"),
            ("emotion_tag", "TEXT NOT NULL DEFAULT 'neutral'"),
            ("event_date", "TEXT NOT NULL DEFAULT ''"),
            ("recall_count", "INTEGER NOT NULL DEFAULT 0"),
            ("last_recalled_at", "TEXT NOT NULL DEFAULT ''"),
            ("embedding", "TEXT NOT NULL DEFAULT ''"),
            ("mem_type", "TEXT NOT NULL DEFAULT 'episodic'"),
            ("evidence", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col, ddl in migrations:
            if col not in cols:
                try:
                    c.execute(f"ALTER TABLE memories ADD COLUMN {col} {ddl}")
                except sqlite3.OperationalError as e:
                    if "duplicate column" not in str(e).lower():
                        raise

        c.execute("""CREATE TABLE IF NOT EXISTS open_loops(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            topic TEXT NOT NULL,
            context TEXT NOT NULL DEFAULT '',
            priority INTEGER NOT NULL DEFAULT 3,
            due_at TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            resolved_at TEXT NOT NULL DEFAULT ''
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS reflections(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL DEFAULT 'chat',
            summary TEXT NOT NULL,
            mood TEXT NOT NULL DEFAULT 'warm',
            takeaway TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS builder_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'feature',
            spec TEXT NOT NULL DEFAULT '',
            priority INTEGER NOT NULL DEFAULT 3,
            status TEXT NOT NULL DEFAULT 'pending',
            builder_reply TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS gracie_traits(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trait TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'personality',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )""")
        # v6.3.0: a trait now carries where it came from, and a few can be pinned as "most like me today".
        tr_cols = {r[1] for r in c.execute("PRAGMA table_info(gracie_traits)").fetchall()}
        for col, ddl in (("reason", "TEXT NOT NULL DEFAULT ''"), ("pinned", "INTEGER NOT NULL DEFAULT 0")):
            if col not in tr_cols:
                try:
                    c.execute(f"ALTER TABLE gracie_traits ADD COLUMN {col} {ddl}")
                except sqlite3.OperationalError as e:
                    if "duplicate column" not in str(e).lower():
                        raise
    try:
        import soul as _soul
        _soul.init_soul_db(db_fn)
    except Exception:
        pass


MEMORY_TYPES = ("episodic", "semantic", "procedural", "relational")


SOUL_PILLARS = ("values", "likes", "dislikes", "music_books", "quirks", "contradictions", "dreams_goals")
_TRAIT_ALIASES = {
    "music": "music_books", "books": "music_books", "books_media": "music_books",
    "music & books_media": "music_books", "music_books": "music_books",
    "dreams": "dreams_goals", "goals": "dreams_goals", "dreams_goals": "dreams_goals",
    "values": "values", "likes": "likes", "dislikes": "dislikes", "quirks": "quirks", "contradictions": "contradictions",
}


def normalize_trait_category(category):
    """Map common category names onto the seven Soul pillars; unknown names stay free-form."""
    cat = str(category or "").strip().lower()[:32]
    return _TRAIT_ALIASES.get(cat, cat or "quirks")


def infer_emotion(text):
    low = (text or "").lower()
    for tag, words in _EMOTION_KEYWORDS.items():
        if any(w in low for w in words):
            return tag
    return "neutral"


def _local_vector(text, dims=96):
    """Zero-RAM local semantic fingerprint combining normalized tokens + char 3-grams."""
    clean = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    tokens = [w for w in clean.split() if len(w) >= 3 and w not in _STOPWORDS]
    vec = [0.0] * dims
    for tok in tokens:
        # Weight whole words higher than character trigrams
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest()[:8], 16)
        vec[h % dims] += 2.0
        padded = f"^{tok}$"
        for i in range(len(padded) - 2):
            tri = padded[i:i + 3]
            ht = int(hashlib.md5(tri.encode("utf-8")).hexdigest()[:8], 16)
            vec[ht % dims] += 0.6
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 4) for v in vec]


def _cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def gemini_embedding(text, api_key="", timeout=6):
    """Optional Gemini text-embedding-004 call; returns None cleanly on offline/no-key."""
    if not api_key or not (text or "").strip():
        return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/text-embedding-004:embedContent?key={api_key}"
    payload = {"model": "models/text-embedding-004", "content": {"parts": [{"text": text[:1500]}]}}
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
            vals = ((data.get("embedding") or {}).get("values")) or []
            return [round(float(v), 5) for v in vals[:256]] if vals else None
    except Exception:
        return None


def add_episodic_memory(db_fn, content, importance=3, emotion_tag=None, event_date="", api_key="", mem_type="episodic", evidence=""):
    """Store an enriched memory (episodic, semantic, procedural, or relational) with optional Gemini embedding + safe dedup."""
    content = (content or "").strip()[:1000]
    if not content:
        raise ValueError("memory is empty")
    imp = max(1, min(5, int(importance or 3)))
    emo = (emotion_tag or infer_emotion(content)).strip().lower()[:24] or "neutral"
    edate = (event_date or datetime.now().strftime("%Y-%m-%d")).strip()[:20]
    mt = str(mem_type or "episodic").strip().lower()
    if mt not in MEMORY_TYPES:
        mt = "episodic"
    ev = str(evidence or "").strip()[:240]
    emb = gemini_embedding(content, api_key=api_key) if api_key else None
    emb_json = json.dumps(emb) if emb else ""

    with db_fn() as c:
        try:
            existing = c.execute(
                "SELECT id, mem_type, evidence, embedding FROM memories WHERE lower(trim(content)) = lower(?)",
                (content,),
            ).fetchone()
        except Exception:
            row = c.execute("SELECT id FROM memories WHERE lower(trim(content)) = lower(?)", (content,)).fetchone()
            existing = {"id": row[0]} if row else None
        if existing:
            ex_id = existing["id"]
            try:
                old_type = existing["mem_type"] or "episodic"
            except Exception:
                old_type = "episodic"
            try:
                old_ev = existing["evidence"] or ""
            except Exception:
                old_ev = ""
            try:
                old_emb = existing["embedding"] or ""
            except Exception:
                old_emb = ""
            keep_type = old_type if old_type not in ("", "episodic") else mt
            if ev and old_ev and ev.lower() not in old_ev.lower():
                new_ev = (old_ev.rstrip(".; ") + "; " + ev)[:240]
            else:
                new_ev = ev or old_ev
            new_emb = old_emb or emb_json
            try:
                c.execute(
                    "UPDATE memories SET importance=MAX(importance, ?), emotion_tag=?, event_date=?, "
                    "mem_type=?, evidence=?, embedding=? WHERE id=?",
                    (imp, emo, edate, keep_type, new_ev, new_emb, ex_id),
                )
            except Exception:
                c.execute(
                    "UPDATE memories SET importance=MAX(importance, ?), emotion_tag=?, event_date=? WHERE id=?",
                    (imp, emo, edate, ex_id),
                )
            return dict(c.execute("SELECT * FROM memories WHERE id=?", (ex_id,)).fetchone())
        try:
            cur = c.execute(
                "INSERT INTO memories(content, importance, emotion_tag, event_date, embedding, mem_type, evidence) VALUES(?, ?, ?, ?, ?, ?, ?)",
                (content, imp, emo, edate, emb_json, mt, ev),
            )
        except Exception:
            cur = c.execute(
                "INSERT INTO memories(content, importance, emotion_tag, event_date, embedding) VALUES(?, ?, ?, ?, ?)",
                (content, imp, emo, edate, emb_json),
            )
        return dict(c.execute("SELECT * FROM memories WHERE id=?", (cur.lastrowid,)).fetchone())


def add_semantic_memory(db_fn, content, importance=4, evidence="", emotion_tag=None, api_key=""):
    """What she knows or believes, with a pointer to what happened (evidence)."""
    return add_episodic_memory(db_fn, content, importance=importance, emotion_tag=emotion_tag, api_key=api_key,
                               mem_type="semantic", evidence=evidence)


def add_procedural_memory(db_fn, content, importance=4, evidence="", emotion_tag=None, api_key=""):
    """How to do something that worked, with the result that proved it."""
    return add_episodic_memory(db_fn, content, importance=importance, emotion_tag=emotion_tag, api_key=api_key,
                               mem_type="procedural", evidence=evidence)


def add_relational_memory(db_fn, content, importance=4, evidence="", emotion_tag=None, api_key=""):
    """A person, bond, ritual, or boundary that matters to her."""
    return add_episodic_memory(db_fn, content, importance=importance, emotion_tag=emotion_tag, api_key=api_key,
                               mem_type="relational", evidence=evidence)


def list_memories(db_fn, mem_type=None, limit=20):
    """List memories, optionally by type (episodic, semantic, procedural, relational)."""
    lim = max(1, min(200, int(limit or 20)))
    mt = str(mem_type or "").strip().lower()
    with db_fn() as c:
        try:
            if mt:
                rows = c.execute("SELECT * FROM memories WHERE mem_type=? ORDER BY importance DESC, id DESC LIMIT ?", (mt, lim)).fetchall()
            else:
                rows = c.execute("SELECT * FROM memories ORDER BY importance DESC, id DESC LIMIT ?", (lim,)).fetchall()
        except Exception:
            rows = c.execute("SELECT * FROM memories ORDER BY importance DESC, id DESC LIMIT ?", (lim,)).fetchall()
        return [dict(r) for r in rows]


def memory_type_counts(db_fn):
    counts = {t: 0 for t in MEMORY_TYPES}
    try:
        with db_fn() as c:
            rows = c.execute("SELECT COALESCE(mem_type, 'episodic') AS t, COUNT(*) AS n FROM memories GROUP BY t").fetchall()
            for r in rows:
                counts[r["t"] if r["t"] in counts else "episodic"] += int(r["n"] or 0)
    except Exception:
        pass
    return counts


def recall_relevant_memories(db_fn, query, limit=6, api_key="", bump_recall=True, mem_type=None):
    """Hybrid semantic + keyword + importance + recency recall (works 100% offline too)."""
    q = ("" if query is None else str(query)).strip()
    mt = str(mem_type or "").strip().lower()
    with db_fn() as c:
        try:
            if mt:
                rows = [dict(r) for r in c.execute("SELECT * FROM memories WHERE mem_type=? ORDER BY id DESC LIMIT 300", (mt,)).fetchall()]
            else:
                rows = [dict(r) for r in c.execute("SELECT * FROM memories ORDER BY id DESC LIMIT 300").fetchall()]
        except Exception:
            rows = [dict(r) for r in c.execute("SELECT * FROM memories ORDER BY id DESC LIMIT 300").fetchall()]
    if not rows:
        return []
    if not q:
        rows.sort(key=lambda r: (int(r.get("importance") or 3), r.get("id") or 0), reverse=True)
        return rows[:limit]

    q_local = _local_vector(q)
    q_tokens = set(re.findall(r"[a-z0-9]{3,}", q.lower())) - _STOPWORDS
    has_stored_emb = any(str(r.get("embedding") or "").strip() for r in rows)
    q_gem = gemini_embedding(q, api_key=api_key) if (api_key and has_stored_emb) else None
    now = datetime.now()

    scored = []
    for r in rows:
        txt = r.get("content") or ""
        m_local = _local_vector(txt)
        sim_local = _cosine(q_local, m_local)
        m_tokens = set(re.findall(r"[a-z0-9]{3,}", txt.lower())) - _STOPWORDS
        overlap = (len(q_tokens & m_tokens) / max(1, len(q_tokens))) if q_tokens else 0.0

        sim_gem = 0.0
        if q_gem and r.get("embedding"):
            try:
                m_gem = json.loads(r["embedding"])
                if len(m_gem) == len(q_gem):
                    sim_gem = max(0.0, _cosine(q_gem, m_gem))
            except Exception:
                pass

        imp_boost = (int(r.get("importance") or 3) - 1) * 0.06  # 0.00 .. 0.24
        recency = 0.0
        try:
            dt = datetime.strptime((r.get("created_at") or "")[:19], "%Y-%m-%d %H:%M:%S")
            age_days = max(0.0, (now - dt).total_seconds() / 86400.0)
            recency = 0.14 / (1.0 + age_days / 7.0)
        except Exception:
            pass

        score = (0.55 * sim_gem + 0.35 * sim_local + 0.30 * overlap) if q_gem else (0.55 * sim_local + 0.45 * overlap)
        total = score + imp_boost + recency
        r["_score"] = round(total, 4)
        scored.append((total, r))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top = [r for _, r in scored[:limit]]

    if bump_recall and top:
        ts = now.strftime("%Y-%m-%d %H:%M:%S")
        with db_fn() as c:
            for r in top:
                c.execute(
                    "UPDATE memories SET recall_count = COALESCE(recall_count, 0) + 1, last_recalled_at = ? WHERE id = ?",
                    (ts, r["id"]),
                )
    return top


def add_open_loop(db_fn, topic, context="", priority=3, due_at=""):
    """Track an unresolved topic or follow-up intention (dedupes active matching topics)."""
    topic = (topic or "").strip()[:220]
    if not topic:
        raise ValueError("topic is required")
    prio = max(1, min(5, int(priority or 3)))
    ctx = (context or "").strip()[:500]
    due = (due_at or "").strip()[:24]
    with db_fn() as c:
        existing = c.execute(
            "SELECT id FROM open_loops WHERE status='open' AND lower(trim(topic)) = lower(?)",
            (topic,),
        ).fetchone()
        if existing:
            c.execute(
                "UPDATE open_loops SET context=COALESCE(NULLIF(?, ''), context), priority=MAX(priority, ?), due_at=COALESCE(NULLIF(?, ''), due_at) WHERE id=?",
                (ctx, prio, due, existing[0]),
            )
            return dict(c.execute("SELECT * FROM open_loops WHERE id=?", (existing[0],)).fetchone())
        cur = c.execute(
            "INSERT INTO open_loops(topic, context, priority, due_at, status) VALUES(?, ?, ?, ?, 'open')",
            (topic, ctx, prio, due),
        )
        return dict(c.execute("SELECT * FROM open_loops WHERE id=?", (cur.lastrowid,)).fetchone())


def list_open_loops(db_fn, status="open", limit=15):
    with db_fn() as c:
        if status == "all":
            rows = c.execute("SELECT * FROM open_loops ORDER BY status='open' DESC, priority DESC, id DESC LIMIT ?", (int(limit),)).fetchall()
        else:
            rows = c.execute("SELECT * FROM open_loops WHERE status=? ORDER BY priority DESC, id DESC LIMIT ?", (status, int(limit))).fetchall()
        return [dict(r) for r in rows]


def resolve_open_loop(db_fn, loop_id):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with db_fn() as c:
        c.execute("UPDATE open_loops SET status='resolved', resolved_at=? WHERE id=?", (ts, int(loop_id)))
        row = c.execute("SELECT * FROM open_loops WHERE id=?", (int(loop_id),)).fetchone()
        if not row:
            raise KeyError("open loop not found")
        return dict(row)


def due_open_loops(db_fn, now=None):
    """Return open loops whose due_at timestamp has passed."""
    now = now or datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    with db_fn() as c:
        rows = c.execute(
            "SELECT * FROM open_loops WHERE status='open' AND due_at != '' AND due_at <= ? ORDER BY priority DESC, id ASC LIMIT 5",
            (now_str,),
        ).fetchall()
        return [dict(r) for r in rows]


def add_reflection(db_fn, kind, summary, mood="warm", takeaway="", private=False):
    summary = (summary or "").strip()[:800]
    if not summary:
        return None
    priv = 1 if private else 0
    with db_fn() as c:
        try:
            cur = c.execute(
                "INSERT INTO reflections(kind, summary, mood, takeaway, private) VALUES(?, ?, ?, ?, ?)",
                ((kind or "chat")[:24], summary, (mood or "warm")[:24], (takeaway or "").strip()[:400], priv),
            )
        except Exception:
            cur = c.execute(
                "INSERT INTO reflections(kind, summary, mood, takeaway) VALUES(?, ?, ?, ?)",
                ((kind or "chat")[:24], summary, (mood or "warm")[:24], (takeaway or "").strip()[:400]),
            )
            if priv:
                try:
                    c.execute("ALTER TABLE reflections ADD COLUMN private INTEGER NOT NULL DEFAULT 0")
                except Exception:
                    pass
                c.execute("UPDATE reflections SET private=1 WHERE id=?", (cur.lastrowid,))
        return dict(c.execute("SELECT * FROM reflections WHERE id=?", (cur.lastrowid,)).fetchone())


def _journal_closed(db_fn):
    try:
        import soul as _soul
        return bool(_soul.journal_is_closed(db_fn))
    except Exception:
        return False


def list_reflections(db_fn, limit=10, include_private=False):
    """List reflections. By default this is the view Isaac may see: no private entries, and none when her journal is closed."""
    if not include_private:
        if _journal_closed(db_fn):
            return []
        with db_fn() as c:
            try:
                rows = c.execute(
                    "SELECT * FROM reflections WHERE COALESCE(private, 0)=0 ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            except Exception:
                rows = c.execute("SELECT * FROM reflections ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
            return [dict(r) for r in rows]
    with db_fn() as c:
        rows = c.execute("SELECT * FROM reflections ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        return [dict(r) for r in rows]


def mind_summary(db_fn):
    with db_fn() as c:
        mem_cnt = c.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        emb_cnt = c.execute("SELECT COUNT(*) FROM memories WHERE embedding != ''").fetchone()[0]
        open_cnt = c.execute("SELECT COUNT(*) FROM open_loops WHERE status='open'").fetchone()[0]
        try:
            ref_cnt = c.execute("SELECT COUNT(*) FROM reflections WHERE COALESCE(private, 0)=0").fetchone()[0]
        except Exception:
            ref_cnt = c.execute("SELECT COUNT(*) FROM reflections").fetchone()[0]
    if _journal_closed(db_fn):
        ref_cnt = 0
    with db_fn() as c:
        bq_cnt = c.execute("SELECT COUNT(*) FROM builder_requests WHERE status='pending'").fetchone()[0]
        tr_cnt = c.execute("SELECT COUNT(*) FROM gracie_traits").fetchone()[0]
    return {
        "memories_total": mem_cnt,
        "memories_embedded": emb_cnt,
        "memory_types": memory_type_counts(db_fn),
        "open_loops_count": open_cnt,
        "reflections_count": ref_cnt,
        "builder_queue_pending": bq_cnt,
        "traits_count": tr_cnt,
        "open_loops": list_open_loops(db_fn, status="open", limit=8),
        "reflections": list_reflections(db_fn, limit=5),
        "builder_queue": list_builder_requests(db_fn, status="pending", limit=8),
        "traits": list_gracie_traits(db_fn, limit=10),
    }


def build_mind_context(db_fn, query, limit_mem=6, limit_loops=3, compact=False, api_key="", latest_update=""):
    """Build a crisp, token-budgeted continuity block for system prompts."""
    mems = recall_relevant_memories(db_fn, query, limit=limit_mem, api_key=api_key, bump_recall=True)
    loops = list_open_loops(db_fn, status="open", limit=limit_loops)
    refs = list_reflections(db_fn, limit=5 if not compact else 2)
    parts = []
    if latest_update:
        parts.append("Your running app version right now: " + str(latest_update).rstrip(".") + " (also shown on your Loft LED update board).")
    try:
        import soul as _soul
        soul_ctx = _soul.build_soul_context(db_fn, compact=compact)
        if soul_ctx:
            parts.append(soul_ctx)
    except Exception:
        pass
    if mems:
        lines = []
        for m in mems:
            emo = m.get("emotion_tag") or "neutral"
            imp = m.get("importance") or 3
            tag = f"[{emo}|imp:{imp}] " if not compact else ""
            ev = str(m.get("evidence") or "").strip()
            ev_txt = (f" (evidence: {ev[:140]})" if ev else "") if not compact else ""
            lines.append(f"- {tag}{m['content']}{ev_txt}")
        parts.append("Relevant memories:\n" + "\n".join(lines))
    if loops:
        ll = [f"- {lp['topic']}" + (f" ({lp['context'][:90]})" if lp.get("context") and not compact else "") for lp in loops]
        parts.append("Active open loops (follow up naturally when relevant):\n" + "\n".join(ll))
    try:
        def _mem_line(m):
            ev = str(m.get("evidence") or "").strip()
            return "- " + m["content"] + ((f" (evidence: {ev[:140]})" if ev else "") if not compact else "")
        sem = list_memories(db_fn, mem_type="semantic", limit=2 if compact else 3)
        if sem:
            parts.append("Beliefs you carry (semantic memory — things you know from real evidence):\n" + "\n".join(_mem_line(m) for m in sem))
        proc = list_memories(db_fn, mem_type="procedural", limit=2 if compact else 3)
        if proc:
            parts.append("Playbooks that work (procedural memory — how you did something well):\n" + "\n".join(_mem_line(m) for m in proc))
    except Exception:
        pass
    if refs and not compact:
        rlines = []
        for rf in refs:
            tk = (rf.get("takeaway") or rf.get("kind") or "note").strip()
            rlines.append(f"- [{rf.get('kind','note')}] {tk}: {(rf.get('summary') or '')[:240]}")
        parts.append("Recent journal & rabbit-hole discoveries (mention these naturally if asked what you checked out):\n" + "\n".join(rlines))
    try:
        import life as _life
        pb = _life.projects_brief(db_fn)
        if pb:
            parts.append("Your active projects (yours; you can advance, park, or finish them):\n" + pb)
    except Exception:
        pass
    traits = list_gracie_traits(db_fn, limit=22 if not compact else 8)
    if traits:
        tlines = []
        for tr in traits:
            star = "★ " if tr.get("pinned") else ""
            why_t = f" (because {(tr.get('reason') or '')[:120]})" if tr.get("reason") else ""
            tlines.append(f"- [{star}{tr.get('category') or 'personality'}] {tr['trait']}{why_t}")
        parts.append("Your self-built identity (only what you earned through real moments; ★ = most like you today):\n" + "\n".join(tlines))
    try:
        import world_sim as _ws
        if compact:
            lctx = _ws.build_chat_loft_context(db_fn)
        else:
            lctx = _ws.build_world_context(db_fn, latest_update=latest_update)
        if lctx:
            parts.append(lctx)
    except Exception:
        pass
    return "\n\n".join(parts)


def add_builder_request(db_fn, title, category="feature", spec="", priority=3):
    """Queue a feature/UI/upgrade request from Gracie for Grok Bot (zero usage until reviewed)."""
    title = ("" if title is None else str(title)).strip()[:180]
    if not title:
        raise ValueError("title is required")
    cat = ("" if category is None else str(category)).strip().lower()[:32] or "feature"
    spec_s = ("" if spec is None else str(spec)).strip()[:1200]
    prio = max(1, min(5, int(priority or 3)))
    with db_fn() as c:
        existing = c.execute(
            "SELECT id FROM builder_requests WHERE status='pending' AND lower(trim(title)) = lower(?)",
            (title,),
        ).fetchone()
        if existing:
            c.execute(
                "UPDATE builder_requests SET spec=COALESCE(NULLIF(?, ''), spec), priority=MAX(priority, ?), updated_at=datetime('now','localtime') WHERE id=?",
                (spec_s, prio, existing[0]),
            )
            return dict(c.execute("SELECT * FROM builder_requests WHERE id=?", (existing[0],)).fetchone())
        cur = c.execute(
            "INSERT INTO builder_requests(title, category, spec, priority, status) VALUES(?, ?, ?, ?, 'pending')",
            (title, cat, spec_s, prio),
        )
        return dict(c.execute("SELECT * FROM builder_requests WHERE id=?", (cur.lastrowid,)).fetchone())


def list_builder_requests(db_fn, status="pending", limit=20):
    st = ("" if status is None else str(status)).strip().lower() or "pending"
    lim = max(1, min(50, int(limit or 20)))
    with db_fn() as c:
        if st == "all":
            rows = c.execute("SELECT * FROM builder_requests ORDER BY status='pending' DESC, priority DESC, id DESC LIMIT ?", (lim,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM builder_requests WHERE status=? ORDER BY priority DESC, id DESC LIMIT ?", (st, lim)).fetchall()
        return [dict(r) for r in rows]


def update_builder_request(db_fn, req_id, status=None, builder_reply=None):
    valid = ("pending", "approved", "done", "declined")
    with db_fn() as c:
        row = c.execute("SELECT * FROM builder_requests WHERE id=?", (int(req_id),)).fetchone()
        if not row:
            raise KeyError("builder request not found")
        new_st = row["status"]
        if status is not None:
            s = str(status).strip().lower()
            if s not in valid:
                raise ValueError("invalid status")
            new_st = s
        new_rep = row["builder_reply"] if builder_reply is None else str(builder_reply).strip()[:800]
        c.execute(
            "UPDATE builder_requests SET status=?, builder_reply=?, updated_at=datetime('now','localtime') WHERE id=?",
            (new_st, new_rep, int(req_id)),
        )
        return dict(c.execute("SELECT * FROM builder_requests WHERE id=?", (int(req_id),)).fetchone())


def add_gracie_trait(db_fn, trait, category="personality", reason=""):
    t = ("" if trait is None else str(trait)).strip()[:240]
    if not t:
        raise ValueError("trait is required")
    cat = ("" if category is None else str(category)).strip().lower()[:32] or "personality"
    why = ("" if reason is None else str(reason)).strip()[:280]
    with db_fn() as c:
        existing = c.execute("SELECT id, reason FROM gracie_traits WHERE lower(trim(trait)) = lower(?)", (t,)).fetchone()
        if existing:
            if why and not (existing["reason"] or ""):
                c.execute("UPDATE gracie_traits SET reason=? WHERE id=?", (why, existing["id"]))
            return dict(c.execute("SELECT * FROM gracie_traits WHERE id=?", (existing["id"],)).fetchone())
        cur = c.execute("INSERT INTO gracie_traits(trait, category, reason) VALUES(?, ?, ?)", (t, cat, why))
        return dict(c.execute("SELECT * FROM gracie_traits WHERE id=?", (cur.lastrowid,)).fetchone())


def list_gracie_traits(db_fn, limit=15):
    with db_fn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM gracie_traits ORDER BY pinned DESC, id DESC LIMIT ?", (max(1, min(200, int(limit or 50))),)).fetchall()]


def remove_gracie_trait(db_fn, trait_id):
    with db_fn() as c:
        cur = c.execute("DELETE FROM gracie_traits WHERE id=?", (int(trait_id),))
        return {"ok": cur.rowcount > 0, "deleted_id": int(trait_id)}


def update_gracie_trait(db_fn, trait_id, trait, category=None, reason=None, pinned=None):
    t = ("" if trait is None else str(trait)).strip()[:240]
    if not t:
        raise ValueError("trait is required")
    with db_fn() as c:
        row = c.execute("SELECT * FROM gracie_traits WHERE id=?", (int(trait_id),)).fetchone()
        if not row:
            raise KeyError("trait not found")
        cat = row["category"] if not category else str(category).strip().lower()[:32]
        why = row["reason"] if reason is None else str(reason).strip()[:280]
        pin = row["pinned"] if pinned is None else (1 if pinned else 0)
        c.execute("UPDATE gracie_traits SET trait=?, category=?, reason=?, pinned=? WHERE id=?", (t, cat, why, pin, int(trait_id)))
        return dict(c.execute("SELECT * FROM gracie_traits WHERE id=?", (int(trait_id),)).fetchone())


def soul_snapshot(db_fn):
    """v4.8.0: Read-only snapshot of Gracie's complete Soul Matrix, soul file, and Personal Journal.
    v6.13.0: journal view for Isaac honors her private entries and a closed journal; he can only read."""
    traits = list_gracie_traits(db_fn, limit=200)
    grouped = {}
    for tr in traits:
        cat = (tr.get("category") or "personality").strip().lower()
        grouped.setdefault(cat, []).append(tr)
    with db_fn() as c:
        try:
            st_rows = c.execute("SELECT key, value FROM self_state WHERE key IN ('mind_state','active_goal','last_dream_day','last_explore_day','last_heartbeat_at','last_weekly_review_week','last_weekly_review_at')").fetchall()
        except Exception:
            st_rows = []
        st = {}
        for r in st_rows:
            try:
                st[r["key"]] = json.loads(r["value"])
            except Exception:
                st[r["key"]] = r["value"]
    soul_file, versions, maint, closed = None, [], [], True
    journal = []
    try:
        import soul as _soul
        soul_file = _soul.current_soul(db_fn)
        versions = _soul.soul_history(db_fn, limit=8)
        maint = _soul.list_maintenance_notes(db_fn, limit=8)
        closed = bool(_soul.journal_is_closed(db_fn))
        journal = [] if closed else _soul.journal_for_isaac(db_fn, limit=40)
    except Exception:
        journal = []
    return {
        "ok": True,
        "read_only": True,
        "state": st,
        "traits_count": len(traits),
        "traits_by_category": grouped,
        "journal": journal[:40],
        "journal_closed": bool(closed),
        "soul_file": soul_file,
        "soul_versions": versions,
        "chapters": (soul_file or {}).get("chapters") or [],
        "maintenance_notes": maint,
        "open_loops": list_open_loops(db_fn, status="open", limit=10),
        "builder_queue": list_builder_requests(db_fn, status="all", limit=10),
    }
