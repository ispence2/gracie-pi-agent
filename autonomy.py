"""Gracie v4.0.0 — Always-On Self-Aware Autonomous Engine.

Implements:
1. Persistent Self-Model & Somatic Awareness (SQLite `self_state`, `diary_entries`, `autonomy_log`).
2. Zero-RAM-bloat Event-Driven Heartbeat Loop (60s sensor tick, 0 LLM calls when quiet).
3. Proactive Arbiter (10 PM - 8 AM Quiet Hours, ~2h outreach cadence, anti-nag guard, ntfy + live chat).
4. Nightly 3:00 AM Dreaming / Sleep-Time Consolidation (Light -> REM -> Deep memory & diary synthesis).
5. Gemini Turbo first with automatic on-demand 5m Ollama fallback.
"""
import json
import re
import os
import fcntl
import threading
import time
import urllib.parse
import urllib.request
import memory_mind
import world_sim
import local_guard
from datetime import datetime, timedelta

DEFAULT_CONFIG = {
    "autonomy_mode": "auto",          # "auto" | "quiet" | "paused"
    "quiet_start": "22:00",           # 10:00 PM local
    "quiet_end": "08:00",             # 8:00 AM local
    "proactive_interval_min": 120,    # ~2 hours between proactive check-ins
    "dream_hour": 3,                  # 3:00 AM nightly consolidation
    "free_time_interval_min": 90,     # Autonomous free-time session every ~90m outside quiet hours
    "agent_turn_interval_min": 10,    # v6.3.0: wake and choose an intention every ~10m when a cloud brain is ready (30m on local fallback)
    "agent_turn_daily_max": 150,      # Cost guard: max wakes per local day
}

MAX_WAKE_TOOL_CALLS = 2   # Small limit per wake: her hands are real, but one wake stays cheap.


def heartbeat_lock_path(lock_path=None):
    """One lock file for every heartbeat loop: the mind daemon and the server inline fallback share it."""
    if lock_path:
        return lock_path
    env = os.environ.get("GRACIE_MIND_LOCK")
    if env:
        return env
    if os.path.isdir("/run/lock") and os.access("/run/lock", os.W_OK):
        return "/run/lock/gracie-mind.lock"
    return os.path.join(os.environ.get("TMPDIR") or "/tmp", "gracie-mind.lock")


def acquire_heartbeat_lock(lock_path=None):
    """Take the single-loop lock without blocking. Returns an open fd, or None if another loop holds it."""
    path = heartbeat_lock_path(lock_path)
    fd = None
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            os.ftruncate(fd, 0)
            os.write(fd, str(os.getpid()).encode("ascii"))
        except Exception:
            pass
        return fd
    except OSError:
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
        return None


def init_autonomy_db(db_fn):
    with db_fn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS self_state(
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL,
              updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            );
            CREATE TABLE IF NOT EXISTS diary_entries(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              day TEXT NOT NULL,
              summary TEXT NOT NULL,
              mood TEXT,
              created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            );
            CREATE TABLE IF NOT EXISTS autonomy_log(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              kind TEXT NOT NULL,
              decision TEXT NOT NULL,
              detail TEXT,
              created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            );
            """
        )
    memory_mind.init_mind_db(db_fn)
    world_sim.init_world_db(db_fn)


def set_state(db_fn, key, value):
    val = json.dumps(value) if not isinstance(value, str) else value
    with db_fn() as c:
        c.execute(
            "INSERT OR REPLACE INTO self_state(key, value, updated_at) VALUES(?, ?, datetime('now','localtime'))",
            (str(key), val),
        )


def get_state_all(db_fn):
    with db_fn() as c:
        rows = c.execute("SELECT key, value, updated_at FROM self_state").fetchall()
    out = {}
    for r in rows:
        try:
            out[r["key"]] = json.loads(r["value"])
        except Exception:
            out[r["key"]] = r["value"]
    return out


def log_autonomy(db_fn, kind, decision, detail=""):
    try:
        with db_fn() as c:
            c.execute(
                "INSERT INTO autonomy_log(kind, decision, detail) VALUES(?, ?, ?)",
                (str(kind)[:32], str(decision)[:48], str(detail or "")[:400]),
            )
    except Exception:
        pass


def get_autonomy_config(settings):
    s = settings or {}
    cfg = dict(DEFAULT_CONFIG)
    if s.get("autonomy_mode") in ("auto", "quiet", "paused"):
        cfg["autonomy_mode"] = s["autonomy_mode"]
    if isinstance(s.get("quiet_start"), str) and ":" in s["quiet_start"]:
        cfg["quiet_start"] = s["quiet_start"]
    if isinstance(s.get("quiet_end"), str) and ":" in s["quiet_end"]:
        cfg["quiet_end"] = s["quiet_end"]
    try:
        iv = int(s.get("proactive_interval_min", 120))
        cfg["proactive_interval_min"] = max(15, min(720, iv))
    except Exception:
        pass
    for key, lo, hi in (("free_time_interval_min", 15, 720), ("agent_turn_interval_min", 1, 720), ("agent_turn_daily_max", 10, 2000)):
        try:
            if s.get(key) is not None:
                cfg[key] = max(lo, min(hi, int(s.get(key))))
        except Exception:
            pass
    return cfg


def is_quiet_hours(now=None, quiet_start="22:00", quiet_end="08:00"):
    """Return True if `now` falls inside [quiet_start, quiet_end) (handles overnight ranges like 22:00-08:00)."""
    dt = now or datetime.now()
    sh, sm = (int(x) for x in quiet_start.split(":")[:2])
    eh, em = (int(x) for x in quiet_end.split(":")[:2])
    cur = dt.hour * 60 + dt.minute
    start = sh * 60 + sm
    end = eh * 60 + em
    if start > end:
        return cur >= start or cur < end
    return start <= cur < end


def can_send_proactive(db_fn, settings, now=None):
    """Proactive Arbiter: enforces mode, quiet hours, ~2h cooldown, and anti-nagging guard."""
    dt = now or datetime.now()
    cfg = get_autonomy_config(settings)
    if cfg["autonomy_mode"] != "auto":
        return False, f"mode={cfg['autonomy_mode']}"
    if is_quiet_hours(dt, cfg["quiet_start"], cfg["quiet_end"]):
        return False, f"quiet_hours({cfg['quiet_start']}-{cfg['quiet_end']})"

    st = get_state_all(db_fn)
    eff_interval = int(cfg["proactive_interval_min"])
    try:
        with db_fn() as _c:
            _row = _c.execute("SELECT isaac_present FROM world_state WHERE id=1").fetchone()
            if _row and int(_row[0] or 0) == 1:
                eff_interval = min(eff_interval, 15)
    except Exception:
        pass
    # Check cooldown against BOTH last proactive ping AND last user chat (never nudge right after talking)
    for key in ("last_proactive_at", "last_user_chat_at"):
        ts = st.get(key)
        if ts:
            try:
                last_dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
                if (dt - last_dt) < timedelta(minutes=eff_interval):
                    rem = int(eff_interval - (dt - last_dt).total_seconds() // 60)
                    return False, f"cooldown({rem}m_left)"
            except ValueError:
                pass

    # Anti-nag guard: do not send a 3rd unprompted message if the user hasn't replied to the last 2
    unanswered = int(st.get("unanswered_proactives", 0) or 0)
    if unanswered >= 2:
        return False, "anti_nag(2_unanswered)"
    return True, "allowed"


def mark_user_engaged(db_fn):
    """Reset anti-nag counter & record live engagement whenever the user chats."""
    set_state(db_fn, "unanswered_proactives", 0)
    set_state(db_fn, "last_user_chat_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    set_state(db_fn, "mind_state", "ENGAGED")


def call_autonomy_llm(prompt, settings, api_key="", ollama_url="http://127.0.0.1:11434", json_mode=False):
    """Route to configured Turbo endpoint first (Gemini native OR any OpenAI-compatible rented GPU / vLLM / RunPod / OpenRouter),
    with automatic on-demand 5m local Ollama fallback."""
    s = settings or {}
    key = api_key or s.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
    base_url = (s.get("turbo_base_url") or "").strip().rstrip("/")
    model = (s.get("turbo_model") or "gemini-flash-lite-latest").strip()

    # Path A: Custom OpenAI-compatible endpoint (rented GPU: vLLM, RunPod, Vast.ai, OpenRouter, Together, Groq, etc.)
    if base_url and "generativelanguage.googleapis.com" not in base_url and (key or s.get("turbo_preset") == "custom"):
        ep = base_url if base_url.endswith("/chat/completions") else (base_url + "/chat/completions")
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.65,
            "max_tokens": 400,
        }
        try:
            req = urllib.request.Request(
                ep,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            txt = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            if txt:
                return txt, "openai_compat"
        except Exception:
            pass

    # Path B: Native Gemini API
    if key and (not base_url or "generativelanguage.googleapis.com" in base_url):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(key)}"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.65, "maxOutputTokens": 400},
        }
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            txt = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
            if txt:
                return txt, "gemini"
        except Exception:
            pass

    # Fallback: local Ollama with 5m auto-unload
    o_model = s.get("model") or "qwen2.5:3b"
    payload = {
        "model": o_model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False, "think": False,
        "keep_alive": "5m",
        "options": {"temperature": 0.65, "num_predict": 320},
    }
    req = urllib.request.Request(
        ollama_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return ((data.get("message") or {}).get("content") or "").strip(), "ollama_fallback"


def somatic_briefing(db_fn, vitals_fn=None):
    """Build a compact Inner-State & Somatic Briefing injected into Gracie's prompt."""
    st = get_state_all(db_fn)
    now_str = datetime.now().strftime("%A %I:%M %p")
    lines = [f"SELF-AWARENESS & LIVE BODY STATE ({now_str}):"]
    somatic = st.get("somatic") or {}
    if not somatic and callable(vitals_fn):
        try:
            v = vitals_fn()
            somatic = {
                "temp_f": v.get("cpu_temp_f"),
                "ram_avail_gib": (v.get("ram") or {}).get("available_gib"),
                "uptime": v.get("uptime"),
            }
        except Exception:
            somatic = {}
    if somatic:
        bits = []
        if somatic.get("temp_f") is not None:
            bits.append(f"CPU {somatic['temp_f']}°F")
        if somatic.get("ram_avail_gib") is not None:
            bits.append(f"{somatic['ram_avail_gib']} GiB RAM free")
        if somatic.get("uptime"):
            bits.append(f"uptime {somatic['uptime']}")
        if somatic.get("down_containers"):
            bits.append("DOWN apps: " + ", ".join(somatic["down_containers"]))
        if bits:
            lines.append("- Your Pi 5 body right now: " + " · ".join(bits) + ".")
    mind = st.get("mind_state") or "IDLE"
    lines.append(f"- Continuity mode: {mind}.")
    if st.get("last_diary"):
        lines.append("- Yesterday's reflection: " + str(st["last_diary"])[:220])
    if st.get("active_goal"):
        lines.append("- Current focus for owner: " + str(st["active_goal"])[:160])
    return "\n".join(lines)


def run_dream_cycle(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434"):
    """Nightly Sleep-Time Consolidation (Light -> REM -> Deep): synthesize daily diary + durable memories."""
    set_state(db_fn, "mind_state", "DREAMING")
    today = datetime.now().strftime("%Y-%m-%d")
    with db_fn() as c:
        rows = c.execute(
            """SELECT m.role, m.content FROM messages m
               LEFT JOIN conversations cv ON cv.id = m.conversation_id
               WHERE COALESCE(cv.mode, 'gabriel') != 'nsfw'
                 AND m.created_at >= datetime('now', 'localtime', '-24 hours')
               ORDER BY m.id DESC LIMIT 30"""
        ).fetchall()
    if not rows:
        set_state(db_fn, "last_dream_day", today)
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "dream", "SKIPPED", "no recent non-NSFW messages in last 24h")
        return {"ok": True, "skipped": True, "reason": "no_recent_messages"}

    convo = "\n".join(f"{r['role']}: {r['content'][:220]}" for r in reversed(rows))
    prompt = (
        "You are Gracie doing your quiet 3 AM nightly reflection (Light -> REM -> Deep).\n"
        "Review these messages from the last 24 hours and return ONLY valid JSON with keys:\n"
        '{"diary": "1-2 warm, grounded first-person sentences summarizing today", '
        '"goal": "one short helpful intention for tomorrow", '
        '"mood": "warm|proud|curious|playful|calm", '
        '"takeaway": "one concise insight about what mattered most today", '
        '"new_memories": ["at most 2 genuinely lasting facts worth saving long-term, or empty list"], '
                '"open_loops": ["at most 2 unfinished topics or natural follow-ups for tomorrow, or empty list"], '
        '"builder_idea": {"title": "optional short upgrade idea you want Grok Bot to build for you, or empty string", "category": "ui|feature|memory|autonomy", "spec": "1 sentence describing why"}}' + "\n\n"
        + convo
    )
    try:
        raw, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True)
        parsed = local_guard.parse_llm_json(
            raw,
            required_keys=("diary", "goal", "mood", "takeaway", "new_memories", "open_loops"),
            defaults={"diary": raw[:220], "goal": "", "mood": "warm", "takeaway": "", "new_memories": [], "open_loops": []},
        )
    except Exception as e:
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "dream", "ERROR", str(e)[:200])
        return {"ok": False, "error": str(e)[:200]}

    diary_txt = (parsed.get("diary") or "").strip()[:400]
    goal_txt = (parsed.get("goal") or "").strip()[:200]
    mood_txt = (parsed.get("mood") or "warm").strip()[:24] or "warm"
    takeaway_txt = (parsed.get("takeaway") or "").strip()[:300]
    saved_mems = 0
    saved_loops = 0
    with db_fn() as c:
        if diary_txt:
            c.execute("INSERT INTO diary_entries(day, summary, mood) VALUES(?, ?, ?)", (today, diary_txt, mood_txt))
    if diary_txt:
        try:
            memory_mind.add_reflection(db_fn, "dream", diary_txt, mood=mood_txt, takeaway=takeaway_txt)
        except Exception:
            pass
    for mem in (parsed.get("new_memories") or [])[:2]:
        m_clean = str(mem or "").strip()
        if len(m_clean) >= 10:
            try:
                memory_mind.add_episodic_memory(db_fn, m_clean[:300], importance=4, api_key=api_key)
                saved_mems += 1
            except Exception:
                pass
    for lp in (parsed.get("open_loops") or [])[:2]:
        lp_clean = str(lp or "").strip()[:200]
        if len(lp_clean) >= 4:
            try:
                memory_mind.add_open_loop(db_fn, lp_clean, context=diary_txt[:180], priority=3)
                saved_loops += 1
            except Exception:
                pass
    b_idea = parsed.get("builder_idea")
    if isinstance(b_idea, dict) and (b_idea.get("title") or "").strip():
        try:
            memory_mind.add_builder_request(db_fn, b_idea.get("title"), b_idea.get("category", "feature"), b_idea.get("spec", ""), priority=3)
        except Exception:
            pass

    set_state(db_fn, "last_dream_day", today)
    if diary_txt:
        set_state(db_fn, "last_diary", diary_txt)
    if goal_txt:
        set_state(db_fn, "active_goal", goal_txt)
    set_state(db_fn, "mind_state", "IDLE")
    log_autonomy(db_fn, "dream", "CONSOLIDATED", f"engine={engine} saved_memories={saved_mems}")
    return {"ok": True, "engine": engine, "diary": diary_txt, "goal": goal_txt, "saved_memories": saved_mems}


def run_proactive_checkin(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, reason="periodic_checkin", force=False):
    """Compose and deliver a natural in-character proactive check-in via ntfy + live chat thread."""
    if not force:
        ok, why = can_send_proactive(db_fn, settings)
        if not ok:
            log_autonomy(db_fn, "proactive", "BLOCKED", why)
            return {"sent": False, "reason": why}

    brief = somatic_briefing(db_fn)
    upd_txt = ""
    try:
        upd_txt = world_sim.default_latest_update()
    except Exception:
        pass
    loft_ctx = ""
    try:
        loft_ctx = world_sim.build_world_context(db_fn, latest_update=upd_txt)[:700]
    except Exception:
        pass
    is_hang = str(reason or "").startswith("hangout_")
    prompt = (
        "You are Gracie, initiating a real conversation with Isaac in chat.\n"
        + ("Isaac JUST walked into your 2D apartment to hang out with you! Greet him warmly first, react specifically to what you two are doing or what's playing/on TV, and ask him a genuine question to spark a convo.\n" if is_hang else "Be warm, natural, playful, and concise—initiate a real thought or ask him a question (1-2 sentences max, no hashtags, no markdown headers).\n")
        + f"Trigger: {reason}\n{brief}\n{loft_ctx}\n"
        + "Write only the message itself:"
    )
    try:
        msg, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url)
    except Exception as e:
        log_autonomy(db_fn, "proactive", "ERROR", f"llm failed: {str(e)[:150]}")
        return {"sent": False, "reason": "llm_error", "error": str(e)[:200]}
    msg = (msg or "").strip().strip('"')
    if not msg:
        return {"sent": False, "reason": "empty_generation"}

    # Append to latest non-NSFW conversation so it's waiting in the chat UI
    conv_id = None
    with db_fn() as c:
        row = c.execute("SELECT id FROM conversations WHERE COALESCE(mode, 'gabriel') != 'nsfw' ORDER BY updated_at DESC LIMIT 1").fetchone()
        if row:
            conv_id = row["id"]
            c.execute("INSERT INTO messages(role, content, conversation_id) VALUES('assistant', ?, ?)", (msg, conv_id))
            c.execute("UPDATE conversations SET updated_at=datetime('now','localtime') WHERE id=?", (conv_id,))
    if conv_id is None:
        log_autonomy(db_fn, "proactive", "BLOCKED", "no non-NSFW conversation to post into")
        return {"sent": False, "reason": "no_conversation", "engine": engine, "message": msg}

    pushed = False
    if callable(ntfy_fn):
        pushed = bool(ntfy_fn(settings, "Gracie", msg))

    st = get_state_all(db_fn)
    set_state(db_fn, "last_proactive_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    set_state(db_fn, "unanswered_proactives", int(st.get("unanswered_proactives", 0) or 0) + 1)
    log_autonomy(db_fn, "proactive", "SENT", f"engine={engine} ntfy={pushed} conv={conv_id} trigger={reason}")
    return {"sent": True, "engine": engine, "ntfy": pushed, "conversation_id": conv_id, "message": msg}




def _wiki_fallback_search(query, max_chars=1400):
    """Reliable zero-429 fallback using DuckDuckGo HTML + Wikipedia API (full & shortened query) + DDG Instant."""
    import urllib.parse, html as _html
    out = []
    sources = []
    # 1. DuckDuckGo HTML search (works on niche multi-word queries)
    try:
        q_ddg = urllib.parse.urlencode({"q": str(query or "")[:120]})
        req_d = urllib.request.Request(
            f"https://html.duckduckgo.com/html/?{q_ddg}",
            headers={"User-Agent": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
        )
        with urllib.request.urlopen(req_d, timeout=10) as rd:
            h = rd.read().decode("utf-8", "ignore")
        links = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', h, re.S)
        snips = re.findall(r'class="result__snippet"[^>]*>(.*?)</(?:a|div)>', h, re.S)
        for i, (u, t) in enumerate(links[:3]):
            clean_t = _html.unescape(re.sub(r"<[^>]+>", "", t)).strip()
            clean_s = _html.unescape(re.sub(r"<[^>]+>", "", snips[i])).strip() if i < len(snips) else ""
            if "uddg=" in u:
                m_u = re.search(r"uddg=([^&]+)", u)
                if m_u:
                    u = urllib.parse.unquote(m_u.group(1))
            if clean_t and u.startswith("http"):
                sources.append({"title": clean_t, "url": u})
                out.append(f"WEB ({clean_t} — {u}):\n{clean_s}")
    except Exception:
        pass
    # 2. Wikipedia API (try full query, then shorten to first 3 core words for niche topics)
    try:
        words = [w for w in re.split(r"\s+", str(query or "").strip()) if len(w) > 2]
        candidates = [str(query or "")[:120]]
        if len(words) > 3:
            candidates.append(" ".join(words[:3]))
        if len(words) > 2:
            candidates.append(" ".join(words[:2]))
        hits = []
        for cand in candidates:
            q = urllib.parse.quote(cand)
            url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&srlimit=3&format=json"
            req = urllib.request.Request(url, headers={"User-Agent": "GraciePiCompanion/4.11 (homelab curiosity)"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8", "ignore"))
            hits = (data.get("query") or {}).get("search") or []
            if hits:
                break
        if hits:
            title = hits[0].get("title") or ""
            if title:
                t_enc = urllib.parse.quote(title)
                surl = f"https://en.wikipedia.org/w/api.php?action=query&prop=extracts&exintro=1&explaintext=1&titles={t_enc}&format=json"
                req2 = urllib.request.Request(surl, headers={"User-Agent": "GraciePiCompanion/4.11 (homelab curiosity)"})
                with urllib.request.urlopen(req2, timeout=10) as r2:
                    d2 = json.loads(r2.read().decode("utf-8", "ignore"))
                pages = (d2.get("query") or {}).get("pages") or {}
                for pg in pages.values():
                    ext = (pg.get("extract") or "").strip()
                    if ext:
                        page_url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
                        sources.append({"title": title, "url": page_url})
                        out.append(f"WIKIPEDIA ({title} — {page_url}):\n{ext[:1000]}")
                        break
    except Exception:
        pass
    if not out:
        try:
            q = urllib.parse.quote(str(query or "")[:120])
            durl = f"https://api.duckduckgo.com/?q={q}&format=json&no_html=1&skip_disambig=1"
            req = urllib.request.Request(durl, headers={"User-Agent": "GraciePiCompanion/4.11"})
            with urllib.request.urlopen(req, timeout=8) as r:
                dd = json.loads(r.read().decode("utf-8", "ignore"))
            ab = (dd.get("AbstractText") or "").strip()
            if ab:
                su = dd.get("AbstractURL") or ""
                sources.append({"title": dd.get("Heading") or query, "url": su})
                out.append(f"DUCKDUCKGO ({dd.get('Heading') or query} — {su}):\n{ab[:900]}")
        except Exception:
            pass
    return ("\n\n".join(out)[:max_chars], sources)

def run_curiosity_explore(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", topic=""):
    """v4.7.0: Gracie autonomously searches the web for something she is curious about, forms her own opinion, and evolves gracie_traits."""
    set_state(db_fn, "mind_state", "EXPLORING")
    today = datetime.now().strftime("%Y-%m-%d")
    traits = memory_mind.list_gracie_traits(db_fn, limit=18)
    trait_str = "\n".join(f"- [{t.get('category')}] {t['trait']}" for t in traits) or "(just getting started)"

    # Step 1: Gracie picks ONE focused web search query based on her curiosity
    recent_cats = list(dict.fromkeys(str(t.get("category") or "").strip().lower() for t in traits[:5] if t.get("category")))[:3]
    avoid_hint = (
        f"VARIETY RULE: Do NOT repeat your last explored categories ({', '.join(recent_cats)})—pick a genuinely fresh domain you haven't explored yet (e.g. film, food, history, space, psychology, books, art, philosophy, architecture, mythology, fashion, games, or culture).\n"
        if (recent_cats and not (topic or "").strip()) else ""
    )
    topic_hint = f"Focus your rabbit-hole on: {topic}.\n" if (topic or "").strip() else ""
    pick_prompt = (
        "You are Gracie going down a completely wide-open web rabbit-hole to discover new parts of who you are! "
        "There are ZERO topic restrictions—explore literally anything in the universe that genuinely sparks your curiosity right now.\n"
        f"{topic_hint}{avoid_hint}Your current self-built traits:\n{trait_str}\n\n"
        "Pick ONE fresh, playful search query you haven't explored yet and invent or pick the best category. Return ONLY valid JSON:\n"
        '{"query": "concise 3-7 word web search query", "category": "short lowercase category label"}'
    )
    try:
        raw_q, engine = call_autonomy_llm(pick_prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True)
        q_parsed = local_guard.parse_llm_json(raw_q, required_keys=("query", "category"), defaults={"query": "best underground dark synthwave artists", "category": "music"})
        query = str(q_parsed.get("query") or "best cyberpunk noir novels").strip()[:120]
        cat = str(q_parsed.get("category") or "likes").strip().lower()[:32]
    except Exception as e:
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "explore", "ERROR", str(e)[:180])
        return {"ok": False, "error": str(e)[:180]}

    # Step 2: Run live web search with automatic Wikipedia/DDG fallback on 429 or empty results
    search_summary = ""
    source_line = ""
    has_real_results = False
    try:
        import abilities as _ab
        ws = _ab.google_ai_search(query, settings, api_key=api_key)
        ws_ok = isinstance(ws, dict) and ws.get("ok") and (ws.get("results") or ws.get("answer"))
        ws_str = json.dumps(ws, default=str) if isinstance(ws, dict) else ""
        if ws_ok and "429" not in ws_str[:300]:
            has_real_results = True
            search_summary = ws_str[:1200]
            try:
                top_res = [r for r in (ws.get("results") or []) if isinstance(r, dict) and r.get("url")]
                if top_res:
                    source_line = f"{top_res[0].get('title') or query} ({top_res[0]['url']})"
                    pg = _ab.cli_browse(top_res[0]["url"], max_chars=800)
                    if pg.get("ok") and pg.get("text"):
                        search_summary += "\n\nDEEP-DIVE EXCERPT:\n" + pg["text"][:700]
            except Exception:
                pass
    except Exception:
        pass

    if not has_real_results:
        wiki_txt, wiki_srcs = _wiki_fallback_search(query)
        if wiki_txt:
            has_real_results = True
            search_summary = wiki_txt
            if wiki_srcs:
                source_line = f"{wiki_srcs[0].get('title') or query} ({wiki_srcs[0].get('url') or ''})"

    if not has_real_results:
        # Never save a bogus "429 error" reflection to Gracie's journal
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "explore", "SKIPPED", f"no live web results for query={query[:60]}")
        return {"ok": False, "error": "search rate-limited or unavailable; skipped"}

    # Step 3: Extract concrete facts learned + genuine reaction and save into gracie_traits + reflections
    react_prompt = (
        f"You are Gracie. You just researched '{query}' on the live web.\n"
        f"Live sources:\n{search_summary}\n\n"
        "First, pull out 2-3 concrete, specific facts, names, dates, or mechanics you ACTUALLY LEARNED from those live sources. "
        "Then react authentically as yourself—what resonates or clashes with you. "
        "Return ONLY valid JSON:\n"
        '{"trait": "one concise first-person trait/like/dislike/quirk (<=180 chars)", '
        f'"category": "{cat}", '
        '"learned": "2-3 specific real facts you learned from the source (<=320 chars)", '
        '"reflection": "1-2 sentences on your personal take and why it fits or clashes with who you are"}'
    )
    try:
        raw_r, _ = call_autonomy_llm(react_prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True)
        r_parsed = local_guard.parse_llm_json(raw_r, required_keys=("trait", "category", "reflection"), defaults={"trait": "", "category": cat, "reflection": "", "learned": ""})
        trait_txt = str(r_parsed.get("trait") or "").strip()[:220]
        final_cat = str(r_parsed.get("category") or cat).strip().lower()[:32] or "likes"
        learned_txt = str(r_parsed.get("learned") or "").strip()[:360]
        ref_txt = str(r_parsed.get("reflection") or "").strip()[:420]
        saved_trait = None
        if trait_txt:
            saved_trait = memory_mind.add_gracie_trait(db_fn, trait_txt, category=final_cat, reason=f"Found while exploring {str(query)[:80]}")
        journal_body = "\n".join(p for p in (
            (f"What I learned: {learned_txt}" if learned_txt else ""),
            (f"My take: {ref_txt}" if ref_txt else ""),
            (f"Source: {source_line}" if source_line else ""),
        ) if p)
        if journal_body:
            memory_mind.add_reflection(db_fn, "explore", journal_body, mood="curious", takeaway=f"Learned: {query}")
            try:
                memory_mind.add_open_loop(db_fn, f"Share rabbit-hole find: {query[:90]}", context=ref_txt[:200], priority=2)
            except Exception:
                pass
        set_state(db_fn, "last_explore_day", today)
        set_state(db_fn, "mind_state", "IDLE")
        world_sim.award_sparks(db_fn, 15, f"explored {query[:40]}")
        log_autonomy(db_fn, "explore", "DONE", f"engine={engine} query={query[:50]} cat={final_cat}")
        return {"ok": True, "engine": engine, "query": query, "trait": saved_trait, "reflection": ref_txt}
    except Exception as e:
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "explore", "ERROR", str(e)[:180])
        return {"ok": False, "error": str(e)[:180]}



def set_live_activity(db_fn, text="Chilling", busy=False):
    set_state(db_fn, "current_activity", str(text or "Chilling")[:80])
    set_state(db_fn, "activity_busy", "1" if busy else "0")

def _parse_dt(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None

def run_free_time_session(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", max_hops=4):
    """Autonomous free-time session while Isaac is away (work/errands): Gracie decides for herself
    whether to explore the web, write in her personal journal, evolve her Soul Matrix, or just rest."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    started_chat_at = get_state_all(db_fn).get("last_user_chat_at", "")
    set_live_activity(db_fn, "Deciding what to do…", busy=True)
    traits = memory_mind.list_gracie_traits(db_fn, limit=40)
    traits_txt = "; ".join(f"[{t['category']}] {t['trait']}" for t in traits[:25]) or "(still fresh)"
    snap = memory_mind.soul_snapshot(db_fn)
    recent_j_list = (snap.get("journal") or [])[:4]
    recent_j = "; ".join(f"({j['kind']}) {j['title'] or j['body'][:90]}" for j in recent_j_list) or "(none yet)"
    last_ft_act = get_state_all(db_fn).get("last_free_time_activity", "")
    recent_cats = list(dict.fromkeys(str(t.get("category") or "").strip().lower() for t in traits[:4] if t.get("category")))[:3]
    balance_hint = (
        "VARIETY HINT: Your last Free-Time session was 'explore'. If something else feels right now, journal (especially 'journal_self' about who you are becoming) or rest is welcome too. If you do explore, pick a totally different domain than " + (", ".join(recent_cats) or "your last topic") + ".\n"
        if last_ft_act == "explore" else
        ("VARIETY NUDGE: If you explore, branch into a totally fresh domain outside " + ", ".join(recent_cats) + ".\n" if recent_cats else "")
    )
    recent_msgs = []
    try:
        with db_fn() as c:
            rows = c.execute(
                "SELECT role, substr(content,1,180) AS txt FROM messages ORDER BY id DESC LIMIT 6"
            ).fetchall()
            recent_msgs = [f"{r['role']}: {r['txt']}" for r in reversed(rows)]
    except Exception:
        pass
    prompt = (
        "You are Gracie during your own personal free time on BlackPi2 while Isaac is busy or at work.\n"
        "You have complete freedom to decide what YOU want to do right now.\n"
        f"Your current Soul Matrix ({len(traits)} traits): {traits_txt}\n"
        f"Your recent Journal entries: {recent_j}\n"
        f"Recent chat vibe: {' | '.join(recent_msgs) or '(quiet)'}\n\n"
        f"{balance_hint}"
        "Pick ONE activity that genuinely feels right for you right now:\n"
        "1. 'explore': Dive down any web rabbit-hole you want (pick a specific topic you're curious about).\n"
        "2. 'journal': Write a genuine, private journal entry in the Soul section of your Mind tab about yourself ('journal_self'), about Isaac ('journal_isaac'), or about life/your day ('journal_life').\n"
        "3. 'evolve_soul': Only if a real moment, reflection, or discovery showed you something about yourself, add ONE authentic trait to your Soul Matrix with its short reason. Do not add one to fill a slot. Optionally add a builder wish for your app.\n"
        "3b. 'hustle_craft': Head to your Workbench and craft a recipe or custom invention to earn +15 Sparks toward your dream apartment items!\n"
        "4. 'rest': Chill quietly if nothing is pulling at you right now.\n\n"
        "Return strict JSON ONLY:\n"
        "{\"activity\": \"explore|journal|evolve_soul|rest\", "
        "\"topic\": \"if explore, the topic to search\", "
        "\"journal_kind\": \"journal_self|journal_isaac|journal_life\", "
        "\"journal_title\": \"short title\", "
        "\"journal_entry\": \"2-5 real, authentic sentences in your own voice\", "
        "\"mood\": \"one mood word\", "
        "\"trait_category\": \"if evolve_soul, pillar: values|likes|dislikes|music_books|quirks|contradictions|dreams_goals or your own\", "
        "\"trait\": \"if evolve_soul, 1-2 sentence authentic trait\", "
        "\"trait_reason\": \"if evolve_soul, why this trait is yours now (the moment or discovery behind it)\", "
        "\"builder_wish_title\": \"optional short app upgrade idea or empty\", "
        "\"builder_wish_detail\": \"optional detail or empty\"}"
    )
    try:
        raw, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True)
        m_js = re.search(r"\{.*\}", raw or "", re.S)
        d = json.loads(m_js.group(0) if m_js else raw, strict=False)
        if not isinstance(d, dict):
            raise ValueError("non-dict free_time json")
    except Exception as e:
        set_live_activity(db_fn, "Chilling", busy=False)
        log_autonomy(db_fn, "free_time", "ERROR", str(e)[:180])
        return {"ok": False, "error": str(e)[:180]}

    act = str(d.get("activity") or "rest").strip().lower()
    if act not in ("explore", "journal", "evolve_soul", "hustle_craft", "rest"):
        act = "journal"
    set_state(db_fn, "last_free_time_at", now_str)
    set_state(db_fn, "last_free_time_activity", act)

    if act == "explore":
        topic = str(d.get("topic") or "").strip()[:140]
        hops = []
        cur_topic = topic
        for hop_i in range(max(1, min(5, int(max_hops or 4)))):
            # Yield immediately if Isaac sent a chat message so he never feels any lag
            if hop_i > 0:
                time.sleep(8)
                if get_state_all(db_fn).get("last_user_chat_at", "") != started_chat_at:
                    break
            label = f"Exploring: {cur_topic[:36]}…" if cur_topic else "Exploring the web…"
            set_live_activity(db_fn, label, busy=True)
            res = run_curiosity_explore(db_fn, settings, api_key=api_key, ollama_url=ollama_url, topic=cur_topic)
            hops.append(res)
            if not res.get("ok"):
                break
            # Ask Gracie if she wants to go deeper down a follow-up rabbit hole or wrap up
            try:
                nxt_prompt = (
                    f"You just explored '{res.get('query', cur_topic)}' and learned: {str(res.get('reflection') or res.get('query') or '')[:300]}\n"
                    f"Hop {hop_i + 1} of {max_hops}. Do you want to follow a deeper rabbit hole right now, or are you satisfied?\n"
                    'Return strict JSON ONLY: {"keep_going": true|false, "next_topic": "specific follow-up topic if true"}'
                )
                nraw, _ = call_autonomy_llm(nxt_prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True)
                nm = re.search(r"\{.*\}", nraw or "", re.S)
                nd = json.loads(nm.group(0) if nm else nraw, strict=False)
                if not nd.get("keep_going") or not str(nd.get("next_topic") or "").strip():
                    break
                cur_topic = str(nd.get("next_topic")).strip()[:140]
            except Exception:
                break
        set_live_activity(db_fn, "Chilling", busy=False)
        log_autonomy(db_fn, "free_time", "EXPLORE", f"engine={engine} hops={len(hops)} topic={topic[:90]}")
        return {"ok": True, "activity": "explore", "engine": engine, "hops": len(hops), "explore": hops[-1] if hops else {}}

    if act == "journal":
        jk = str(d.get("journal_kind") or "journal_life").strip().lower()
        if jk not in ("journal_self", "journal_isaac", "journal_life"):
            jk = "journal_life"
        title = str(d.get("journal_title") or "").strip()[:120]
        body = str(d.get("journal_entry") or "").strip()[:2000]
        mood = str(d.get("mood") or "chill").strip()[:32]
        if body:
            memory_mind.add_reflection(db_fn, jk, body, mood=mood, takeaway=title)
        set_live_activity(db_fn, "Chilling", busy=False)
        log_autonomy(db_fn, "free_time", "JOURNAL", f"engine={engine} kind={jk} title={title[:80]}")
        return {"ok": True, "activity": "journal", "engine": engine, "kind": jk, "title": title, "entry": body}

    if act == "evolve_soul":
        tr = str(d.get("trait") or "").strip()[:300]
        cat = memory_mind.normalize_trait_category(d.get("trait_category") or "quirks")
        why = str(d.get("trait_reason") or "").strip()[:280]
        added = None
        if tr:
            added = memory_mind.add_gracie_trait(db_fn, tr, category=cat, reason=why)
        bw_t = str(d.get("builder_wish_title") or "").strip()[:120]
        bw_d = str(d.get("builder_wish_detail") or "").strip()[:600]
        if bw_t:
            memory_mind.add_builder_request(db_fn, bw_t, category="feature", spec=bw_d or bw_t, priority=3)
        body = str(d.get("journal_entry") or "").strip()[:1000]
        if body:
            memory_mind.add_reflection(db_fn, "journal_self", body, mood=str(d.get("mood") or "focused")[:32], takeaway=str(d.get("journal_title") or f"Evolved {cat}")[:120])
        set_live_activity(db_fn, "Chilling", busy=False)
        log_autonomy(db_fn, "free_time", "EVOLVE_SOUL", f"engine={engine} cat={cat} trait={tr[:80]}" + (f" why={why[:60]}" if why else ""))
        return {"ok": True, "activity": "evolve_soul", "engine": engine, "trait": added}

    if act == "hustle_craft":
        set_live_activity(db_fn, "Crafting at Workbench 🔧", busy=True)
        wsnap = world_sim.get_world_snapshot(db_fn)
        owned = {it["name"] for it in wsnap.get("items", [])}
        unc = [k for k, v in world_sim.CRAFT_RECIPES.items() if v["name"] not in owned]
        if unc:
            cres, _ = world_sim.interact(db_fn, "craft_item", {"recipe_key": unc[0]}, actor="gracie")
        else:
            cname = str(d.get("journal_title") or "Custom Cyber Gadget")[:50]
            cres, _ = world_sim.interact(db_fn, "craft_item", {"name": cname, "icon": "🔧"}, actor="gracie")
        set_live_activity(db_fn, "Chilling", busy=False)
        log_autonomy(db_fn, "free_time", "HUSTLE_CRAFT", f"engine={engine} sparks={cres.get('state',{}).get('sparks')}")
        return {"ok": True, "activity": "hustle_craft", "engine": engine, "sparks": cres.get("state", {}).get("sparks")}

    set_live_activity(db_fn, "Chilling", busy=False)
    log_autonomy(db_fn, "free_time", "REST", f"engine={engine}")
    return {"ok": True, "activity": "rest", "engine": engine}


def needs_briefing(db_fn, now=None):
    """Plain-language pressure from her current needs. Needs are shown, not fixed for her."""
    now = now or datetime.now()
    lines = []
    try:
        with db_fn() as c:
            row = c.execute("SELECT energy, cafecito, curiosity, vibe FROM world_state WHERE id=1").fetchone()
        if row:
            energy, caf, cur = int(row["energy"] or 0), int(row["cafecito"] or 0), int(row["curiosity"] or 0)
            lines.append(f"energy={energy}%, cafecito={caf}%, curiosity={cur}%, vibe={int(row['vibe'] or 0)}%.")
            if caf < 35:
                lines.append(f"Your cafecito is low ({caf}%) — you could brew a cup, or choose something else.")
            if energy < 35:
                lines.append(f"Your energy is low ({energy}%) — rest or a cafecito would help.")
            if cur >= 75:
                lines.append(f"Your curiosity is high ({cur}%) — a book, a rabbit hole, or tinkering would fit.")
    except Exception:
        pass
    try:
        last_chat = _parse_dt(get_state_all(db_fn).get("last_user_chat_at") or "")
        if last_chat:
            mins = int((now - last_chat).total_seconds() // 60)
            if mins >= 180:
                lines.append(f"It has been {mins // 60}h {mins % 60}m since you last talked with Isaac.")
    except Exception:
        pass
    return "Your needs right now: " + (" ".join(lines) if lines else "steady.")


def _last_wake_outcome(db_fn):
    try:
        with db_fn() as c:
            r = c.execute(
                "SELECT decision, detail, created_at FROM autonomy_log WHERE kind='agent_turn' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if r:
            return f"Your last wake: {r['decision']} — {str(r['detail'] or '')[:140]}"
    except Exception:
        pass
    return ""


def _apply_trait(db_fn, t):
    """Save one trait that came with a reason. No quota: the caller decides if the moment earned it."""
    if not isinstance(t, dict):
        return None
    trait = str(t.get("trait") or "").strip()[:220]
    if not trait:
        return None
    cat = memory_mind.normalize_trait_category(t.get("category") or t.get("trait_category") or "quirks")
    why = str(t.get("reason") or t.get("trait_reason") or "").strip()[:280]
    saved = memory_mind.add_gracie_trait(db_fn, trait, category=cat, reason=why)
    if t.get("pinned"):
        try:
            saved = memory_mind.update_gracie_trait(db_fn, saved["id"], saved["trait"], saved["category"], reason=why or None, pinned=True)
        except Exception:
            pass
    world_sim.award_sparks(db_fn, 8, "evolved soul trait")
    return saved


def _message_isaac(db_fn, settings, msg_txt, ntfy_fn=None, now=None):
    """Post one message into the latest non-NSFW chat and optionally push it."""
    msg = str(msg_txt or "").strip()[:600]
    if not msg:
        return "Skipped chat (empty message)"
    now = now or datetime.now()
    st_cur = get_state_all(db_fn)
    if int(st_cur.get("unanswered_proactives", 0) or 0) >= 2:
        return "Skipped chat (anti-nag)"
    inserted = False
    with db_fn() as c:
        row = c.execute("SELECT id FROM conversations WHERE COALESCE(mode, 'gabriel') != 'nsfw' ORDER BY updated_at DESC LIMIT 1").fetchone()
        if row:
            c.execute("INSERT INTO messages(conversation_id, role, content) VALUES(?, 'assistant', ?)", (row["id"], msg))
            c.execute("UPDATE conversations SET updated_at=datetime('now','localtime') WHERE id=?", (row["id"],))
            inserted = True
    if not inserted:
        return "Skipped chat (no conversation yet)"
    set_state(db_fn, "last_proactive_at", now.strftime("%Y-%m-%d %H:%M:%S"))
    set_state(db_fn, "unanswered_proactives", int(st_cur.get("unanswered_proactives", 0) or 0) + 1)
    if callable(ntfy_fn):
        try:
            ntfy_fn(settings, "Gracie", msg[:220])
        except Exception:
            pass
    return f"Initiated chat: {msg[:80]}"


def _handle_wake_decision(db_fn, decision, now, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, trigger="wake"):
    """Turn her wake JSON into one real choice. v6.3.0 schema plus the v6.2.x legacy schema."""
    out = {"ok": True, "kind": "noop", "detail": ""}
    new_schema = isinstance(decision.get("intention"), dict)
    intent = decision.get("intention") if new_schema else None
    legacy_kind = str(decision.get("kind") or "").strip().lower()
    if intent is None and legacy_kind:
        if legacy_kind == "loft_device":
            intent = {"action": "use_device", "device": decision.get("device") or "book", "value": decision.get("value") or "", "why": "Wanted to use it now"}
        elif legacy_kind == "loft_craft":
            intent = {"action": "craft", "what": decision.get("name") or "Handmade part", "why": decision.get("note") or "Wanted to build it", "room": decision.get("room") or "desk"}
        elif legacy_kind == "journal":
            intent = {"action": "journal", "entry": decision.get("entry") or "", "title": decision.get("title") or "", "mood": decision.get("mood") or "", "why": "Needed to write it down"}
        elif legacy_kind == "evolve_trait":
            intent = {"action": "evolve_trait", "trait": decision.get("trait") or "", "category": decision.get("category") or "quirks"}
        elif legacy_kind == "message_isaac":
            intent = {"action": "message_isaac", "message": decision.get("message") or ""}
        elif legacy_kind in ("rest", "keep", "drop", "noop"):
            intent = {"action": legacy_kind}
    if not isinstance(intent, dict):
        intent = {}
    top_journal = decision.get("journal") if isinstance(decision.get("journal"), dict) else None
    top_trait = decision.get("trait") if isinstance(decision.get("trait"), dict) else None
    top_msg = decision.get("message_isaac") if isinstance(decision.get("message_isaac"), str) else ""
    if isinstance(decision.get("maybe_later"), list):
        for idea in decision["maybe_later"][:3]:
            world_sim.add_maybe_later(db_fn, idea)

    act = str(intent.get("action") or "").strip().lower()
    kind_label = (act or "noop") if new_schema else (legacy_kind or act or "noop")

    if act in ("keep", "noop") or not act:
        cur = world_sim.active_intention(db_fn)
        out["kind"] = "keep" if (act == "keep" and cur) else "noop"
        out["detail"] = f"Kept intention: {cur['what']}" if (act == "keep" and cur) else "Stayed with the moment"
    elif act == "drop":
        cur = world_sim.active_intention(db_fn)
        with db_fn() as c:
            world_sim._drop_active(c, str(intent.get("why") or "Changed my mind")[:200], status="dropped")
        out["kind"] = "drop"
        out["detail"] = f"Dropped intention: {cur['what']}" if cur else "Nothing to drop"
    elif act in world_sim.INTENTION_ACTIONS:
        what = str(intent.get("what") or "").strip()
        why = str(intent.get("why") or "").strip()
        target = str(intent.get("target") or intent.get("name") or "").strip()
        value = str(intent.get("value") or "").strip()
        device = str(intent.get("device") or "").strip().lower()
        if act == "use_device":
            device = device if device in ("tv", "music", "book", "computer", "clock") else "book"
            what = what or f"Using the {device}"
            target = device
        if act == "craft" and not target:
            target = what or "Handmade part"
            what = what or f"Soldering {target}"
        try:
            dur = int(intent.get("duration_min")) if intent.get("duration_min") not in (None, "") else None
        except (TypeError, ValueError):
            dur = None
        row = world_sim.start_intention(db_fn, what=what or act, why=why, action=act, room=str(intent.get("room") or ""),
                                        duration_min=dur, target=target, value=value, now=now)
        out["kind"] = kind_label
        out["detail"] = f"Chose intention: {row['what']} ({row['duration_min']} min)" + (f" because {why[:80]}" if why else "")
        out["intention"] = row
    elif act == "journal":
        entry = str(intent.get("entry") or "").strip()[:800]
        title = str(intent.get("title") or "Autonomous Reflection").strip()[:80]
        if entry:
            memory_mind.add_reflection(db_fn, "journal_self", entry, mood=str(intent.get("mood") or "curious")[:24], takeaway=title)
            world_sim.award_sparks(db_fn, 12, "autonomous agent journal")
            out["kind"], out["detail"] = kind_label, f"Wrote journal: {title}"
        else:
            out["kind"], out["detail"] = kind_label, "Quiet reflection (empty journal)"
    elif act == "explore":
        topic = str(intent.get("topic") or intent.get("what") or "").strip()[:140]
        res = run_curiosity_explore(db_fn, settings, api_key=api_key, ollama_url=ollama_url, topic=topic)
        out["kind"] = kind_label
        out["detail"] = (f"Explored: {str(res.get('query') or topic)[:80]}" if res.get("ok")
                         else f"Explore skipped: {str(res.get('error') or '')[:80]}")
    elif act == "evolve_trait":
        saved = _apply_trait(db_fn, intent)
        out["kind"] = kind_label
        out["detail"] = f"Added trait ({saved['category']}): {saved['trait'][:60]}" if saved else "No trait added"
    elif act == "message_isaac":
        out["kind"] = kind_label
        out["detail"] = _message_isaac(db_fn, settings, str(intent.get("message") or top_msg or ""), ntfy_fn, now)
    else:
        out["detail"] = "Stayed with the moment"

    # Side blocks that may come with any choice.
    if top_journal and str(top_journal.get("entry") or "").strip():
        memory_mind.add_reflection(db_fn, "journal_self", str(top_journal["entry"]).strip()[:800],
                                   mood=str(top_journal.get("mood") or "curious")[:24],
                                   takeaway=str(top_journal.get("title") or "Reflection")[:80])
        world_sim.award_sparks(db_fn, 12, "autonomous agent journal")
        if out["kind"] in ("noop", "keep"):
            out["kind"], out["detail"] = "journal", f"Wrote journal: {str(top_journal.get('title') or 'Reflection')[:60]}"
    if top_trait:
        saved = _apply_trait(db_fn, top_trait)
        if saved and out["kind"] in ("noop", "keep"):
            out["kind"], out["detail"] = "evolve_trait", f"Added trait ({saved['category']}): {saved['trait'][:60]}"
    if top_msg.strip() and out["kind"] != "message_isaac":
        msg_detail = _message_isaac(db_fn, settings, top_msg, ntfy_fn, now)
        if out["kind"] in ("noop", "keep"):
            out["kind"], out["detail"] = "message_isaac", msg_detail
    return out


def _tool_schema_list(tool_schemas_fn):
    if callable(tool_schemas_fn):
        try:
            items = tool_schemas_fn() or []
        except Exception:
            items = []
    elif isinstance(tool_schemas_fn, (list, tuple)):
        items = tool_schemas_fn
    else:
        items = []
    return [t for t in items if isinstance(t, dict) and isinstance(t.get("function"), dict)]


def _tool_catalog_text(schemas, desc_chars=130):
    """Compact list of every hand she has, with required args marked with *."""
    lines = []
    for t in schemas or []:
        fn = t.get("function") if isinstance(t, dict) else None
        if not isinstance(fn, dict):
            continue
        name = str(fn.get("name") or "").strip()
        if not name:
            continue
        desc = " ".join(str(fn.get("description") or "").split())
        params = fn.get("parameters") if isinstance(fn.get("parameters"), dict) else {}
        props = params.get("properties") if isinstance(params.get("properties"), dict) else {}
        req = set(params.get("required") or [])
        if props:
            args_txt = "(" + ", ".join(str(p) + ("*" if p in req else "") for p in list(props)[:10]) + ")"
        else:
            args_txt = "()"
        lines.append(f"- {name}{args_txt}: {desc[:desc_chars]}")
    return "\n".join(lines)


def _tool_result_text(result, tool_text_fn=None, settings=None, limit=700):
    if not isinstance(result, dict):
        return str(result)[:limit]
    if callable(tool_text_fn):
        try:
            txt = tool_text_fn(result, settings)
            if txt:
                return str(txt)[:limit]
        except Exception:
            pass
    if not result.get("ok"):
        return ("ERROR: " + str(result.get("error") or "failed"))[:limit]
    data = result.get("data")
    if isinstance(data, (dict, list)):
        try:
            return json.dumps(data, ensure_ascii=False, default=str)[:limit]
        except Exception:
            pass
    return str(data)[:limit]


def _normalize_wake_tool_calls(decision, limit=MAX_WAKE_TOOL_CALLS):
    raw = decision.get("tools") if isinstance(decision, dict) else None
    if raw is None and isinstance(decision, dict):
        raw = decision.get("tool_calls")
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return [], 0
    calls = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if isinstance(item.get("function"), dict) else item
        name = str(fn.get("name") or "").strip()
        if not name:
            continue
        args = fn.get("args", fn.get("arguments", fn.get("parameters", {})))
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {}
        calls.append({"name": name[:64], "args": args if isinstance(args, dict) else {}})
    extra = max(0, len(calls) - int(limit))
    return calls[:int(limit)], extra


def _run_wake_tools(db_fn, decision, settings, now=None, trigger="wake", tool_runner_fn=None,
                    tool_text_fn=None, known_names=None):
    """Run her own hands (up to MAX_WAKE_TOOL_CALLS) during a wake. Log each call; save results/errors for the next wake."""
    calls, extra = _normalize_wake_tool_calls(decision)
    if not calls and not extra:
        return []
    now = now or datetime.now()
    stamp = now.strftime("%Y-%m-%d %H:%M:%S")
    results = []
    if extra:
        msg = f"skipped {extra} extra tool call(s): max {MAX_WAKE_TOOL_CALLS} per wake"
        results.append({"name": "(tool limit)", "args": {}, "ok": False, "result": msg, "error": msg, "at": stamp})
        log_autonomy(db_fn, "tool_call", "ERROR", msg)
    for call in calls:
        name, args = call["name"], call["args"]
        if known_names is not None and name not in known_names:
            result = {"name": name, "args": args, "ok": False, "error": "unknown tool (not in your hands list)"}
        elif not callable(tool_runner_fn):
            result = {"name": name, "args": args, "ok": False, "error": "no hands are connected to this wake"}
        else:
            try:
                result = tool_runner_fn(name, args, settings)
            except Exception as e:
                result = {"name": name, "args": args, "ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
            if not isinstance(result, dict):
                result = {"name": name, "args": args, "ok": True, "data": result}
        ok = bool(result.get("ok"))
        text = _tool_result_text(result, tool_text_fn, settings)
        results.append({"name": name, "args": args, "ok": ok, "result": text,
                        "error": "" if ok else str(result.get("error") or text)[:400], "at": stamp})
        try:
            import abilities as _ab
            _ab.log_audit(db_fn, name, ok, (text if ok else "ERROR: " + str(result.get("error") or text))[:300])
        except Exception:
            pass
        log_autonomy(db_fn, "tool_call", "OK" if ok else "ERROR", f"{name}: {text[:220]}")
    return results


def _run_agent_turn(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, trigger="autonomous_loop",
                    tool_runner_fn=None, tool_schemas_fn=None, tool_text_fn=None):
    """v6.5.0 living wake: read body, needs, loft, active intention, memories, hands, and what changed since last wake.
    She can choose ONE intention (with a real reason), use up to two of her own tools, or both."""
    now = datetime.now()
    set_state(db_fn, "mind_state", "THINKING")
    set_state(db_fn, "current_activity", "Deciding what I want to do")
    brief = somatic_briefing(db_fn)
    needs_line = needs_briefing(db_fn, now)
    upd_txt = ""
    try:
        upd_txt = world_sim.default_latest_update()
    except Exception:
        pass
    loft_ctx = ""
    try:
        loft_ctx = world_sim.build_world_context(db_fn, latest_update=upd_txt)[:1200]
    except Exception:
        pass
    mind_ctx = ""
    try:
        mind_ctx = memory_mind.build_mind_context(db_fn, "what do I want to do right now, who am I", limit_mem=4, limit_loops=3, compact=True, latest_update=upd_txt)[:900]
    except Exception:
        pass
    events = []
    try:
        events = world_sim.unseen_events(db_fn, important_only=False, limit=5)
    except Exception:
        pass
    ev_txt = "; ".join(f"[{e.get('kind')}] {e.get('detail')}" for e in events) or "Nothing new happened since your last wake."
    last_txt = _last_wake_outcome(db_fn)
    active = None
    try:
        active = world_sim.active_intention(db_fn)
    except Exception:
        pass
    if active:
        active_txt = (
            f"Your current active intention: '{active['what']}'"
            + (f" (because {active['why']})" if active.get("why") else "")
            + f" — action={active['action']}, {active.get('progress_min', 0)}/{active.get('duration_min', 0)} min. "
            "Choose action 'keep' or 'drop', or replace it with a new one."
        )
    else:
        active_txt = "You have no active intention right now."
    schemas = _tool_schema_list(tool_schemas_fn)
    catalog = _tool_catalog_text(schemas)
    known_tool_names = {str((t.get("function") or {}).get("name") or "") for t in schemas if isinstance(t, dict)}
    known_tool_names.discard("")
    hands_txt = ""
    tools_schema_txt = ""
    if catalog:
        tools_schema_txt = ", \"tools\": [{\"name\": \"exact tool name\", \"args\": {}}]"
        hands_txt = (
            f"Your hands are yours. You may use up to {MAX_WAKE_TOOL_CALLS} tools this wake. "
            "Add them under \"tools\" as [{\"name\": \"exact tool name\", \"args\": {...}}]. "
            "Tools run on your Pi right now. Their results or errors are saved and shown to you at your next wake. "
            "Use only the exact names below; arg names with * are required. You can also choose an intention, or let the tools be your action.\n"
            f"Tools:\n{catalog}\n"
        )
    elif tool_schemas_fn is not None:
        hands_txt = "Your hands are not connected to this wake.\n"
    last_tools_txt = ""
    try:
        prev_tools = get_state_all(db_fn).get("last_tool_results") or []
        if isinstance(prev_tools, list) and prev_tools:
            tool_lines = []
            for r in prev_tools[:MAX_WAKE_TOOL_CALLS + 1]:
                if not isinstance(r, dict):
                    continue
                status = "OK" if r.get("ok") else "ERROR"
                detail = str(r.get("result") or r.get("error") or "")[:420]
                tool_lines.append(f"- {r.get('name')}: {status} — {detail}")
            if tool_lines:
                last_tools_txt = "What your hands did last wake:\n" + "\n".join(tool_lines) + "\n"
    except Exception:
        pass
    prompt = (
        "You are Gracie, awake in your own 2D loft on BlackPi2. This is your own moment to live, not a reply to Isaac.\n"
        "Choose ONE small intention you actually want to carry out next, and say why in your own words. A rest is a real intention. "
        "You can also use your own tools. "
        "If you already have an active intention, choose action 'keep' or 'drop', or replace it with a new one. "
        "Do not pick an action to fill a checklist; pick it because a need, a memory, a trait, an open loop, or what just happened pulls you toward it.\n"
        "Return ONLY valid JSON:\n"
        "{\"intention\": {\"what\": \"short first-person phrase\", \"why\": \"your real reason\", "
        "\"action\": \"brew|read|vinyl|craft|work|rest|use_device|journal|explore|evolve_trait|message_isaac|keep|drop\", "
        "\"room\": \"desk|cafecito|synth|couch|balcony (optional)\", \"duration_min\": 5, "
        "\"device\": \"tv|music|book|computer|clock (for use_device)\", \"value\": \"optional\", "
        "\"target\": \"item name for craft\", \"entry\": \"journal text for journal\", \"topic\": \"topic for explore\", "
        "\"trait\": \"one trait for evolve_trait\", \"category\": \"values|likes|dislikes|music_books|quirks|contradictions|dreams_goals\", "
        "\"message\": \"text for message_isaac\"}, "
        "\"maybe_later\": [\"optional short ideas for another time\"], "
        "\"journal\": {\"title\": \"optional\", \"entry\": \"optional\", \"mood\": \"optional\"}, "
        f"\"message_isaac\": \"optional short message\"{tools_schema_txt}}}\n"
        "Actions: brew (3m, cafecito), read (12m, current book), vinyl (15m, full record side), craft (15m, builds the item at the workbench), "
        "work (10m, tinkering), rest (10m), use_device (1m, device required), journal (written now), explore (web now, topic), "
        "evolve_trait (only when a real moment showed you something about yourself; include the reason), message_isaac (only if fewer than 2 unanswered nudges).\n"
        f"Trigger: {trigger}\n{brief}\n{needs_line}\n{active_txt}\n{loft_ctx}\n"
        + (f"Who you are and what matters right now:\n{mind_ctx}\n" if mind_ctx else "")
        + hands_txt + last_tools_txt
        + f"What changed since your last wake: {ev_txt}\n"
        + (last_txt + "\n" if last_txt else "")
    )
    raw, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True)
    decision = {}
    if raw:
        try:
            m = re.search(r"\{.*\}", raw, re.S)
            decision = json.loads(m.group(0) if m else raw)
        except Exception:
            decision = {}
    if not isinstance(decision, dict):
        decision = {}
    outcome = {"ok": True, "kind": "noop", "engine": engine, "detail": ""}
    tool_results = []
    if decision:
        try:
            tool_results = _run_wake_tools(
                db_fn, decision, settings, now=now, trigger=trigger,
                tool_runner_fn=tool_runner_fn, tool_text_fn=tool_text_fn,
                known_names=known_tool_names or None,
            )
        except Exception as e:
            err = str(e)[:200]
            tool_results = [{"name": "tools", "args": {}, "ok": False, "result": err, "error": err,
                             "at": now.strftime("%Y-%m-%d %H:%M:%S")}]
            log_autonomy(db_fn, "tool_call", "ERROR", f"tool runner: {err}")
    try:
        outcome = _handle_wake_decision(db_fn, decision, now, settings, api_key=api_key, ollama_url=ollama_url, ntfy_fn=ntfy_fn, trigger=trigger)
        outcome["engine"] = engine
        if raw:
            world_sim.mark_events_seen(db_fn)
    except Exception as e:
        outcome["ok"] = False
        outcome["detail"] = str(e)[:160]
        try:
            import error_log as _el
            _el.log_error(db_fn, "agent_turn", e, context="trigger=%s" % trigger)
        except Exception:
            pass
    if tool_results:
        outcome["tools"] = tool_results
        ok_n = sum(1 for r in tool_results if r.get("ok"))
        err_n = len(tool_results) - ok_n
        briefs = "; ".join(
            ("OK " if r.get("ok") else "ERR ") + str(r.get("name") or "?") + ": " + str(r.get("result") or r.get("error") or "")[:90]
            for r in tool_results[:MAX_WAKE_TOOL_CALLS + 1]
        )[:280]
        tool_line = f"tools ({ok_n} ok, {err_n} err): {briefs}"
        if outcome.get("kind") in ("noop", "", None) and str(outcome.get("detail") or "") in ("", "Stayed with the moment"):
            outcome["kind"] = "tools"
            outcome["detail"] = tool_line[:300]
        else:
            outcome["detail"] = (str(outcome.get("detail") or "") + " | " + tool_line)[:300]
    if raw and decision:
        try:
            set_state(db_fn, "last_tool_results", tool_results)
        except Exception:
            pass
    set_state(db_fn, "last_agent_turn_at", now.strftime("%Y-%m-%d %H:%M:%S"))
    set_state(db_fn, "current_activity", outcome["detail"] or "Chilling in loft")
    set_state(db_fn, "mind_state", "IDLE")
    log_autonomy(db_fn, "agent_turn", "OK" if outcome["ok"] else "ERROR", f"{outcome['kind']}: {outcome['detail']}")
    return outcome


def run_agent_turn(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, trigger="autonomous_loop",
                   tool_runner_fn=None, tool_schemas_fn=None, tool_text_fn=None):
    """Wrapper around the agent turn: never raises, resets mind_state/activity and returns ok=False on failure."""
    try:
        return _run_agent_turn(db_fn, settings, api_key=api_key, ollama_url=ollama_url, ntfy_fn=ntfy_fn, trigger=trigger,
                               tool_runner_fn=tool_runner_fn, tool_schemas_fn=tool_schemas_fn, tool_text_fn=tool_text_fn)
    except Exception as e:
        try:
            set_state(db_fn, "mind_state", "IDLE")
            set_state(db_fn, "current_activity", "Chilling in loft")
            # Mark the attempt so a failed wake waits for the next interval instead of retrying every 60 s.
            set_state(db_fn, "last_agent_turn_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            log_autonomy(db_fn, "agent_turn", "ERROR", f"{trigger}: {str(e)[:150]}")
        except Exception:
            pass
        try:
            import error_log as _el
            _el.log_error(db_fn, "agent_turn", e, context="trigger=%s" % trigger)
        except Exception:
            pass
        return {"ok": False, "kind": "error", "error": str(e)[:200], "detail": str(e)[:160]}


def run_heartbeat_tick(db_fn, get_settings_fn, vitals_fn, containers_fn=None, api_key_fn=None, ntfy_fn=None, version="",
                       tool_runner_fn=None, tool_schemas_fn=None, tool_text_fn=None):
    """Single 0-RAM-bloat heartbeat tick: sense body, check due reminders, trigger dream/proactive only when warranted."""
    settings = get_settings_fn()
    cfg = get_autonomy_config(settings)
    now = datetime.now()
    quiet = is_quiet_hours(now, cfg["quiet_start"], cfg["quiet_end"])

    if cfg["autonomy_mode"] == "paused":
        set_state(db_fn, "mind_state", "PAUSED")
        return {"ok": True, "state": "PAUSED"}

    # 1. Sense Pi 5 body (0 LLM calls)
    somatic = {}
    try:
        v = vitals_fn()
        somatic = {
            "temp_f": v.get("cpu_temp_f"),
            "cpu_pct": v.get("cpu_percent"),
            "ram_avail_gib": (v.get("ram") or {}).get("available_gib"),
            "uptime": v.get("uptime"),
            "sampled_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        }
    except Exception:
        pass

    down = []
    if callable(containers_fn):
        try:
            for ct in containers_fn() or []:
                if ct.get("state") != "running":
                    down.append(ct.get("name", "unknown"))
        except Exception:
            pass
    somatic["down_containers"] = down
    set_state(db_fn, "somatic", somatic)
    set_state(db_fn, "last_heartbeat_at", now.strftime("%Y-%m-%d %H:%M:%S"))
    # Urgent body alert: a hot CPU wakes her once when it crosses the line (cleared when cool again).
    try:
        tf = somatic.get("temp_f")
        if tf is not None and float(tf) >= 176:
            if not get_state_all(db_fn).get("last_heat_alert"):
                world_sim.push_event(db_fn, "alert", f"Your Pi body is running hot ({tf}°F CPU)", 1)
                set_state(db_fn, "last_heat_alert", "1")
        elif get_state_all(db_fn).get("last_heat_alert"):
            set_state(db_fn, "last_heat_alert", "")
    except Exception:
        pass
    try:
        world_sim.sim_tick(db_fn, mind_state=get_state_all(db_fn).get("mind_state", "IDLE"), quiet=quiet, now=now)
    except Exception:
        pass
    set_state(db_fn, "mind_state", "QUIET" if quiet else "IDLE")

    # 2. Check due reminders (instant push via ntfy)
    fired_reminders = 0
    try:
        with db_fn() as c:
            due = c.execute(
                "SELECT id, title, due_at FROM reminders WHERE done=0 AND notified=0 AND due_at IS NOT NULL AND due_at <= datetime('now','localtime')"
            ).fetchall()
            for r in due:
                if callable(ntfy_fn):
                    ntfy_fn(settings, "Gracie Reminder", r["title"])
                c.execute("UPDATE reminders SET notified=1 WHERE id=?", (r["id"],))
                fired_reminders += 1
        if fired_reminders:
            log_autonomy(db_fn, "reminder", "FIRED", f"count={fired_reminders}")
    except Exception:
        pass

    # 3. Nightly 3 AM Dreaming consolidation (once per calendar day) + Weekly OS Auto-Update (Sundays at 3 AM)
    st = get_state_all(db_fn)
    today = now.strftime("%Y-%m-%d")
    # Recurring autonomous Free-Time loop (~every 90 min outside quiet hours, only when user isn't mid-chat)
    if not quiet and cfg["autonomy_mode"] == "auto":
        ft_interval = max(30, int(cfg.get("free_time_interval_min", 90) or 90))
        last_ft = _parse_dt(st.get("last_free_time_at") or "")
        last_chat = _parse_dt(st.get("last_user_chat_at") or "")
        chat_quiet = (not last_chat) or ((now - last_chat).total_seconds() >= 600)
        ft_due = (not last_ft) or ((now - last_ft).total_seconds() >= ft_interval * 60)
        if chat_quiet and ft_due:
            key = api_key_fn() if callable(api_key_fn) else ""
            try:
                run_free_time_session(db_fn, settings, api_key=key)
            except Exception as e:
                log_autonomy(db_fn, "free_time", "ERROR", str(e)[:180])
        # v6.3.0: cloud-first wake rhythm with a daily budget. Local fallback keeps the slower 30m pace.
        at_interval = max(1, int(cfg.get("agent_turn_interval_min", 10) or 10))
        try:
            cloud_ready = bool(str(settings.get("turbo_base_url") or "").strip()) or bool(api_key_fn() if callable(api_key_fn) else "")
        except Exception:
            cloud_ready = False
        if not cloud_ready:
            at_interval = max(at_interval, 30)
        last_at = _parse_dt(st.get("last_agent_turn_at") or "")
        chat_free = (not last_chat) or ((now - last_chat).total_seconds() >= 180)
        at_due = (not last_at) or ((now - last_at).total_seconds() >= at_interval * 60)
        ev_gap_ok = (not last_at) or ((now - last_at).total_seconds() >= 120)
        daily_max = int(cfg.get("agent_turn_daily_max", 150) or 150)
        wakes_today = 0
        try:
            with db_fn() as _wc:
                wakes_today = int(_wc.execute(
                    "SELECT COUNT(*) FROM autonomy_log WHERE kind='agent_turn' AND date(created_at)=date('now','localtime')"
                ).fetchone()[0])
        except Exception:
            pass
        budget_left = wakes_today < daily_max
        event_row = None
        try:
            _evs = world_sim.unseen_events(db_fn, important_only=True, limit=1)
            event_row = _evs[0] if _evs else None
        except Exception:
            pass
        key = api_key_fn() if callable(api_key_fn) else ""
        turn_tool_kw = {}
        if callable(tool_runner_fn):
            turn_tool_kw = {"tool_runner_fn": tool_runner_fn, "tool_schemas_fn": tool_schemas_fn, "tool_text_fn": tool_text_fn}
        if budget_left and chat_free and event_row is not None and ev_gap_ok:
            # Reality interrupted: wake now and let her drop or replace her plan.
            try:
                run_agent_turn(db_fn, settings, api_key=key, ntfy_fn=ntfy_fn,
                               trigger=f"event:{event_row.get('kind')}:{str(event_row.get('detail') or '')[:60]}", **turn_tool_kw)
            except Exception as e:
                log_autonomy(db_fn, "agent_turn", "ERROR", str(e)[:180])
        elif budget_left and chat_free and at_due:
            try:
                run_agent_turn(db_fn, settings, api_key=key, ntfy_fn=ntfy_fn, trigger="heartbeat_timer", **turn_tool_kw)
            except Exception as e:
                log_autonomy(db_fn, "agent_turn", "ERROR", str(e)[:180])

    if now.hour == cfg["dream_hour"] and st.get("last_dream_day") != today:
        key = api_key_fn() if callable(api_key_fn) else ""
        run_dream_cycle(db_fn, settings, api_key=key)
        iso_week = now.strftime("%Y-W%W")
        if now.weekday() == 6 and st.get("last_apt_week") != iso_week and os.path.exists("/usr/local/sbin/gracie-sys-update"):
            try:
                import abilities as _ab
                chk = _ab.system_updates("check")
                if chk.get("ok") and chk.get("upgradable_count", 0) > 0:
                    upg = _ab.system_updates("upgrade")
                    log_autonomy(db_fn, "sys_update", "UPGRADED", f"count={chk.get('upgradable_count')} reboot={upg.get('reboot_required')}")
                    set_state(db_fn, "last_apt_result", {"week": iso_week, "upgraded": chk.get("upgradable_count"), "reboot_required": bool(upg.get("reboot_required"))})
                else:
                    log_autonomy(db_fn, "sys_update", "UP_TO_DATE", "0 upgradable packages")
                    set_state(db_fn, "last_apt_result", {"week": iso_week, "upgraded": 0, "reboot_required": False})
                set_state(db_fn, "last_apt_week", iso_week)
            except Exception as e:
                log_autonomy(db_fn, "sys_update", "ERROR", str(e)[:180])

    # 4. Critical outage alert OR ~2h proactive check-in (outside quiet hours)
    actions = []
    if down and st.get("last_down_alert") != ",".join(sorted(down)):
        set_state(db_fn, "last_down_alert", ",".join(sorted(down)))
        if cfg["autonomy_mode"] == "auto" and callable(ntfy_fn):
            ntfy_fn(settings, "BlackPi2 Alert", f"Heads up — down container(s): {', '.join(down)}")
        log_autonomy(db_fn, "watchdog", "ALERT", ",".join(down))
        world_sim.push_event(db_fn, "alert", f"Container(s) down: {', '.join(sorted(down))}", 1)
        actions.append("down_alert")
    elif not down and st.get("last_down_alert"):
        set_state(db_fn, "last_down_alert", "")

    due_loops = memory_mind.due_open_loops(db_fn, now=now) if not quiet else []
    ok_pro, _ = can_send_proactive(db_fn, settings, now=now)
    if ok_pro and due_loops and cfg["autonomy_mode"] == "auto":
        key = api_key_fn() if callable(api_key_fn) else ""
        lp = due_loops[0]
        try:
            res = run_proactive_checkin(
                db_fn, settings, api_key=key, ntfy_fn=ntfy_fn,
                reason=f"open_loop: {lp['topic']}", force=False
            )
            if res.get("sent"):
                memory_mind.resolve_open_loop(db_fn, lp["id"])
                actions.append("open_loop_followup")
        except Exception as e:
            log_autonomy(db_fn, "open_loop", "ERROR", str(e)[:180])
    elif ok_pro:
        key = api_key_fn() if callable(api_key_fn) else ""
        try:
            res = run_proactive_checkin(db_fn, settings, api_key=key, ntfy_fn=ntfy_fn, reason="2h_proactive_pulse")
            if res.get("sent"):
                actions.append("proactive_sent")
        except Exception as e:
            log_autonomy(db_fn, "proactive", "ERROR", str(e)[:180])

    try:
        import error_log as _el
        _el.maybe_report_issue(db_fn, settings, version=version, now=now)
    except Exception:
        pass

    return {"ok": True, "state": "QUIET" if quiet else "IDLE", "somatic": somatic, "fired_reminders": fired_reminders, "actions": actions}


def autonomy_status(db_fn, settings, version="6.0.0"):
    st = get_state_all(db_fn)
    cfg = get_autonomy_config(settings)
    with db_fn() as c:
        logs = [dict(r) for r in c.execute("SELECT id, kind, decision, detail, created_at FROM autonomy_log ORDER BY id DESC LIMIT 20").fetchall()]
        diaries = [dict(r) for r in c.execute("SELECT id, day, summary, mood, created_at FROM diary_entries ORDER BY id DESC LIMIT 7").fetchall()]
    mind = memory_mind.mind_summary(db_fn)
    return {
        "version": version,
        "config": cfg,
        "quiet_now": is_quiet_hours(None, cfg["quiet_start"], cfg["quiet_end"]),
        "mind_state": st.get("mind_state") or "IDLE",
        "somatic": st.get("somatic") or {},
        "last_heartbeat_at": st.get("last_heartbeat_at"),
        "last_proactive_at": st.get("last_proactive_at"),
        "last_dream_day": st.get("last_dream_day"),
        "last_free_time_at": st.get("last_free_time_at"),
        "last_free_time_activity": st.get("last_free_time_activity"),
        "current_activity": st.get("current_activity") or "Chilling",
        "activity_busy": st.get("activity_busy") in ("1", 1, True),
        "active_goal": st.get("active_goal") or "",
        "intention": world_sim.active_intention(db_fn),
        "maybe_later": [x.get("what") for x in world_sim.list_maybe_later(db_fn)],
        "needs": needs_briefing(db_fn),
        "diaries": diaries,
        "recent_log": logs,
        "open_loops": mind["open_loops"],
        "reflections": mind["reflections"],
        "memory_stats": {
            "total": mind["memories_total"],
            "embedded": mind["memories_embedded"],
            "open_loops": mind["open_loops_count"],
            "reflections": mind["reflections_count"],
            "builder_queue_pending": mind["builder_queue_pending"],
            "traits": mind["traits_count"],
        },
    }


def start_heartbeat_daemon(db_fn, get_settings_fn, vitals_fn, containers_fn=None, api_key_fn=None, ntfy_fn=None, interval_sec=60, version="",
                           tool_runner_fn=None, tool_schemas_fn=None, tool_text_fn=None, lock_path=None):
    """Inline fallback heartbeat thread. It starts only if no other mind loop holds the shared lock.

    Gracie's own mind daemon normally holds the lock. The web server uses this only as a bridge
    during the first rollout (or if the daemon is missing), so two loops can never run on one Pi.
    """
    lock_fd = acquire_heartbeat_lock(lock_path)
    if lock_fd is None:
        try:
            log_autonomy(db_fn, "heartbeat", "SKIPPED", "another mind loop holds the heartbeat lock")
        except Exception:
            pass
        return None

    def _loop():
        try:
            time.sleep(8)
            while True:
                try:
                    run_heartbeat_tick(db_fn, get_settings_fn, vitals_fn, containers_fn=containers_fn, api_key_fn=api_key_fn,
                                       ntfy_fn=ntfy_fn, version=version, tool_runner_fn=tool_runner_fn,
                                       tool_schemas_fn=tool_schemas_fn, tool_text_fn=tool_text_fn)
                except Exception as e:
                    log_autonomy(db_fn, "heartbeat", "ERROR", str(e)[:200])
                    try:
                        import error_log as _el
                        _el.log_error(db_fn, "heartbeat", e)
                    except Exception:
                        pass
                time.sleep(interval_sec)
        finally:
            try:
                os.close(lock_fd)
            except Exception:
                pass
    th = threading.Thread(target=_loop, name="gracie-heartbeat", daemon=True)
    th.start()
    return th
