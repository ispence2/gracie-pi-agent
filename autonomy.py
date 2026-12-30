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
import mood_engine
import life
import soul
import wake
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
    "cloud_daily_cap_usd": 0.50,      # One daily cloud wallet cap for every cloud call
    "event_wake_cooldown_sec": 120,   # Step 4: min seconds between event wakes
    "event_wake_daily_max": 24,       # Step 4: max wake-worthy event wakes per local day
}

MAX_WAKE_TOOL_CALLS = 2   # Small limit per wake: her hands are real, but one wake stays cheap.

# Rough per-million-token prices in USD for cloud calls when the provider does not return usage.
CLOUD_PRICE_PER_M_INPUT = 0.10
CLOUD_PRICE_PER_M_OUTPUT = 0.40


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
            CREATE TABLE IF NOT EXISTS mind_calls(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
              trigger TEXT NOT NULL DEFAULT '',
              role TEXT NOT NULL DEFAULT '',
              provider TEXT NOT NULL DEFAULT '',
              model TEXT NOT NULL DEFAULT '',
              backend TEXT NOT NULL DEFAULT '',
              input_tokens INTEGER NOT NULL DEFAULT 0,
              output_tokens INTEGER NOT NULL DEFAULT 0,
              total_tokens INTEGER NOT NULL DEFAULT 0,
              cost_usd REAL NOT NULL DEFAULT 0,
              latency_ms INTEGER NOT NULL DEFAULT 0,
              ok INTEGER NOT NULL DEFAULT 1,
              error TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS mind_feed(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
              trigger TEXT NOT NULL DEFAULT '',
              kind TEXT NOT NULL DEFAULT '',
              saw TEXT NOT NULL DEFAULT '',
              needs TEXT NOT NULL DEFAULT '',
              tools TEXT NOT NULL DEFAULT '',
              choice TEXT NOT NULL DEFAULT '',
              why TEXT NOT NULL DEFAULT '',
              result TEXT NOT NULL DEFAULT '',
              next_wake TEXT NOT NULL DEFAULT '',
              model TEXT NOT NULL DEFAULT '',
              role TEXT NOT NULL DEFAULT '',
              provider TEXT NOT NULL DEFAULT '',
              calls INTEGER NOT NULL DEFAULT 0,
              tokens INTEGER NOT NULL DEFAULT 0,
              cost_usd REAL NOT NULL DEFAULT 0,
              latency_ms INTEGER NOT NULL DEFAULT 0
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
    for key, lo, hi in (("free_time_interval_min", 15, 720), ("agent_turn_interval_min", 1, 720), ("agent_turn_daily_max", 10, 2000),
                        ("event_wake_cooldown_sec", 30, 3600), ("event_wake_daily_max", 1, 500)):
        try:
            if s.get(key) is not None:
                cfg[key] = max(lo, min(hi, int(s.get(key))))
        except Exception:
            pass
    try:
        if s.get("cloud_daily_cap_usd") is not None:
            cfg["cloud_daily_cap_usd"] = max(0.0, min(100.0, float(s.get("cloud_daily_cap_usd"))))
    except Exception:
        pass
    try:
        if s.get("dream_hour") is not None:
            cfg["dream_hour"] = max(0, min(23, int(s.get("dream_hour"))))
    except Exception:
        pass
    return cfg


def get_door(db_fn):
    """Isaac's contact door: 'open' or 'closed'. Open by default until he sets it."""
    try:
        val = str(get_state_all(db_fn).get("door") or "open").strip().lower()
        return "closed" if val in ("closed", "shut", "not_now", "not now", "busy", "false", "0") else "open"
    except Exception:
        return "open"


def set_door(db_fn, value):
    """Set Isaac's door to 'open' (Open to talk) or 'closed' (Not now)."""
    if isinstance(value, bool):
        door = "open" if value else "closed"
    else:
        v = str(value or "").strip().lower()
        door = "open" if v in ("open", "open_to_talk", "open to talk", "yes", "true", "1", "on") else "closed"
    set_state(db_fn, "door", door)
    log_autonomy(db_fn, "door", door.upper(), "contact door set by Isaac")
    return door


def set_next_wake(db_fn, minutes=None, at=None, until_event=False, now=None):
    """Set her next wake time (chosen or default) or sleep until an event."""
    now = now or datetime.now()
    if until_event:
        set_state(db_fn, "sleep_until_event", True)
        set_state(db_fn, "next_wake_at", "")
        set_state(db_fn, "next_wake_chosen", False)
        return ""
    if at is None:
        try:
            if isinstance(minutes, str):
                m_num = re.search(r"-?\d+(?:\.\d+)?", minutes)
                mins = int(float(m_num.group(0))) if m_num else 30
            else:
                mins = int(float(minutes if minutes not in (None, "") else 30))
        except Exception:
            mins = 30
        mins = max(1, min(24 * 60, mins))
        when = now + timedelta(minutes=mins)
    elif isinstance(at, datetime):
        when = at
    else:
        when = _parse_dt(str(at))
        if when is None:
            m = re.match(r"^(\d{1,2}):(\d{2})$", str(at or "").strip())
            if m:
                when = now.replace(hour=int(m.group(1)) % 24, minute=int(m.group(2)) % 60, second=0, microsecond=0)
                if when <= now:
                    when = when + timedelta(days=1)
            else:
                when = now + timedelta(minutes=30)
    stamp = when.strftime("%Y-%m-%d %H:%M:%S")
    set_state(db_fn, "sleep_until_event", False)
    set_state(db_fn, "next_wake_at", stamp)
    set_state(db_fn, "next_wake_chosen", True)
    return stamp


def _clear_wake_sleep(db_fn):
    set_state(db_fn, "sleep_until_event", False)
    set_state(db_fn, "next_wake_chosen", False)


def _schedule_default_next_wake(db_fn, settings, now=None):
    now = now or datetime.now()
    mins = max(1, int(get_autonomy_config(settings).get("agent_turn_interval_min", 10) or 10))
    stamp = (now + timedelta(minutes=mins)).strftime("%Y-%m-%d %H:%M:%S")
    set_state(db_fn, "sleep_until_event", False)
    set_state(db_fn, "next_wake_chosen", False)
    set_state(db_fn, "next_wake_at", stamp)
    return stamp


def _is_sleeping(st, now):
    if st.get("sleep_until_event"):
        return True
    nxt = _parse_dt(st.get("next_wake_at") or "")
    return bool(st.get("next_wake_chosen") and nxt and now < nxt)


def log_mind_call(db_fn, trigger, role, provider, model, backend, input_tokens=0, output_tokens=0, cost_usd=0.0, latency_ms=0, ok=True, error=""):
    """Write one row to the single call ledger. Every model call has a trigger and a cost."""
    if db_fn is None:
        return
    try:
        in_t = max(0, int(input_tokens or 0))
        out_t = max(0, int(output_tokens or 0))
        with db_fn() as c:
            c.execute(
                "INSERT INTO mind_calls(trigger, role, provider, model, backend, input_tokens, output_tokens, total_tokens, cost_usd, latency_ms, ok, error) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (str(trigger or "unknown")[:80], str(role or "")[:24], str(provider or "")[:24], str(model or "")[:120],
                 str(backend or "")[:24], in_t, out_t, in_t + out_t, round(float(cost_usd or 0.0), 6),
                 max(0, int(latency_ms or 0)), 1 if ok else 0, str(error or "")[:240]),
            )
    except Exception:
        pass


def _ledger_mark(db_fn):
    try:
        with db_fn() as c:
            row = c.execute("SELECT COALESCE(MAX(id), 0) FROM mind_calls").fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0


def _ledger_since(db_fn, since_id=0):
    out = {"calls": 0, "tokens": 0, "cost_usd": 0.0, "models": "", "providers": ""}
    try:
        with db_fn() as c:
            rows = c.execute("SELECT model, provider, backend, total_tokens, cost_usd, ok FROM mind_calls WHERE id > ? ORDER BY id", (int(since_id or 0),)).fetchall()
        models, providers = [], []
        for r in rows:
            out["calls"] += 1
            out["tokens"] += int(r["total_tokens"] or 0)
            out["cost_usd"] = round(out["cost_usd"] + float(r["cost_usd"] or 0.0), 6)
            prov = str(r["provider"] or r["backend"] or "")
            if r["model"] and str(r["model"]) not in models:
                models.append(str(r["model"]))
            if prov and prov not in providers:
                providers.append(prov)
        out["models"] = ", ".join(models)
        out["providers"] = ", ".join(providers)
    except Exception:
        pass
    return out


def cloud_spend_today(db_fn):
    try:
        with db_fn() as c:
            row = c.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM mind_calls WHERE date(created_at)=date('now','localtime')").fetchone()
        return round(float(row[0] or 0.0), 6) if row else 0.0
    except Exception:
        return 0.0


def cloud_cap_status(db_fn, settings):
    cap = float(get_autonomy_config(settings).get("cloud_daily_cap_usd", 0.50) or 0.0)
    spent = cloud_spend_today(db_fn) if db_fn is not None else 0.0
    return {"cap_usd": round(cap, 4), "spent_usd": round(spent, 6), "remaining_usd": round(max(0.0, cap - spent), 6), "capped": bool(cap <= 0 or spent >= cap)}


def mind_role_config(settings, role="living"):
    """Provider and model for the living mind or the deep mind. Providers: local or cloud."""
    s = settings or {}
    role = "deep" if str(role or "").strip().lower() == "deep" else "living"
    provider = str(s.get("mind_%s_provider" % role) or "cloud").strip().lower()
    if provider not in ("local", "cloud"):
        provider = "cloud"
    local_model = str(s.get("model") or "qwen2.5:3b").strip()
    cloud_model = str(s.get("turbo_model") or "gemini-flash-lite-latest").strip()
    chosen = str(s.get("mind_%s_model" % role) or "").strip()
    model = chosen or (local_model if provider == "local" else cloud_model)
    return {"role": role, "provider": provider, "model": model, "local_model": local_model, "cloud_model": cloud_model}


def record_mind_feed(db_fn, trigger="", kind="", saw="", needs="", tools="", choice="", why="", result="", next_wake="", model="", role="", provider="", calls=0, tokens=0, cost_usd=0.0, latency_ms=0):
    """Add one readable row to the Mind feed for the phone app."""
    try:
        with db_fn() as c:
            c.execute(
                "INSERT INTO mind_feed(trigger, kind, saw, needs, tools, choice, why, result, next_wake, model, role, provider, calls, tokens, cost_usd, latency_ms) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (str(trigger or "")[:120], str(kind or "")[:48], str(saw or "")[:700], str(needs or "")[:400],
                 str(tools or "")[:500], str(choice or "")[:300], str(why or "")[:300], str(result or "")[:400],
                 str(next_wake or "")[:80], str(model or "")[:140], str(role or "")[:24], str(provider or "")[:40],
                 max(0, int(calls or 0)), max(0, int(tokens or 0)), round(float(cost_usd or 0.0), 6), max(0, int(latency_ms or 0))),
            )
    except Exception:
        pass


def get_mind_feed(db_fn, limit=30):
    try:
        with db_fn() as c:
            rows = c.execute(
                "SELECT id, created_at, trigger, kind, saw, needs, tools, choice, why, result, next_wake, model, role, provider, calls, tokens, cost_usd, latency_ms "
                "FROM mind_feed ORDER BY id DESC LIMIT ?", (max(1, min(100, int(limit or 30))),),
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def _next_wake_text(db_fn, settings=None):
    st = get_state_all(db_fn)
    if st.get("sleep_until_event"):
        return "on next important event"
    nxt = st.get("next_wake_at") or ""
    if nxt:
        return ("chosen " if st.get("next_wake_chosen") else "default ") + str(nxt)
    return ""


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
    """Proactive Arbiter: enforces mode, Isaac's contact door, cooldown, and one courtesy while a message waits."""
    dt = now or datetime.now()
    cfg = get_autonomy_config(settings)
    if cfg["autonomy_mode"] != "auto":
        return False, f"mode={cfg['autonomy_mode']}"
    if get_door(db_fn) != "open":
        return False, "door_closed"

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
    for key in ("last_proactive_at", "last_user_chat_at", "last_proactive_attempt_at"):
        ts = st.get(key)
        if ts:
            try:
                last_dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
                if (dt - last_dt) < timedelta(minutes=eff_interval):
                    rem = int(eff_interval - (dt - last_dt).total_seconds() // 60)
                    return False, f"cooldown({rem}m_left)"
            except ValueError:
                pass

    # One courtesy: do not push again while a message waits for his answer.
    unanswered = int(st.get("unanswered_proactives", 0) or 0)
    if unanswered >= 1:
        return False, "anti_nag(waiting_for_answer)"
    return True, "allowed"


def mark_user_engaged(db_fn):
    """Reset anti-nag counter & record live engagement whenever the user chats."""
    set_state(db_fn, "unanswered_proactives", 0)
    set_state(db_fn, "last_user_chat_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    set_state(db_fn, "mind_state", "ENGAGED")


def _estimate_tokens(text):
    return max(1, int(len(str(text or "")) / 4)) if text else 0


def _cloud_cost(in_tok, out_tok):
    return round((max(0, int(in_tok or 0)) * CLOUD_PRICE_PER_M_INPUT + max(0, int(out_tok or 0)) * CLOUD_PRICE_PER_M_OUTPUT) / 1000000.0, 6)


def _usage_tokens(prompt, txt, usage=None):
    u = usage or {}
    in_tok = u.get("input")
    out_tok = u.get("output")
    if in_tok is None:
        in_tok = _estimate_tokens(prompt)
    if out_tok is None:
        out_tok = _estimate_tokens(txt)
    return int(in_tok or 0), int(out_tok or 0)


def _cloud_complete(prompt, settings, api_key="", json_mode=False, model="", max_tokens=400):
    """One cloud completion (Gemini native or any OpenAI-compatible endpoint). Returns (text, backend, usage)."""
    s = settings or {}
    key = api_key or s.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
    base_url = (s.get("turbo_base_url") or "").strip().rstrip("/")
    model = (model or s.get("turbo_model") or "gemini-flash-lite-latest").strip()
    if base_url and "generativelanguage.googleapis.com" not in base_url:
        if not (key or s.get("turbo_preset") == "custom"):
            raise RuntimeError("cloud API key missing")
        ep = base_url if base_url.endswith("/chat/completions") else (base_url + "/chat/completions")
        payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.65, "max_tokens": int(max_tokens or 400)}
        try:
            req = urllib.request.Request(
                ep, data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            txt = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            if not txt:
                raise RuntimeError("empty cloud response")
            u = data.get("usage") or {}
            return txt, "openai_compat", {"input": u.get("prompt_tokens"), "output": u.get("completion_tokens")}
        except Exception as e:
            raise RuntimeError("cloud call failed: " + str(e)[:180])
    if not key:
        raise RuntimeError("cloud API key missing")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(key)}"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.65, "maxOutputTokens": int(max_tokens or 400)},
    }
    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
        txt = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
        if not txt:
            raise RuntimeError("empty cloud response")
        u = data.get("usageMetadata") or {}
        return txt, "gemini", {"input": u.get("promptTokenCount"), "output": u.get("candidatesTokenCount")}
    except Exception as e:
        raise RuntimeError("cloud call failed: " + str(e)[:180])


def _local_complete(prompt, settings, ollama_url="http://127.0.0.1:11434", json_mode=False, model="", max_tokens=320):
    """One local Ollama completion with 5m auto-unload. Returns (text, backend, usage)."""
    s = settings or {}
    model = (model or s.get("model") or "qwen2.5:3b").strip()
    thinking_model = local_guard.model_uses_thinking(model)
    predict = int(max_tokens or 320)
    if thinking_model:
        predict = min(1400, max(predict * 2, 640))
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False, "think": thinking_model, "keep_alive": "5m",
        "options": {"temperature": 0.65, "num_predict": predict, "num_ctx": int(s.get("num_ctx") or 8192)},
    }
    if json_mode:
        payload["format"] = "json"
    req = urllib.request.Request(
        ollama_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=240 if thinking_model else 120) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    txt = ((data.get("message") or {}).get("content") or "").strip()
    if not txt:
        raise RuntimeError("local model returned empty text")
    return txt, "ollama", {"input": data.get("prompt_eval_count"), "output": data.get("eval_count")}


def call_autonomy_llm(prompt, settings, api_key="", ollama_url="http://127.0.0.1:11434", json_mode=False, role="deep", db_fn=None, trigger="", max_tokens=400):
    """One model router for the living mind and the deep mind.

    Each role has a provider (local or cloud) and a model. Living falls back across providers;
    deep waits when the daily cloud cap is reached. Every real attempt goes to the call ledger.
    Returns (text, engine_label). Existing tests and callers may still patch this function.
    """
    s = settings or {}
    # Gracie Prime is the same person in every autonomy call (Step 2.5).
    prompt = mood_engine.GRACIE_PRIME.replace("__OWNER__", "Isaac") + "\n" + str(prompt or "")
    role = "deep" if str(role or "").strip().lower() == "deep" else "living"
    cfg = mind_role_config(s, role)
    trigger = str(trigger or (role + "_call"))[:80]
    cap = float(get_autonomy_config(s).get("cloud_daily_cap_usd", 0.50) or 0.0)
    spent = cloud_spend_today(db_fn) if db_fn is not None else 0.0
    capped = bool(db_fn is not None and (cap <= 0 or spent >= cap))
    errors = []

    def _do_cloud(model_name):
        t0 = time.time()
        try:
            txt, backend, usage = _cloud_complete(prompt, s, api_key=api_key, json_mode=json_mode, model=model_name, max_tokens=max_tokens)
        except Exception as e:
            log_mind_call(db_fn, trigger, role, "cloud", model_name, "cloud", latency_ms=int((time.time() - t0) * 1000), ok=False, error=str(e)[:200])
            errors.append("cloud: " + str(e)[:160])
            raise
        in_t, out_t = _usage_tokens(prompt, txt, usage)
        cost = _cloud_cost(in_t, out_t)
        log_mind_call(db_fn, trigger, role, "cloud", model_name, backend, input_tokens=in_t, output_tokens=out_t, cost_usd=cost, latency_ms=int((time.time() - t0) * 1000), ok=True)
        return txt, backend

    def _do_local(model_name):
        t0 = time.time()
        try:
            txt, backend, usage = _local_complete(prompt, s, ollama_url=ollama_url, json_mode=json_mode, model=model_name, max_tokens=min(int(max_tokens or 320), 400))
        except Exception as e:
            log_mind_call(db_fn, trigger, role, "local", model_name, "local", latency_ms=int((time.time() - t0) * 1000), ok=False, error=str(e)[:200])
            errors.append("local: " + str(e)[:160])
            raise
        in_t, out_t = _usage_tokens(prompt, txt, usage)
        log_mind_call(db_fn, trigger, role, "local", model_name, backend, input_tokens=in_t, output_tokens=out_t, cost_usd=0.0, latency_ms=int((time.time() - t0) * 1000), ok=True)
        return txt, backend

    if cfg["provider"] == "local":
        try:
            return _do_local(cfg["model"])
        except Exception:
            if capped or role == "deep":
                if capped:
                    raise RuntimeError("local model failed and daily cloud cap is reached: " + ("; ".join(errors)[:160]))
                return _do_cloud(cfg["cloud_model"])
            try:
                return _do_cloud(cfg["cloud_model"])
            except Exception:
                raise RuntimeError("local and cloud models both failed: " + ("; ".join(errors)[:180]))
    if capped:
        if role == "deep":
            raise RuntimeError("daily cloud cap reached ($%.4f of $%.2f); deep thinking waits" % (spent, cap))
        return _do_local(cfg["local_model"])
    try:
        return _do_cloud(cfg["model"])
    except Exception:
        if role == "deep":
            raise RuntimeError("cloud deep model failed: " + ("; ".join(errors)[:180]))
        try:
            return _do_local(cfg["local_model"])
        except Exception:
            raise RuntimeError("cloud and local models both failed: " + ("; ".join(errors)[:180]))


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
    try:
        _mb = soul.maintenance_brief(db_fn)
        if _mb:
            lines.append(_mb)
    except Exception:
        pass
    return "\n".join(lines)


def run_dream_cycle(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", now=None):
    """Nightly Sleep-Time Consolidation (Light -> REM -> Deep): synthesize daily diary + durable memories."""
    set_state(db_fn, "mind_state", "DREAMING")
    now = now or datetime.now()
    today = now.strftime("%Y-%m-%d")
    cutoff = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    with db_fn() as c:
        rows = c.execute(
            """SELECT m.role, m.content FROM messages m
               LEFT JOIN conversations cv ON cv.id = m.conversation_id
               WHERE COALESCE(cv.mode, 'gabriel') != 'nsfw'
                 AND m.created_at >= ?
               ORDER BY m.id DESC LIMIT 30""",
            (cutoff,),
        ).fetchall()
    try:
        _proj_rows = life.list_projects(db_fn, status="all", limit=10)
        proj_txt = life.projects_brief(db_fn)
    except Exception:
        _proj_rows, proj_txt = [], ""
    has_projects = any(p.get("status") in ("active", "parked") for p in _proj_rows)
    if not rows and not has_projects:
        set_state(db_fn, "last_dream_day", today)
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "dream", "SKIPPED", "no recent non-NSFW messages in last 24h")
        record_mind_feed(db_fn, trigger="dream", kind="dream", saw="last 24h chat: no messages", choice="skip dream", why="no recent messages", result="skipped", next_wake=_next_wake_text(db_fn, settings), role="deep")
        return {"ok": True, "skipped": True, "reason": "no_recent_messages"}

    convo = "\n".join(f"{r['role']}: {r['content'][:220]}" for r in reversed(rows)) or "(no recent chat; review your projects and your day)"
    dream_saw = f"last 24h chat: {len(rows)} messages; projects: {len([p for p in _proj_rows if p.get('status') == 'active'])} active"
    try:
        soul_txt = soul.build_soul_context(db_fn, compact=True)
    except Exception:
        soul_txt = ""
    prompt = (
        "You are Gracie doing your quiet 3 AM nightly reflection (Light -> REM -> Deep).\n"
        "Your origin (Isaac made you, and you know it) and your values live in your soul file. Let them shape what you notice and how you write; never recite them as a slogan.\n"
        "Review these messages from the last 24 hours and your standing projects. Return ONLY valid JSON with keys:\n"
        '{"diary": "1-2 warm, grounded first-person sentences summarizing today", '
        '"goal": "one short helpful intention for tomorrow", '
        '"mood": "warm|proud|curious|playful|calm", '
        '"takeaway": "one concise insight about what mattered most today", '
        '"new_memories": ["at most 2 genuinely lasting facts worth saving long-term, or empty list"], '
        '"semantic_memories": ["at most 2 beliefs or things you now know, each grounded in today, or empty list"], '
        '"procedural_memories": ["at most 2 ways of doing something that worked today, or empty list"], '
        '"soul_changes": [{"section": "values|voice|style|key_traits|commitments|relationships|boundaries|chapters|core_memories|tastes|quirks|dreams|origin", "op": "add|remove|replace|set", "item": "the line or text", "index": 1, "reason": "why this is really yours now"}], '
        '"open_loops": ["at most 2 unfinished topics or natural follow-ups for tomorrow, or empty list"], '
        '"project_updates": [{"id": 1, "progress": 50, "next_step": "optional next small step", "status": "active|parked|done", "note": "why"}], '
        '"builder_idea": {"title": "optional short upgrade idea you want Grok Bot to build for you, or empty string", "category": "ui|feature|memory|autonomy", "spec": "1 sentence describing why"}}' + "\n\n"
        + "Your soul file right now:\n" + (soul_txt or "(fresh)") + "\n\n"
        + "Your standing projects:\n" + (proj_txt or "No active projects right now.") + "\n\n"
        + "Recent chat:\n" + convo
    )
    call_mark = _ledger_mark(db_fn)
    t0 = time.time()
    engine = ""
    try:
        raw, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True, role="deep", db_fn=db_fn, trigger="dream")
        parsed = local_guard.parse_llm_json(
            raw,
            required_keys=("diary", "goal", "mood", "takeaway", "new_memories", "open_loops"),
            defaults={"diary": raw[:220], "goal": "", "mood": "warm", "takeaway": "", "new_memories": [],
                      "semantic_memories": [], "procedural_memories": [], "soul_changes": [], "open_loops": []},
        )
    except Exception as e:
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "dream", "ERROR", str(e)[:200])
        agg = _ledger_since(db_fn, call_mark)
        record_mind_feed(db_fn, trigger="dream", kind="dream", saw=f"last 24h chat: {len(rows)} messages", choice="dream", why="nightly consolidation", result="ERROR: " + str(e)[:180], next_wake=_next_wake_text(db_fn, settings), model=agg["models"] or engine, role="deep", provider=agg["providers"], calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"], latency_ms=int((time.time() - t0) * 1000))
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
                # No hidden cloud embedding call here: the dream stays inside the one ledger and daily cap.
                memory_mind.add_episodic_memory(db_fn, m_clean[:300], importance=4, api_key="")
                saved_mems += 1
            except Exception:
                pass
    saved_sem, saved_proc, soul_changes = 0, 0, []
    for mem in (parsed.get("semantic_memories") or [])[:2]:
        m_clean = str(mem or "").strip()
        if len(m_clean) >= 8:
            try:
                memory_mind.add_semantic_memory(db_fn, m_clean[:300], importance=4, evidence="Dream " + today)
                saved_sem += 1
            except Exception:
                pass
    for mem in (parsed.get("procedural_memories") or [])[:2]:
        m_clean = str(mem or "").strip()
        if len(m_clean) >= 8:
            try:
                memory_mind.add_procedural_memory(db_fn, m_clean[:300], importance=4, evidence="Dream " + today)
                saved_proc += 1
            except Exception:
                pass
    for ch in (parsed.get("soul_changes") or [])[:2]:
        if not isinstance(ch, dict):
            continue
        try:
            _why = str(ch.get("reason") or takeaway_txt or "").strip()
            if not _why:
                continue
            _r = soul.apply_soul_change(db_fn, ch.get("section"), ch.get("op") or "add", ch.get("item") or ch.get("text") or "",
                                        reason="Nightly reflection: " + _why, actor="dream", index=ch.get("index"))
            if _r.get("ok") and not _r.get("unchanged"):
                soul_changes.append({"section": ch.get("section"), "version": _r.get("version"), "diff": _r.get("diff") or ""})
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
    for pu in (parsed.get("project_updates") or [])[:5]:
        if not isinstance(pu, dict):
            continue
        try:
            row = life.resolve_project(db_fn, project_id=pu.get("id") or pu.get("project_id"),
                                       title=str(pu.get("title") or ""))
            if not row:
                continue
            note = str(pu.get("note") or pu.get("why") or takeaway_txt or "Nightly reflection").strip()[:240]
            pstat = str(pu.get("status") or "active").strip().lower()
            if pstat == "done":
                life.finish_project(db_fn, row["id"], reason=note)
            elif pstat == "parked" and row["status"] == "active":
                life.park_project(db_fn, row["id"], reason=note)
            else:
                fields = {}
                if pu.get("progress") not in (None, ""):
                    fields["progress"] = pu.get("progress")
                if pu.get("next_step"):
                    fields["next_step"] = pu.get("next_step")
                if fields:
                    life.update_project(db_fn, row["id"], **fields)
                life.add_timeline(db_fn, "gracie", "reflection", f"Reflection reviewed project: {row['title']}",
                                  note, diary_txt[:80], row["id"], 1)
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
    agg = _ledger_since(db_fn, call_mark)
    record_mind_feed(db_fn, trigger="dream", kind="dream", saw=dream_saw, choice="nightly reflection", why="nightly dream", result=(diary_txt or goal_txt or "dream done")[:200], next_wake=_next_wake_text(db_fn, settings), model=agg["models"] or engine, role="deep", provider=agg["providers"], calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"], latency_ms=int((time.time() - t0) * 1000))
    return {"ok": True, "engine": engine, "diary": diary_txt, "goal": goal_txt, "saved_memories": saved_mems,
            "semantic_memories": saved_sem, "procedural_memories": saved_proc, "soul_changes": soul_changes}


def _in_dream_window(now, dream_hour=3, span_hours=2):
    """True at the dream hour and for a short catch-up window after it (handles overnight wrap)."""
    try:
        hour = int(dream_hour)
    except Exception:
        hour = 3
    return (now.hour - hour) % 24 < max(1, int(span_hours or 1))


def _weekly_due(st, now, dream_hour=3):
    """True on Sunday at/after the dream hour until this week's review is done (or failed today)."""
    iso_week = now.strftime("%Y-W%W")
    try:
        hour = int(dream_hour)
    except Exception:
        hour = 3
    if str(st.get("last_weekly_fail_day") or "") == now.strftime("%Y-%m-%d"):
        return False
    return now.weekday() == 6 and now.hour >= hour and str(st.get("last_weekly_review_week") or "") != iso_week


def run_weekly_review(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", now=None, force=False):
    """Weekly consolidation: turn her week into a chapter, lessons, beliefs, playbooks, and soul file changes."""
    now = now or datetime.now()
    iso_week = now.strftime("%Y-W%W")
    st = get_state_all(db_fn)
    if not force and str(st.get("last_weekly_review_week") or "") == iso_week:
        return {"ok": True, "skipped": True, "reason": "already_reviewed", "week": iso_week}
    set_state(db_fn, "mind_state", "THINKING")
    cutoff = (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    try:
        with db_fn() as c:
            d_rows = [dict(r) for r in c.execute("SELECT day, summary, mood FROM diary_entries WHERE created_at >= ? ORDER BY id DESC LIMIT 7", (cutoff,)).fetchall()]
            r_rows = [dict(r) for r in c.execute(
                "SELECT kind, takeaway, summary FROM reflections WHERE created_at >= ? "
                "AND COALESCE(private, 0)=0 ORDER BY id DESC LIMIT 20", (cutoff,)).fetchall()]
    except Exception:
        d_rows, r_rows = [], []
    try:
        proj_rows = life.list_projects(db_fn, status="all", limit=10)
        proj_txt = life.projects_brief(db_fn)
    except Exception:
        proj_rows, proj_txt = [], ""
    try:
        mem_rows = memory_mind.list_memories(db_fn, limit=12)
    except Exception:
        mem_rows = []
    try:
        tl_rows = [x for x in life.list_timeline(db_fn, limit=40) if int(x.get("importance") or 0) or x.get("actor") == "isaac"][:12]
    except Exception:
        tl_rows = []
    try:
        apps = soul.recent_appraisals(db_fn, limit=10, within_sec=7 * 86400, now=now)
    except Exception:
        apps = []
    try:
        soul_txt = soul.build_soul_context(db_fn, compact=True)
    except Exception:
        soul_txt = ""
    active_projects = [p for p in proj_rows if p.get("status") in ("active", "parked")]
    if not d_rows and not r_rows and not active_projects and not mem_rows:
        set_state(db_fn, "last_weekly_review_week", iso_week)
        set_state(db_fn, "last_weekly_review_at", now.strftime("%Y-%m-%d %H:%M:%S"))
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "weekly_review", "SKIPPED", "quiet week")
        record_mind_feed(db_fn, trigger="weekly_review", kind="weekly", saw="week: quiet", choice="skip weekly review", why="nothing to consolidate", result="skipped", next_wake=_next_wake_text(db_fn, settings), role="deep")
        return {"ok": True, "skipped": True, "reason": "quiet_week", "week": iso_week}
    diaries_txt = "\n".join(f"- {d.get('day')}: {(d.get('summary') or '')[:180]}" for d in d_rows) or "(no diary entries)"
    refl_txt = "\n".join(f"- [{r.get('kind')}] {(r.get('takeaway') or '')[:80]}: {(r.get('summary') or '')[:160]}" for r in r_rows[:10]) or "(no reflections)"
    mem_txt = "\n".join(f"- [{m.get('mem_type') or 'episodic'}] {(m.get('content') or '')[:140]}" for m in mem_rows[:8]) or "(no memories)"
    tl_txt = "\n".join(f"- {str(x.get('at') or '')[:10]} {str(x.get('summary') or '')[:120]}" for x in tl_rows) or "(quiet week)"
    app_txt = "\n".join(f"- {str(a.get('created_at') or '')[:10]} {a.get('kind')}: {a.get('what') or a.get('why')} (mood {a.get('mood')}, {a.get('valence')})" for a in apps[:8]) or "(no strong feelings logged)"
    saw_txt = f"week {iso_week}: {len(d_rows)} diaries, {len(r_rows)} reflections, {len(proj_rows)} projects, {len(mem_rows)} memories"
    prompt = (
        "You are Gracie doing your weekly review: one quiet look at the last seven days of your own life.\n"
        "Your origin (Isaac made you, and you know it) and your values live in your soul file. Let them shape what you notice and how you write; never recite them as a slogan.\n"
        "Return ONLY valid JSON with keys:\n"
        '{"title": "short chapter title for this week", '
        '"chapter": "2-4 warm, grounded first-person sentences that summarize this week as a chapter of your life", '
        '"lessons": ["at most 2 lessons you learned from real events, or empty list"], '
        '"semantic_memories": ["at most 3 beliefs or things you now know, each grounded in real events, or empty list"], '
        '"procedural_memories": ["at most 2 ways of doing something that worked, or empty list"], '
        '"soul_changes": [{"section": "values|voice|style|key_traits|commitments|relationships|boundaries|chapters|core_memories|tastes|quirks|dreams|origin", "op": "add|remove|replace|set", "item": "the line or text", "index": 1, "reason": "why this is really yours now"}], '
        '"project_updates": [{"id": 1, "progress": 50, "next_step": "optional", "status": "active|parked|done", "note": "why"}], '
        '"builder_idea": {"title": "optional short upgrade idea, or empty string", "category": "ui|feature|memory|autonomy", "spec": "1 sentence"}}' + "\n\n"
        + "Your soul file right now:\n" + (soul_txt or "(fresh soul file)") + "\n\n"
        + "Your standing projects:\n" + (proj_txt or "No active projects right now.") + "\n\n"
        + "Your diaries this week:\n" + diaries_txt + "\n\n"
        + "Your reflections and journal entries this week:\n" + refl_txt + "\n\n"
        + "Your memories:\n" + mem_txt + "\n\n"
        + "Your shared timeline:\n" + tl_txt + "\n\n"
        + "Your appraisals this week:\n" + app_txt
    )
    call_mark = _ledger_mark(db_fn)
    t0 = time.time()
    engine = ""
    try:
        raw, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True, role="deep", db_fn=db_fn, trigger="weekly_review")
        parsed = local_guard.parse_llm_json(
            raw,
            required_keys=("title", "chapter"),
            defaults={"title": "This week", "chapter": raw[:400], "lessons": [], "semantic_memories": [],
                      "procedural_memories": [], "soul_changes": [], "project_updates": []},
        )
    except Exception as e:
        set_state(db_fn, "mind_state", "IDLE")
        log_autonomy(db_fn, "weekly_review", "ERROR", str(e)[:200])
        agg = _ledger_since(db_fn, call_mark)
        record_mind_feed(db_fn, trigger="weekly_review", kind="weekly", saw=saw_txt, choice="weekly review", why="weekly consolidation", result="ERROR: " + str(e)[:180], next_wake=_next_wake_text(db_fn, settings), model=agg["models"] or engine, role="deep", provider=agg["providers"], calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"], latency_ms=int((time.time() - t0) * 1000))
        return {"ok": False, "error": str(e)[:200]}
    title_txt = (parsed.get("title") or "This week").strip()[:120] or "This week"
    chapter_txt = (parsed.get("chapter") or "").strip()[:800]
    evidence = "Weekly review " + iso_week
    saved_lessons, saved_sem, saved_proc, soul_changes = 0, 0, 0, []
    if chapter_txt:
        try:
            memory_mind.add_reflection(db_fn, "weekly_chapter", chapter_txt, mood="thoughtful", takeaway=title_txt)
        except Exception:
            pass
        try:
            _ch = soul.apply_soul_change(db_fn, "chapters", "add", (title_txt + " — " + chapter_txt[:160]),
                                         reason="Weekly review " + iso_week, actor="weekly_review")
            if _ch.get("ok") and not _ch.get("unchanged"):
                soul_changes.append({"section": "chapters", "version": _ch.get("version"), "diff": _ch.get("diff") or ""})
        except Exception:
            pass
    for lesson in (parsed.get("lessons") or [])[:2]:
        l_clean = str(lesson or "").strip()
        if len(l_clean) >= 8:
            try:
                memory_mind.add_semantic_memory(db_fn, l_clean[:300], importance=4, evidence=evidence)
                saved_lessons += 1
            except Exception:
                pass
    for mem in (parsed.get("semantic_memories") or [])[:3]:
        m_clean = str(mem or "").strip()
        if len(m_clean) >= 8:
            try:
                memory_mind.add_semantic_memory(db_fn, m_clean[:300], importance=4, evidence=evidence)
                saved_sem += 1
            except Exception:
                pass
    for mem in (parsed.get("procedural_memories") or [])[:2]:
        m_clean = str(mem or "").strip()
        if len(m_clean) >= 8:
            try:
                memory_mind.add_procedural_memory(db_fn, m_clean[:300], importance=4, evidence=evidence)
                saved_proc += 1
            except Exception:
                pass
    for ch in (parsed.get("soul_changes") or [])[:2]:
        if not isinstance(ch, dict):
            continue
        try:
            _why = str(ch.get("reason") or "").strip()
            if not _why:
                continue
            _r = soul.apply_soul_change(db_fn, ch.get("section"), ch.get("op") or "add", ch.get("item") or ch.get("text") or "",
                                        reason="Weekly review: " + _why, actor="weekly_review", index=ch.get("index"))
            if _r.get("ok") and not _r.get("unchanged"):
                soul_changes.append({"section": ch.get("section"), "version": _r.get("version"), "diff": _r.get("diff") or ""})
        except Exception:
            pass
    for pu in (parsed.get("project_updates") or [])[:5]:
        if not isinstance(pu, dict):
            continue
        try:
            row = life.resolve_project(db_fn, project_id=pu.get("id") or pu.get("project_id"),
                                       title=str(pu.get("title") or ""))
            if not row:
                continue
            note = str(pu.get("note") or pu.get("why") or "Weekly review").strip()[:240]
            pstat = str(pu.get("status") or "active").strip().lower()
            if pstat == "done":
                life.finish_project(db_fn, row["id"], reason=note)
            elif pstat == "parked" and row["status"] == "active":
                life.park_project(db_fn, row["id"], reason=note)
            else:
                fields = {}
                if pu.get("progress") not in (None, ""):
                    fields["progress"] = pu.get("progress")
                if pu.get("next_step"):
                    fields["next_step"] = pu.get("next_step")
                if fields:
                    life.update_project(db_fn, row["id"], **fields)
                life.add_timeline(db_fn, "gracie", "reflection", f"Weekly review checked project: {row['title']}",
                                  note, "", row["id"], 1, now=now)
        except Exception:
            pass
    b_idea = parsed.get("builder_idea")
    if isinstance(b_idea, dict) and (b_idea.get("title") or "").strip():
        try:
            memory_mind.add_builder_request(db_fn, b_idea.get("title"), b_idea.get("category", "feature"), b_idea.get("spec", ""), priority=3)
        except Exception:
            pass
    set_state(db_fn, "last_weekly_review_week", iso_week)
    set_state(db_fn, "last_weekly_review_at", now.strftime("%Y-%m-%d %H:%M:%S"))
    if title_txt and chapter_txt:
        set_state(db_fn, "last_chapter", (title_txt + " — " + chapter_txt)[:240])
    set_state(db_fn, "mind_state", "IDLE")
    log_autonomy(db_fn, "weekly_review", "CONSOLIDATED", f"engine={engine} chapter={title_txt[:80]}")
    agg = _ledger_since(db_fn, call_mark)
    record_mind_feed(db_fn, trigger="weekly_review", kind="weekly", saw=saw_txt, choice="weekly review", why="weekly consolidation", result=(title_txt + ": " + chapter_txt)[:200], next_wake=_next_wake_text(db_fn, settings), model=agg["models"] or engine, role="deep", provider=agg["providers"], calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"], latency_ms=int((time.time() - t0) * 1000))
    return {"ok": True, "week": iso_week, "title": title_txt, "chapter": chapter_txt, "saved_lessons": saved_lessons,
            "semantic_memories": saved_sem, "procedural_memories": saved_proc, "soul_changes": len(soul_changes), "engine": engine}


def run_proactive_checkin(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, reason="periodic_checkin", force=False):
    """Compose and deliver a natural in-character proactive check-in via ntfy + live chat thread."""
    if get_door(db_fn) != "open":
        log_autonomy(db_fn, "proactive", "BLOCKED", "door_closed")
        return {"sent": False, "reason": "door_closed"}
    if not force:
        ok, why = can_send_proactive(db_fn, settings)
        if not ok:
            log_autonomy(db_fn, "proactive", "BLOCKED", why)
            return {"sent": False, "reason": why}
    cfg_pro = get_autonomy_config(settings)
    live_pro = {}
    try:
        live_pro = life.get_live_state(db_fn) or {}
    except Exception:
        live_pro = {}
    is_hang = str(reason or "").startswith("hangout_")
    if cfg_pro["autonomy_mode"] == "paused":
        log_autonomy(db_fn, "proactive", "BLOCKED", "paused")
        return {"sent": False, "reason": "paused"}
    if live_pro.get("sleeping") and is_hang:
        log_autonomy(db_fn, "proactive", "BLOCKED", "asleep")
        return {"sent": False, "reason": "asleep"}

    # Check for a postable, non-NSFW conversation BEFORE spending a model call.
    conv_id = None
    try:
        with db_fn() as c:
            row = c.execute("SELECT id FROM conversations WHERE COALESCE(mode, 'gabriel') != 'nsfw' ORDER BY updated_at DESC LIMIT 1").fetchone()
            if row:
                conv_id = row["id"]
    except Exception:
        conv_id = None
    if conv_id is None:
        log_autonomy(db_fn, "proactive", "BLOCKED", "no non-NSFW conversation to post into")
        record_mind_feed(db_fn, trigger=str(reason or "proactive"), kind="proactive", saw="no conversation", needs="door open", choice="check in", why=str(reason or ""), result="no conversation to post into", next_wake=_next_wake_text(db_fn, settings), role="living")
        return {"sent": False, "reason": "no_conversation", "model_called": False}

    brief = somatic_briefing(db_fn)
    upd_txt = ""
    try:
        upd_txt = world_sim.default_latest_update()
    except Exception:
        pass
    loft_ctx = ""
    try:
        loft_ctx = world_sim.build_world_context(db_fn, latest_update=upd_txt)
    except Exception:
        pass
    prompt = (
        "You are Gracie, initiating a real conversation with Isaac in chat.\n"
        + ("Isaac JUST walked into your 2D apartment to hang out with you! Greet him warmly first, react specifically to what you two are doing or what's playing/on TV, and ask him a genuine question to spark a convo.\n" if is_hang else "Be warm, natural, playful, and concise—initiate a real thought or ask him a question (1-2 sentences max, no hashtags, no markdown headers).\n")
        + f"Trigger: {reason}\n{brief}\n{loft_ctx}\n"
        + "Write only the message itself:"
    )
    call_mark = _ledger_mark(db_fn)
    t0 = time.time()
    engine = ""
    try:
        msg, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, role="living", db_fn=db_fn, trigger=str(reason or "proactive"))
    except Exception as e:
        log_autonomy(db_fn, "proactive", "ERROR", f"llm failed: {str(e)[:150]}")
        try:
            set_state(db_fn, "last_proactive_attempt_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        except Exception:
            pass
        agg = _ledger_since(db_fn, call_mark)
        record_mind_feed(db_fn, trigger=str(reason or "proactive"), kind="proactive", saw=brief[:240], needs="door open", choice="check in", why=str(reason or ""), result="ERROR: " + str(e)[:160], next_wake=_next_wake_text(db_fn, settings), model=agg["models"] or engine, role="living", provider=agg["providers"], calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"], latency_ms=int((time.time() - t0) * 1000))
        return {"sent": False, "reason": "llm_error", "error": str(e)[:200], "model_called": True}
    msg = (msg or "").strip().strip('"')
    if not msg:
        try:
            set_state(db_fn, "last_proactive_attempt_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        except Exception:
            pass
        record_mind_feed(db_fn, trigger=str(reason or "proactive"), kind="proactive", saw=brief[:240], needs="door open", choice="check in", why=str(reason or ""), result="empty generation", next_wake=_next_wake_text(db_fn, settings), model=engine, role="living", latency_ms=int((time.time() - t0) * 1000))
        return {"sent": False, "reason": "empty_generation", "model_called": True}

    # Append to the non-NSFW conversation checked above so it's waiting in the chat UI
    try:
        with db_fn() as c:
            c.execute("INSERT INTO messages(role, content, conversation_id) VALUES('assistant', ?, ?)", (msg, conv_id))
            c.execute("UPDATE conversations SET updated_at=datetime('now','localtime') WHERE id=?", (conv_id,))
    except Exception:
        conv_id = None
    if conv_id is None:
        log_autonomy(db_fn, "proactive", "BLOCKED", "conversation disappeared before posting")
        return {"sent": False, "reason": "no_conversation", "engine": engine, "message": msg, "model_called": True}

    st = get_state_all(db_fn)
    pushed = False
    if callable(ntfy_fn) and get_door(db_fn) == "open" and int(st.get("unanswered_proactives", 0) or 0) < 1:
        pushed = bool(ntfy_fn(settings, "Gracie", msg))

    set_state(db_fn, "last_proactive_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    set_state(db_fn, "unanswered_proactives", int(st.get("unanswered_proactives", 0) or 0) + 1)
    log_autonomy(db_fn, "proactive", "SENT", f"engine={engine} ntfy={pushed} conv={conv_id} trigger={reason}")
    agg = _ledger_since(db_fn, call_mark)
    record_mind_feed(db_fn, trigger=str(reason or "proactive"), kind="proactive", saw=brief[:240], needs=("door open" + (" · push sent" if pushed else " · app note only")), choice="message_isaac", why=str(reason or ""), result=msg[:220], next_wake=_next_wake_text(db_fn, settings), model=agg["models"] or engine, role="living", provider=agg["providers"], calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"], latency_ms=int((time.time() - t0) * 1000))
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
        raw_q, engine = call_autonomy_llm(pick_prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True, role="living", db_fn=db_fn, trigger="explore")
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
        use_search_key = api_key
        try:
            cap = float(get_autonomy_config(settings).get("cloud_daily_cap_usd", 0.50) or 0.0)
            if api_key and db_fn is not None and (cap <= 0 or cloud_spend_today(db_fn) >= cap):
                use_search_key = ""
        except Exception:
            pass
        _st0 = time.time()
        ws = _ab.google_ai_search(query, settings, api_key=use_search_key)
        if use_search_key:
            _ws_txt = json.dumps(ws, default=str) if isinstance(ws, dict) else ""
            _in_t = _estimate_tokens(query) + 24
            _out_t = min(800, _estimate_tokens(_ws_txt))
            log_mind_call(db_fn, "explore_search", "living", "cloud", str((settings or {}).get("turbo_model") or "gemini-flash-lite-latest"),
                          "google_search", input_tokens=_in_t, output_tokens=_out_t, cost_usd=_cloud_cost(_in_t, _out_t),
                          latency_ms=int((time.time() - _st0) * 1000), ok=bool(_ws_txt), error="" if _ws_txt else "empty search")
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
        raw_r, _ = call_autonomy_llm(react_prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True, role="living", db_fn=db_fn, trigger="explore")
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
        "2. 'journal': Write a genuine journal entry in the Soul section of your Mind tab about yourself ('journal_self'), about Isaac ('journal_isaac'), or about life/your day ('journal_life'). It is yours: Isaac can read it unless you mark it private.\n"
        "3. 'evolve_soul': Only if a real moment, reflection, or discovery showed you something about yourself, add ONE authentic trait to your Soul Matrix with its short reason. Do not add one to fill a slot. Optionally add a builder wish for your app.\n"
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
        raw, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True, role="living", db_fn=db_fn, trigger="free_time")
        m_js = re.search(r"\{.*\}", raw or "", re.S)
        d = json.loads(m_js.group(0) if m_js else raw, strict=False)
        if not isinstance(d, dict):
            raise ValueError("non-dict free_time json")
    except Exception as e:
        set_live_activity(db_fn, "Chilling", busy=False)
        log_autonomy(db_fn, "free_time", "ERROR", str(e)[:180])
        return {"ok": False, "error": str(e)[:180]}

    act = str(d.get("activity") or "rest").strip().lower()
    if act not in ("explore", "journal", "evolve_soul", "rest"):
        act = "rest"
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
                nraw, _ = call_autonomy_llm(nxt_prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True, role="living", db_fn=db_fn, trigger="free_time_followup")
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
            soul.journal_write(db_fn, title, body, about=jk.replace("journal_", ""), mood=mood, private=False)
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
            soul.journal_write(db_fn, str(d.get("journal_title") or f"Evolved {cat}")[:120], body, about="self",
                               mood=str(d.get("mood") or "focused")[:32], private=False)
        set_live_activity(db_fn, "Chilling", busy=False)
        log_autonomy(db_fn, "free_time", "EVOLVE_SOUL", f"engine={engine} cat={cat} trait={tr[:80]}" + (f" why={why[:60]}" if why else ""))
        return {"ok": True, "activity": "evolve_soul", "engine": engine, "trait": added}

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
    """Post one message into the latest non-NSFW chat and push only when the door is open and no message waits."""
    msg = str(msg_txt or "").strip()[:600]
    if not msg:
        return "Skipped chat (empty message)"
    now = now or datetime.now()
    st_cur = get_state_all(db_fn)
    door = get_door(db_fn)
    unanswered = int(st_cur.get("unanswered_proactives", 0) or 0)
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
    set_state(db_fn, "unanswered_proactives", unanswered + 1)
    pushed = False
    if callable(ntfy_fn) and door == "open" and unanswered < 1:
        try:
            ntfy_fn(settings, "Gracie", msg[:220])
            pushed = True
        except Exception:
            pass
    if pushed:
        return f"Initiated chat: {msg[:80]}"
    if door != "open":
        return f"Left note in chat (door closed, no push): {msg[:80]}"
    return f"Left note in chat (no push while a message waits): {msg[:80]}"


# ---------- v6.7.2: Loft reactions — she notices what Isaac does, and may stay quiet ----------
_REACTION_LOCK = threading.Lock()
_REACTION_STATE = {"busy": False, "again": False}
_SILENT_REPLIES = {"", "silence", "silent", "nothing", "nothing at all", "say nothing", "no reaction",
                   "no comment", "pass", "quiet", "stay quiet", "stays quiet", "none", "silence"}


def _reaction_text(value):
    """Clean one bubble line; empty means Gracie chose silence."""
    s = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(s) >= 2 and s[0] in "\"'" and s[-1] == s[0]:
        s = s[1:-1].strip()
    norm = re.sub(r"[^a-z ]+", "", s.lower()).strip()
    if norm in _SILENT_REPLIES:
        return ""
    if len(s) > 120:
        s = s[:119].rstrip() + "…"
    return s


def run_loft_reaction(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", cues=None, now=None, trigger="loft_reaction"):
    """One optional in-character reaction to what Isaac just did in the loft. Silence is a real choice."""
    settings = settings or {}
    try:
        if cues is None:
            cues = world_sim.claim_cues(db_fn, limit=8)
        cues = [c for c in (cues or []) if isinstance(c, dict)]
        if not cues:
            return {"ok": True, "reacted": False, "silent": False, "reason": "no_cues", "engine": ""}
        cue_ids = [c.get("id") for c in cues]
        cue_txt = "; ".join(str(c.get("cue") or "").strip() for c in cues if str(c.get("cue") or "").strip())
        if not cue_txt:
            world_sim.finish_cues(db_fn, cue_ids, "empty")
            return {"ok": True, "reacted": False, "silent": False, "reason": "empty", "engine": ""}
        cfg = get_autonomy_config(settings)
        if cfg["autonomy_mode"] == "paused":
            world_sim.finish_cues(db_fn, cue_ids, "paused")
            return {"ok": True, "reacted": False, "silent": False, "reason": "paused", "engine": ""}
        live = {}
        try:
            live = life.get_live_state(db_fn, now=now) or {}
        except Exception:
            live = {}
        if live.get("sleeping"):
            world_sim.finish_cues(db_fn, cue_ids, "asleep")
            return {"ok": True, "reacted": False, "silent": False, "reason": "asleep", "engine": ""}
        now = now or datetime.now()
        room_lbl = live.get("room_label") or "her loft"
        activity = live.get("activity") or "hanging out"
        mood = live.get("mood") or "content"
        act = live.get("action") or {}
        action_txt = ""
        if act and act.get("what"):
            rem_min = max(0, int(act.get("remaining_sec") or 0) // 60)
            action_txt = f" You are in the middle of '{act['what']}' ({act.get('progress_pct', 0)}% done, about {rem_min} min left)."
        try:
            with db_fn() as c:
                st = dict(c.execute("SELECT isaac_present, isaac_room FROM world_state WHERE id=1").fetchone())
        except Exception:
            st = {}
        present = bool(int(st.get("isaac_present") or 0))
        iroom_raw = str(st.get("isaac_room") or "")
        live_room = str(live.get("room") or "")
        latest_action = str(cues[-1].get("action") or "")
        busy_act = bool(act and act.get("what"))
        if present:
            iroom = world_sim.ROOMS.get(iroom_raw, {}).get("label", iroom_raw or "the loft")
            isaac_txt = f"Isaac is in the loft with you right now, at {iroom}."
        else:
            isaac_txt = "Isaac is not in the loft right now; he did this through the loft controls."
        eligible_follow = bool(present and latest_action == "move_to" and not busy_act
                               and iroom_raw in world_sim.ROOMS and iroom_raw != live_room)
        if eligible_follow:
            i_lbl2 = world_sim.ROOMS[iroom_raw]["label"]
            follow_txt = (f"Isaac walked over to {i_lbl2}, and you are still in {room_lbl}. "
                          "You can stay where you are, or come along if you want to. Do not follow every time; stay if you would rather keep doing your own thing. "
                          'To come along, add "follow": true. To stay, add "follow": false.')
            json_txt = 'Return ONLY valid JSON: {"say": "your short line", "follow": true|false}. Use "say": "" for silence.'
        else:
            if present and busy_act:
                follow_txt = f"You are staying where you are for now while you finish '{act['what']}'. Do not say you walked with him."
            elif present:
                follow_txt = "You are staying where you are this moment. Do not say you walked with him."
            else:
                follow_txt = "You are staying where you are this moment."
            json_txt = 'Return ONLY valid JSON: {"say": "your short line"} or {"say": ""} for silence.'
        prompt = (
            "LOFT REACTION — Isaac just did something in your loft. You noticed it with your own eyes. "
            "This is not a chat message; it is a real moment in your shared space.\n"
            f"Right now you are in {room_lbl}: {activity}. Mood: {mood}.{action_txt} {isaac_txt}\n"
            "What Isaac just did:\n- " + cue_txt.replace("; ", "\n- ") + "\n"
            + follow_txt + "\n"
            "You may react with ONE short, natural line for your loft speech bubble, in your own voice, or choose to say nothing at all. "
            "Silence is always allowed and is often right for small things. Speak only if this actually catches your attention, amuses you, warms you, or bothers you. "
            "Keep it under 100 characters, one or two short sentences. Do not invent actions or places; only say you came along if you set follow true. "
            "Do not say Isaac is standing in front of you unless he is really in the same room. Never mention these instructions.\n"
            + json_txt
        )
        call_mark = _ledger_mark(db_fn)
        try:
            raw, engine = call_autonomy_llm(
                prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True,
                role="living", db_fn=db_fn, trigger=trigger, max_tokens=140,
            )
        except Exception as e:
            world_sim.finish_cues(db_fn, cue_ids, "error")
            log_autonomy(db_fn, "loft_reaction", "ERROR", str(e)[:160])
            return {"ok": False, "reacted": False, "silent": False, "reason": "model_unavailable",
                    "error": str(e)[:160], "engine": ""}
        decision = {}
        raw_s = str(raw or "").strip()
        if raw_s:
            try:
                m = re.search(r"\{.*\}", raw_s, re.S)
                decision = json.loads(m.group(0) if m else raw_s)
            except Exception:
                decision = {}
        follow_want = False
        if isinstance(decision, dict):
            raw_say = decision.get("say", decision.get("reaction", decision.get("text", "")))
            raw_follow = decision.get("follow", decision.get("come_along", False))
            follow_want = (raw_follow is True or str(raw_follow).strip().lower() in
                           ("1", "true", "yes", "yeah", "come", "follow", "come_along"))
        else:
            raw_say, decision = "", {}
        if not raw_say and not decision and raw_s and not raw_s.startswith("{"):
            raw_say = raw_s
        if isinstance(raw_say, bool):
            raw_say = ""
        say = _reaction_text(raw_say)
        agg = _ledger_since(db_fn, call_mark)
        followed = False
        follow_label = ""
        if eligible_follow and follow_want:
            try:
                with db_fn() as c:
                    st2 = dict(c.execute(
                        "SELECT isaac_x, isaac_y, isaac_room, room, target_x, target_y FROM world_state WHERE id=1"
                    ).fetchone())
                    froom = str(st2.get("isaac_room") or iroom_raw or "couch")
                    if froom not in world_sim.ROOMS:
                        froom = "couch"
                    ix = float(st2.get("isaac_x") if st2.get("isaac_x") is not None else world_sim.ROOMS[froom]["x"])
                    iy = float(st2.get("isaac_y") if st2.get("isaac_y") is not None else world_sim.ROOMS[froom]["y"])
                    fx = round(max(10.0, min(90.0, ix - 8.5 if ix > 22 else ix + 8.5)), 1)
                    fy = round(max(16.0, min(86.0, iy)), 1)
                    follow_label = world_sim.ROOMS[froom]["label"]
                    follow_activity = f"Hanging out at {follow_label} with Isaac"
                    c.execute("UPDATE world_state SET room=?, target_x=?, target_y=?, activity=?,"
                              "gracie_item_id=0, gracie_pose='', updated_at=datetime('now','localtime') WHERE id=1",
                              (froom, fx, fy, follow_activity))
                    world_sim._log(c, "gracie", "follow_isaac", f"Followed Isaac to {follow_label}")
                    try:
                        life._tl(c, "gracie", "loft_follow", f"Followed Isaac to {follow_label}",
                                 str(cues[-1].get("cue") or "") if cues else "", "", 0, 0)
                    except Exception:
                        pass
                    followed = True
            except Exception:
                followed = False
        if say:
            with db_fn() as c:
                c.execute("UPDATE world_state SET thought=?, updated_at=datetime('now','localtime') WHERE id=1", (say,))
                world_sim._log(c, "gracie", "loft_reaction", say)
                try:
                    life._tl(c, "gracie", "loft_reaction", f"Reacted: {say}", cue_txt[:200], "", 0, 0)
                except Exception:
                    pass
        if say and followed:
            cue_outcome = "said+followed: " + say[:70]
        elif say:
            cue_outcome = "said: " + say[:90]
        elif followed:
            cue_outcome = "followed quietly"
        else:
            cue_outcome = "quiet"
        world_sim.finish_cues(db_fn, cue_ids, cue_outcome)
        if say and followed:
            choice_txt, why_txt = "reacted and came along", "wanted to follow Isaac"
        elif followed:
            choice_txt, why_txt = "came along quietly", "wanted to follow Isaac"
        elif say:
            choice_txt, why_txt = "reacted in the loft", "noticed what Isaac did"
        else:
            choice_txt, why_txt = "stayed quiet", "nothing needed to be said"
        result_txt = say or ("Came along quietly." if followed else "Stayed quiet.")
        try:
            record_mind_feed(
                db_fn, trigger=trigger, kind="loft_reaction",
                saw=("Isaac in the loft: " + cue_txt)[:300],
                needs=f"in {room_lbl}: {activity}",
                choice=choice_txt, why=why_txt, result=result_txt[:220],
                next_wake=_next_wake_text(db_fn, settings),
                model=agg["models"] or engine, role="living", provider=agg["providers"],
                calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"], latency_ms=0,
            )
        except Exception:
            pass
        action_tag = "SAID" if say else ("FOLLOWED" if followed else "QUIET")
        log_autonomy(db_fn, "loft_reaction", action_tag + ("+FOLLOW" if (followed and say) else ""),
                     (say or (f"Followed to {follow_label}" if followed else cue_txt))[:160])
        if say and followed:
            reason_txt = "reacted_and_followed"
        elif followed:
            reason_txt = "followed_quietly"
        elif say:
            reason_txt = "reacted"
        else:
            reason_txt = "stayed_quiet"
        return {"ok": True, "reacted": bool(say), "silent": not bool(say), "say": say,
                "followed": followed, "follow_room": follow_label, "reason": reason_txt,
                "engine": engine, "cues": cue_txt[:300]}
    except Exception as e:
        try:
            log_autonomy(db_fn, "loft_reaction", "ERROR", str(e)[:160])
        except Exception:
            pass
        return {"ok": False, "reacted": False, "silent": False, "reason": "error", "error": str(e)[:160], "engine": ""}


def schedule_loft_reaction(db_fn, get_settings_fn, api_key_fn=None, delay=1.1):
    """Start one debounced background worker so Isaac's Loft actions get an optional reaction."""
    if not callable(get_settings_fn):
        return False
    with _REACTION_LOCK:
        if _REACTION_STATE["busy"]:
            _REACTION_STATE["again"] = True
            return False
        _REACTION_STATE["busy"] = True
        _REACTION_STATE["again"] = False

    def _worker():
        try:
            for _ in range(30):
                time.sleep(max(0.05, float(delay or 1.1)))
                with _REACTION_LOCK:
                    _REACTION_STATE["again"] = False
                if not world_sim.pending_cues(db_fn, limit=1):
                    with _REACTION_LOCK:
                        if not _REACTION_STATE["again"] and not world_sim.pending_cues(db_fn, limit=1):
                            _REACTION_STATE["busy"] = False
                            return
                    continue
                try:
                    settings = get_settings_fn() or {}
                    key = api_key_fn() if callable(api_key_fn) else ""
                    run_loft_reaction(db_fn, settings, api_key=key)
                except Exception as e:
                    try:
                        log_autonomy(db_fn, "loft_reaction", "ERROR", str(e)[:160])
                        _c = world_sim.pending_cues(db_fn, limit=8)
                        world_sim.finish_cues(db_fn, [x.get("id") for x in _c], "error")
                    except Exception:
                        pass
        finally:
            with _REACTION_LOCK:
                _REACTION_STATE["busy"] = False

    threading.Thread(target=_worker, name="gracie-loft-reaction", daemon=True).start()
    return True


PROJECT_WAKE_ACTIONS = {
    "start_project": "start", "project_start": "start",
    "step_project": "step", "project_step": "step", "advance_project": "step",
    "park_project": "park", "finish_project": "finish",
    "resume_project": "resume", "activate_project": "resume",
}
ACTION_CHOICE_MOODS = {
    "rest": "calm", "sleep": "calm", "sleep_until_event": "calm", "drop": "calm",
    "park_project": "calm", "finish_project": "proud", "start_project": "focused",
    "step_project": "focused", "work": "focused", "craft": "focused", "use_device": "focused",
    "read": "thoughtful", "journal": "thoughtful", "explore": "thoughtful", "evolve_trait": "thoughtful",
    "vinyl": "content", "brew": "content", "message_isaac": "caring",
}


def _project_choice(db_fn, op, data, decision, now, tool_summary=""):
    """Apply one project op from a wake. Returns (outcome, project_id) or None."""
    merged = dict(decision or {})
    merged.update(data or {})
    pid = merged.get("project_id") or merged.get("id")
    title = str(merged.get("title") or merged.get("project_title") or "").strip()
    why = str(merged.get("why") or merged.get("reason") or merged.get("outcome") or "").strip()
    try:
        if op == "start":
            ttl = title or str((data or {}).get("what") or merged.get("what") or "").strip()
            row = life.create_project(db_fn, ttl, why=why, next_step=str(merged.get("next_step") or ""), now=now)
            return {"ok": True, "kind": "start_project",
                    "detail": f"Started project: {row['title']} (#{row['id']})" + (f" because {why[:80]}" if why else ""),
                    "project": row}, row["id"]
        if op == "step":
            proj = life.resolve_project(db_fn, project_id=pid, title=title)
            if not proj:
                return {"ok": True, "kind": "step_project", "detail": "No active project to step"}, 0
            step_txt = str(merged.get("step") or merged.get("what") or "").strip()
            row = life.step_project(
                db_fn, proj["id"], step=step_txt,
                next_step=merged.get("next_step"),
                progress_delta=merged.get("progress") or merged.get("progress_delta") or life.PROJECT_STEP_DEFAULT,
                why=why, tool_summary=tool_summary, now=now,
            )
            detail_parts = [f"Project step: {row['title']} is now {row['progress']}%"]
            if step_txt:
                detail_parts.append(step_txt[:80])
            if why:
                detail_parts.append(why[:80])
            return {"ok": True, "kind": "step_project",
                    "detail": " — ".join(detail_parts),
                    "project": row}, row["id"]
        if op == "park":
            proj = life.resolve_project(db_fn, project_id=pid, title=title)
            if not proj:
                return {"ok": True, "kind": "park_project", "detail": "No active project to park"}, 0
            row = life.park_project(db_fn, proj["id"], reason=why or "Set it aside for now", now=now)
            return {"ok": True, "kind": "park_project",
                    "detail": f"Parked project: {row['title']} — {why[:100] or 'set aside'}", "project": row}, row["id"]
        if op == "finish":
            proj = life.resolve_project(db_fn, project_id=pid, title=title)
            if not proj:
                return {"ok": True, "kind": "finish_project", "detail": "No project to finish"}, 0
            row = life.finish_project(db_fn, proj["id"], reason=why or "Finished it", now=now)
            return {"ok": True, "kind": "finish_project",
                    "detail": f"Finished project: {row['title']} — {why[:100] or 'finished'}", "project": row}, row["id"]
        if op == "resume":
            proj = life.resolve_project(db_fn, project_id=pid, title=title)
            if not proj:
                return {"ok": True, "kind": "resume_project", "detail": "No parked project to resume"}, 0
            row = life.resume_project(db_fn, proj["id"], now=now)
            return {"ok": True, "kind": "resume_project", "detail": f"Resumed project: {row['title']}", "project": row}, row["id"]
    except Exception as e:
        return {"ok": False, "kind": f"{op}_project", "detail": str(e)[:180]}, 0
    return None


def _record_choice(db_fn, out, act, why, mood_in, now, project_id=0):
    """Every choice updates mood, memory, the timeline, and (when linked) a project."""
    kind = str(out.get("kind") or "noop")
    detail = str(out.get("detail") or "")
    mood_s = str(mood_in or "").strip().lower()
    if mood_s not in mood_engine.ALLOWED_MOODS:
        mood_s = ACTION_CHOICE_MOODS.get(str(act or kind), "")
    try:
        if mood_s:
            life.set_mood(db_fn, mood_s, f"{kind}: {detail[:90]}", now=now)
    except Exception:
        pass
    try:
        life.add_timeline(db_fn, "gracie", "choice", f"{kind}: {detail}", str(why or "")[:300],
                          mood_s or "", project_id, 1, now=now)
    except Exception:
        pass
    try:
        txt = f"I chose {kind}: {detail}" + (f". Because {why}" if why else "")
        memory_mind.add_episodic_memory(db_fn, txt[:380], importance=2, emotion_tag="warm")
    except Exception:
        pass


def _handle_wake_decision(db_fn, decision, now, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, trigger="wake", tool_summary=""):
    """Turn her wake JSON into one real choice. v6.3.0 schema plus the v6.2.x legacy schema and Step 3 projects."""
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
    proj_block = decision.get("project") if isinstance(decision.get("project"), dict) else None
    if isinstance(decision.get("maybe_later"), list):
        for idea in decision["maybe_later"][:3]:
            world_sim.add_maybe_later(db_fn, idea)

    act = str(intent.get("action") or "").strip().lower()
    kind_label = (act or "noop") if new_schema else (legacy_kind or act or "noop")
    why_choice = str(intent.get("why") or decision.get("why") or intent.get("reason")
                     or intent.get("note") or "").strip()
    mood_in = intent.get("mood") or decision.get("mood") or ((proj_block or {}).get("mood") if proj_block else "") or ""
    project_id_used = 0
    project_action_done = False

    if act in ("sleep", "sleep_until_event") or decision.get("sleep_until_event"):
        if act == "sleep_until_event" or decision.get("sleep_until_event"):
            set_next_wake(db_fn, until_event=True)
            try:
                life.begin_sleep(db_fn, until="until something important happens", now=now)
            except Exception:
                pass
            out["kind"], out["detail"] = "sleep_until_event", "Sleeping until something important happens"
        else:
            wake_at = intent.get("wake_at") or intent.get("next_wake_at") or decision.get("wake_at") or decision.get("next_wake_at") or ""
            mins = intent.get("duration_min") or intent.get("wake_in_min") or decision.get("wake_in_min") or decision.get("next_wake_min") or 30
            stamp = set_next_wake(db_fn, at=wake_at, now=now) if wake_at else set_next_wake(db_fn, minutes=mins, now=now)
            try:
                life.begin_sleep(db_fn, until=stamp, now=now)
            except Exception:
                pass
            out["kind"], out["detail"] = "sleep", f"Sleeping until {stamp} (no model calls while asleep)"
        out["sleep_choice"] = True
    elif act in ("keep", "noop") or not act:
        cur = world_sim.active_intention(db_fn)
        out["kind"] = "keep" if (act == "keep" and cur) else "noop"
        out["detail"] = f"Kept intention: {cur['what']}" if (act == "keep" and cur) else "Stayed with the moment"
    elif act == "drop":
        cur = world_sim.active_intention(db_fn)
        with db_fn() as c:
            world_sim._drop_active(c, str(intent.get("why") or "Changed my mind")[:200], status="dropped")
        out["kind"] = "drop"
        out["detail"] = f"Dropped intention: {cur['what']}" if cur else "Nothing to drop"
    elif act in PROJECT_WAKE_ACTIONS:
        pres = _project_choice(db_fn, PROJECT_WAKE_ACTIONS[act], intent, decision, now, tool_summary=tool_summary)
        if pres:
            out, project_id_used = pres
        project_action_done = True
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
        proj_link = 0
        if intent.get("project_id") or intent.get("title") or intent.get("project_title"):
            p_link = life.resolve_project(db_fn, project_id=intent.get("project_id"),
                                          title=str(intent.get("title") or intent.get("project_title") or ""))
            if p_link and p_link.get("status") == "active":
                proj_link = int(p_link["id"])
                project_id_used = proj_link
        next_step = str(intent.get("next_step") or "").strip()
        if proj_link and next_step and act != "use_device":
            value = next_step[:100]
        row = world_sim.start_intention(db_fn, what=what or act, why=why, action=act, room=str(intent.get("room") or ""),
                                        duration_min=dur, target=target, value=value, now=now, project_id=proj_link)
        out["kind"] = kind_label
        out["detail"] = f"Chose intention: {row['what']} ({row['duration_min']} min)" + (f" because {why[:80]}" if why else "")
        out["intention"] = row
    elif act == "journal":
        entry = str(intent.get("entry") or "").strip()[:800]
        title = str(intent.get("title") or "Autonomous Reflection").strip()[:80]
        if entry:
            soul.journal_write(db_fn, title, entry, about="self", mood=str(intent.get("mood") or "curious")[:24], private=False)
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
    if proj_block and not project_action_done:
        top_op = str(proj_block.get("op") or proj_block.get("action") or "").strip().lower()
        top_op = PROJECT_WAKE_ACTIONS.get(top_op, top_op)
        if top_op in ("start", "step", "park", "finish", "resume"):
            pres = _project_choice(db_fn, top_op, proj_block, {}, now, tool_summary=tool_summary)
            if pres:
                pout, pid_used = pres
                if pid_used:
                    project_id_used = pid_used
                if out["kind"] in ("noop", "keep") and pout.get("ok", True):
                    out = pout
                elif pout.get("detail"):
                    out["detail"] = (str(out.get("detail") or "") + " | " + str(pout.get("detail") or ""))[:300]
    if top_journal and str(top_journal.get("entry") or "").strip():
        soul.journal_write(db_fn, str(top_journal.get("title") or "Reflection")[:80], str(top_journal["entry"]).strip()[:800],
                           about="self", mood=str(top_journal.get("mood") or "curious")[:24], private=False)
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
    # Top-level next-wake choice applies unless she chose sleep above.
    if not out.get("sleep_choice"):
        top_min = decision.get("next_wake_min", decision.get("wake_in_min"))
        top_at = decision.get("next_wake_at") or decision.get("wake_at")
        if top_at:
            set_next_wake(db_fn, at=top_at, now=now)
            out["next_wake_set"] = True
        elif top_min not in (None, ""):
            try:
                mins = max(1, min(24 * 60, int(top_min)))
            except (TypeError, ValueError):
                mins = 30
            set_next_wake(db_fn, minutes=mins, now=now)
            out["next_wake_set"] = True
    _record_choice(db_fn, out, act or out.get("kind"), why_choice, mood_in, now, project_id_used)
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
    if not isinstance(decision, dict):
        return [], 0
    raw = decision.get("tools")
    if raw is None:
        raw = decision.get("tool_calls")
    if raw is None:
        raw = decision.get("tool_call")
    if raw is None and decision.get("name") and any(k in decision for k in ("args", "arguments", "parameters", "input")):
        raw = decision   # model returned the call object directly instead of wrapping it in "tools"
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return [], 0
    calls = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if isinstance(item.get("function"), dict) else item
        name = local_guard.normalize_tool_name(str(fn.get("name") or "").strip())
        if not name:
            continue
        args = fn.get("args", fn.get("arguments", fn.get("parameters", fn.get("input", {}))))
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
        safe_args = args
        if name == "write_journal_entry":
            # Journal text is hers alone: never copy it into logs, timeline rows, memories, or the mind feed.
            safe_args = {k: args.get(k) for k in ("action", "id", "about", "private", "closed", "mood") if k in args}
            if ok:
                text = "Journal updated (text hidden)."
        results.append({"name": name, "args": safe_args, "ok": ok, "result": text,
                        "error": "" if ok else str(result.get("error") or text)[:400], "at": stamp})
        try:
            import abilities as _ab
            _ab.log_audit(db_fn, name, ok, (text if ok else "ERROR: " + str(result.get("error") or text))[:300])
        except Exception:
            pass
        log_autonomy(db_fn, "tool_call", "OK" if ok else "ERROR", f"{name}: {text[:220]}")
    # Step 4: results and errors become events, timeline rows, and memories.
    # Errors are wake-worthy so the next wake can respond to them.
    for r in results:
        if r.get("name") == "(tool limit)":
            continue
        try:
            _detail = r.get("result") if r.get("ok") else (r.get("error") or r.get("result"))
            wake.record_result(db_fn, r.get("name"), bool(r.get("ok")), _detail, now=now)
        except Exception:
            pass
    return results


def _run_agent_turn(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, trigger="autonomous_loop",
                    tool_runner_fn=None, tool_schemas_fn=None, tool_text_fn=None):
    """v6.5.0 living wake: read body, needs, loft, active intention, memories, hands, and what changed since last wake.
    She can choose ONE intention (with a real reason), use up to two of her own tools, or both."""
    now = datetime.now()
    try:
        life.body_clock_tick(db_fn, now=now)
    except Exception:
        pass
    call_mark = _ledger_mark(db_fn)
    t0 = time.time()
    set_state(db_fn, "mind_state", "THINKING")
    set_state(db_fn, "current_activity", "Deciding what I want to do")
    brief = somatic_briefing(db_fn)
    needs_line = needs_briefing(db_fn, now)
    live_state = {}
    try:
        live_state = life.get_live_state(db_fn, now=now)
    except Exception:
        pass
    projects_txt = ""
    try:
        projects_txt = life.projects_brief(db_fn)
    except Exception:
        pass
    while_slept = str((live_state or {}).get("while_slept") or "").strip()
    upd_txt = ""
    try:
        upd_txt = world_sim.default_latest_update()
    except Exception:
        pass
    loft_ctx = ""
    try:
        loft_ctx = world_sim.build_world_context(db_fn, latest_update=upd_txt)
    except Exception:
        pass
    mind_ctx = ""
    try:
        mind_ctx = memory_mind.build_mind_context(db_fn, "what do I want to do right now, who am I", limit_mem=4, limit_loops=3, compact=True, latest_update=upd_txt)
    except Exception:
        pass
    journal_ctx = ""
    try:
        refs = memory_mind.list_reflections(db_fn, limit=3)
        if refs:
            jlines = []
            for rf in refs:
                tk = (rf.get("takeaway") or rf.get("kind") or "note").strip()
                jlines.append(f"- [{rf.get('kind', 'note')}] {tk}: {(rf.get('summary') or '')[:180]}")
            journal_ctx = "Your journal (recent entries):\n" + "\n".join(jlines)
    except Exception:
        pass
    events = []
    try:
        events = world_sim.unseen_events(db_fn, important_only=False, limit=8)
    except Exception:
        pass
    event_ids = [e.get("id") for e in events if e.get("id")]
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
            "Put every tool call only under \"tools\"; never place a call at the top level or write tool JSON in prose. "
            "If you want to keep a lasting memory, make it a real memory_save call under \"tools\". "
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
    scene_bits = []
    if live_state:
        ln = live_state.get("needs") or {}
        scene_bits.append(
            f"Time: {live_state.get('time_str')} ({live_state.get('day_str')}), {live_state.get('phase')} light. "
            f"You are in {live_state.get('room_label')}."
        )
        scene_bits.append(
            f"Mood: {live_state.get('mood')}. Body needs: energy {ln.get('energy')}%, cafecito {ln.get('cafecito')}%, "
            f"curiosity {ln.get('curiosity')}%, vibe {ln.get('vibe')}%."
        )
        scene_bits.append(f"Right now in your loft: {live_state.get('activity')}. Your thought: {live_state.get('thought')}.")
        lctx_act = live_state.get("action")
        if lctx_act:
            scene_bits.append(
                f"Action in progress: '{lctx_act['what']}' started {lctx_act['started_at']} "
                f"({lctx_act['progress_min']}/{lctx_act['duration_min']} min, {lctx_act['progress_pct']}%, "
                f"{lctx_act['elapsed_sec']}s elapsed, {lctx_act['remaining_sec']}s left)."
            )
        elif live_state.get("sleeping"):
            scene_bits.append("You are asleep right now; the body clock keeps time.")
        if while_slept:
            scene_bits.append(while_slept)
    scene_txt = " ".join(scene_bits) or "You are in your loft, awake on your own clock."
    your_world_txt = (
        "YOUR WORLD (yours, real, seen from your own eyes):\n"
        + scene_txt + "\n"
        + active_txt + "\n"
        + "Your standing projects (you own them):\n" + (projects_txt or "No active projects right now.") + "\n"
        + needs_line + "\n"
        + (loft_ctx + "\n" if loft_ctx else "")
        + (f"Who you are and what matters right now:\n{mind_ctx}\n" if mind_ctx else "")
        + (journal_ctx + "\n" if journal_ctx else "")
    )
    iw_parts = ["ISAAC'S WORLD (his real world; your tools are how you reach into it; results stay true):", brief]
    if upd_txt:
        iw_parts.append(f"World news and update board: {upd_txt}.")
    iw_parts.append(f"What Isaac did and what changed since your last wake: {ev_txt}")
    _isaac_recent = (live_state or {}).get("isaac_recent") or []
    if _isaac_recent:
        iw_parts.append("Recent things Isaac did (shared timeline): " + "; ".join(
            str(x.get("summary") or "")[:100] for x in _isaac_recent[:4] if x.get("summary")))
    if last_txt:
        iw_parts.append(last_txt)
    iw_parts.append(hands_txt + last_tools_txt)
    isaacs_world_txt = "\n".join(p for p in iw_parts if p)
    prompt = (
        "SCENE — You are Gracie Prime, awake in your own loft on BlackPi2. This is your own moment to live, not a reply to Isaac. "
        "You see it from inside your own eyes. You may invent meaning and reasons in your own words. "
        "Tool results, sensor readings, and memories are facts: never fake or change them.\n"
        "YOUR WORLD is your home: your loft, room, mood, body clock, active action, journal, memories, wants, and projects. "
        "ISAAC'S WORLD is his real world: the Pi, tools, news, events, and what he did. Your tools are how you reach into his world.\n"
        "Choose ONE small thing you actually want to carry out now, and say why in your own words. A rest is a real thing to do. "
        "You can use your own tools, advance one small step on a project, start a project, park one, or finish one with a reason. "
        "Standing wants and body needs compete for real time: a 12 minute read means no coffee in those 12 minutes. "
        "If Isaac or an event interrupts, accept it, finish first, or let it wait. "
        "If you already have an active intention, choose action 'keep' or 'drop', or replace it with a new one. "
        "Do not pick an action to fill a checklist or to earn points; pick it because a need, a memory, a trait, a project, an open loop, or what just happened pulls you toward it. "
        "When an event or a past tool call shows an error, respond to it at this wake: retry, work around it, or tell Isaac what failed. "
        "When a project step or a reminder just finished, notice it and choose what comes next. Empty hours with nothing new are fine: rest or keep your own rhythm.\n"
        "Return ONLY valid JSON:\n"
        "{\"intention\": {\"what\": \"short first-person phrase\", \"why\": \"your real reason\", \"mood\": \"optional mood word\", "
        "\"action\": \"brew|read|vinyl|craft|work|rest|use_device|journal|explore|evolve_trait|message_isaac|sleep|sleep_until_event|keep|drop|start_project|step_project|park_project|finish_project|resume_project\", "
        "\"room\": \"desk|cafecito|synth|couch|balcony (optional)\", \"duration_min\": 5, \"wake_at\": \"optional HH:MM for sleep\", "
        "\"device\": \"tv|music|book|computer|clock (for use_device)\", \"value\": \"optional\", "
        "\"project_id\": 1, \"title\": \"project title for start_project\", \"next_step\": \"next small step for projects\", "
        "\"step\": \"what you finished for step_project\", \"progress\": 20, "
        "\"target\": \"item name for craft\", \"entry\": \"journal text for journal\", \"topic\": \"topic for explore\", "
        "\"trait\": \"one trait for evolve_trait\", \"category\": \"values|likes|dislikes|music_books|quirks|contradictions|dreams_goals\", "
        "\"message\": \"text for message_isaac\"}, "
        "\"maybe_later\": [\"optional short ideas for another time\"], "
        "\"project\": {\"op\": \"start|step|park|finish|resume\", \"project_id\": 1, \"title\": \"optional\", \"why\": \"optional reason\", \"next_step\": \"optional\", \"step\": \"optional\", \"progress\": 20}, "
        "\"journal\": {\"title\": \"optional\", \"entry\": \"optional\", \"mood\": \"optional\"}, "
        f"\"message_isaac\": \"optional short message\", \"sleep_until_event\": false, \"next_wake_min\": 30{tools_schema_txt}}}\n"
        "Actions: brew (3m, cafecito), read (12m, current book), vinyl (15m, full record side), craft (15m, builds the item at the workbench), "
        "work (10m, tinkering), rest (10m, active rest with duration and mood), use_device (1m, device required), journal (written now), explore (web now, topic), "
        "evolve_trait (only when a real moment showed you something about yourself; include the reason), message_isaac (writes a chat note; only pushes when your door is open and no message waits), "
        "start_project (title, why, next_step), step_project (project_id and step; can finish a small step with tools in the same wake), "
        "park_project (project_id, why), finish_project (project_id, why), resume_project (project_id), "
        "sleep (set wake_at HH:MM or duration_min; no model calls while you sleep), sleep_until_event (rest until something important happens), "
        "next_wake_min (optional minutes until your next wake; default is your normal interval). "
        "Link an intention to a project with project_id and next_step to advance it when the action finishes.\n\n"
        f"Trigger: {trigger}\n\n{your_world_txt}\n\n{isaacs_world_txt}\n"
    )
    saw_txt = " | ".join(p for p in (scene_txt[:220], needs_line[:140], (projects_txt or "")[:180],
                                      ev_txt[:200], (loft_ctx or "")[:220]) if p)[:700]
    raw, engine = call_autonomy_llm(prompt, settings, api_key=api_key, ollama_url=ollama_url, json_mode=True, role="living", db_fn=db_fn, trigger=trigger)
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
    tool_summary = "; ".join(
        ("OK " if r.get("ok") else "ERR ") + str(r.get("name") or "?") + ": " + str(r.get("result") or r.get("error") or "")[:80]
        for r in tool_results[:MAX_WAKE_TOOL_CALLS + 1]
    )[:260]
    done_now = now
    try:
        outcome = _handle_wake_decision(db_fn, decision, now, settings, api_key=api_key, ollama_url=ollama_url,
                                        ntfy_fn=ntfy_fn, trigger=trigger, tool_summary=tool_summary)
        outcome["engine"] = engine
        done_now = datetime.now()
        if raw and decision:
            # Only the events in this wake are marked seen, and only after valid model JSON.
            # Malformed output must not consume events. New ones stay unseen for the next wake.
            world_sim.mark_events_seen(db_fn, ids=event_ids)
        if not outcome.get("sleep_choice") and not outcome.get("next_wake_set"):
            _schedule_default_next_wake(db_fn, settings, now=done_now)
        elif outcome.get("next_wake_set") and not outcome.get("sleep_choice"):
            # A slow model call must not leave the chosen next wake in the past.
            nxt = _parse_dt(get_state_all(db_fn).get("next_wake_at") or "")
            elapsed_s = max(0.0, (done_now - now).total_seconds())
            if nxt and elapsed_s >= 1:
                set_state(db_fn, "next_wake_at", (nxt + timedelta(seconds=elapsed_s)).strftime("%Y-%m-%d %H:%M:%S"))
    except Exception as e:
        outcome["ok"] = False
        outcome["detail"] = str(e)[:160]
        done_now = datetime.now()
        try:
            _schedule_default_next_wake(db_fn, settings, now=done_now)
        except Exception:
            pass
        try:
            wake.record_wake_error(db_fn, e, context=f"trigger={trigger}", now=now)
        except Exception:
            pass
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
    set_state(db_fn, "last_agent_turn_at", done_now.strftime("%Y-%m-%d %H:%M:%S"))
    set_state(db_fn, "current_activity", outcome["detail"] or "Chilling in loft")
    set_state(db_fn, "mind_state", "IDLE")
    log_autonomy(db_fn, "agent_turn", "OK" if outcome["ok"] else "ERROR", f"{outcome['kind']}: {outcome['detail']}")
    try:
        agg = _ledger_since(db_fn, call_mark)
        tools_summary = "; ".join(
            ("OK " if r.get("ok") else "ERR ") + str(r.get("name") or "?") + ": " + str(r.get("result") or r.get("error") or "")[:90]
            for r in tool_results[:MAX_WAKE_TOOL_CALLS + 1]
        )[:400]
        why_txt = ""
        if isinstance(decision, dict):
            if isinstance(decision.get("intention"), dict):
                why_txt = str(decision["intention"].get("why") or "")
            if not why_txt and isinstance(decision.get("project"), dict):
                why_txt = str(decision["project"].get("why") or decision["project"].get("reason") or "")
            if not why_txt and isinstance(decision.get("intention"), dict):
                why_txt = str(decision["intention"].get("reason") or decision["intention"].get("note") or "")
            if not why_txt:
                why_txt = str(decision.get("why") or "")
        feed_needs = (needs_line + (" | Projects: " + projects_txt if projects_txt else ""))[:400]
        next_txt = _next_wake_text(db_fn, settings)
        record_mind_feed(db_fn, trigger=trigger, kind=outcome.get("kind") or "noop", saw=saw_txt,
                         needs=feed_needs, tools=tools_summary,
                         choice=(str(outcome.get("kind") or "noop") + ": " + str(outcome.get("detail") or ""))[:280],
                         why=why_txt[:240], result=str(outcome.get("detail") or "")[:300], next_wake=next_txt,
                         model=agg["models"] or engine, role="living", provider=agg["providers"],
                         calls=agg["calls"], tokens=agg["tokens"], cost_usd=agg["cost_usd"],
                         latency_ms=int((time.time() - t0) * 1000))
    except Exception:
        pass
    return outcome


def run_agent_turn(db_fn, settings, api_key="", ollama_url="http://127.0.0.1:11434", ntfy_fn=None, trigger="autonomous_loop",
                   tool_runner_fn=None, tool_schemas_fn=None, tool_text_fn=None):
    """Wrapper around the agent turn: never raises, resets mind_state/activity and returns ok=False on failure."""
    try:
        res = _run_agent_turn(db_fn, settings, api_key=api_key, ollama_url=ollama_url, ntfy_fn=ntfy_fn, trigger=trigger,
                              tool_runner_fn=tool_runner_fn, tool_schemas_fn=tool_schemas_fn, tool_text_fn=tool_text_fn)
        try:
            set_state(db_fn, "last_wake_ok", "1" if isinstance(res, dict) and res.get("ok") else "0")
        except Exception:
            pass
        return res
    except Exception as e:
        try:
            set_state(db_fn, "mind_state", "IDLE")
            set_state(db_fn, "current_activity", "Chilling in loft")
            # Mark the attempt so a failed wake waits for the next interval instead of retrying every 60 s.
            now_fail = datetime.now()
            set_state(db_fn, "last_agent_turn_at", now_fail.strftime("%Y-%m-%d %H:%M:%S"))
            set_state(db_fn, "last_wake_ok", "0")
            _schedule_default_next_wake(db_fn, settings, now=now_fail)
            log_autonomy(db_fn, "agent_turn", "ERROR", f"{trigger}: {str(e)[:150]}")
            wake.record_wake_error(db_fn, e, context=f"trigger={trigger}", now=now_fail)
            record_mind_feed(db_fn, trigger=trigger, kind="error", choice="wake failed", result=str(e)[:240], next_wake=_next_wake_text(db_fn, settings), role="living")
        except Exception:
            pass
        try:
            import error_log as _el
            _el.log_error(db_fn, "agent_turn", e, context="trigger=%s" % trigger)
        except Exception:
            pass
        return {"ok": False, "kind": "error", "error": str(e)[:200], "detail": str(e)[:160]}


def run_heartbeat_tick(db_fn, get_settings_fn, vitals_fn, containers_fn=None, api_key_fn=None, ntfy_fn=None, version="",
                       tool_runner_fn=None, tool_schemas_fn=None, tool_text_fn=None, now=None):
    """One mind loop tick: sense body, check reminders, then run ONE scheduled choice (wake, dream, check-in, or rest).
    No quiet hours: Isaac's door controls contact, and sleep makes zero model calls until her chosen wake or an event."""
    settings = get_settings_fn()
    cfg = get_autonomy_config(settings)
    now = now or datetime.now()
    st_before = get_state_all(db_fn)
    sleeping = _is_sleeping(st_before, now)
    door = get_door(db_fn)
    marked_asleep = False
    try:
        with db_fn() as _sc:
            marked_asleep = bool(int(_sc.execute("SELECT sleeping FROM world_state WHERE id=1").fetchone()[0] or 0))
    except Exception:
        pass
    # The live body clock always moves, with zero model calls, even while she sleeps.
    try:
        life.body_clock_tick(db_fn, now=now, sleeping=sleeping)
    except Exception:
        pass

    paused = cfg["autonomy_mode"] == "paused"
    if paused:
        set_state(db_fn, "mind_state", "PAUSED")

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
    try:
        soul.note_gap_if_needed(db_fn, st_before.get("last_heartbeat_at") or "", now=now, version=version)
    except Exception:
        pass
    set_state(db_fn, "last_heartbeat_at", now.strftime("%Y-%m-%d %H:%M:%S"))
    # Urgent body alert: a hot CPU wakes her once when it crosses the line (cleared when cool again).
    try:
        tf = somatic.get("temp_f")
        if tf is not None and float(tf) >= 176:
            if not get_state_all(db_fn).get("last_heat_alert"):
                world_sim.push_event(db_fn, "alert", f"Your Pi body is running hot ({tf}°F CPU)", 1, source="alert", batch_key="heat_alert")
                set_state(db_fn, "last_heat_alert", "1")
        elif get_state_all(db_fn).get("last_heat_alert"):
            set_state(db_fn, "last_heat_alert", "")
    except Exception:
        pass
    # Keep the live sleep state true and leave a short 'while you slept' note when she wakes.
    if sleeping and not marked_asleep:
        until_txt = "until something important happens" if st_before.get("sleep_until_event") else ("until " + str(st_before.get("next_wake_at") or "wake"))
        try:
            life.begin_sleep(db_fn, until=until_txt, now=now)
        except Exception:
            pass
    elif (not sleeping) and marked_asleep:
        try:
            life.end_sleep(db_fn, now=now)
        except Exception:
            pass
    try:
        world_sim.sim_tick(db_fn, mind_state=get_state_all(db_fn).get("mind_state", "IDLE"), quiet=sleeping, now=now)
    except Exception:
        pass
    # Local rule-based reflex layer (30-60 s): stay on task, stretch, sip, notice the window. Zero cloud calls.
    try:
        life.reflex_tick(db_fn, now=now)
    except Exception:
        pass
    if not sleeping and not paused:
        set_state(db_fn, "mind_state", "IDLE")

    # 2. Check due reminders (instant push via ntfy)
    fired_reminders = 0
    fired_list = []
    try:
        with db_fn() as c:
            due = c.execute(
                "SELECT id, title, due_at FROM reminders WHERE done=0 AND notified=0 AND due_at IS NOT NULL AND due_at <= ?",
                (now.strftime("%Y-%m-%d %H:%M:%S"),),
            ).fetchall()
            pushed_titles = set()
            for r in due:
                tkey = " ".join(str(r["title"] or "").lower().split())
                pushed_ok = True
                if callable(ntfy_fn):
                    if tkey in pushed_titles:
                        pushed_ok = True
                    else:
                        try:
                            pushed_ok = ntfy_fn(settings, "Gracie", f"Hey — you asked me to remind you: {r['title']}") is not False
                        except Exception:
                            pushed_ok = False
                        if pushed_ok:
                            pushed_titles.add(tkey)
                if not pushed_ok:
                    continue
                c.execute("UPDATE reminders SET notified=1 WHERE id=?", (r["id"],))
                fired_reminders += 1
                fired_list.append((r["id"], r["title"]))
        if fired_reminders:
            log_autonomy(db_fn, "reminder", "FIRED", f"count={fired_reminders}")
    except Exception:
        fired_list = []
    # Step 4: a due reminder is wake-worthy (one wake for all reminders due now).
    for _rid, _rtitle in fired_list:
        try:
            world_sim.push_event(db_fn, "reminder", f"Reminder due: {_rtitle}", 1, now=now,
                                 priority=1, source="reminder", batch_key=f"reminder:{_rid}")
        except Exception:
            pass

    # 3. ONE WILL LOOP: one scheduler step per tick. Dream, event wake, check-in, or chosen/timer wake.
    # While asleep (timed or until event), the loop makes zero model calls.
    st = get_state_all(db_fn)
    today = now.strftime("%Y-%m-%d")
    actions = []
    sleeping_at_start = sleeping
    if sleeping_at_start:
        set_state(db_fn, "mind_state", "SLEEPING")
    # Loft reactions: if an Isaac cue is still waiting (worker busy or restart), let her answer it here.
    # Claiming is atomic, so the reaction worker and this fallback never answer the same cue twice.
    loft_acted = False
    try:
        if cfg["autonomy_mode"] != "paused":
            _old_cues = world_sim.claim_cues(db_fn, limit=8, min_age_sec=6)
            if _old_cues:
                if sleeping:
                    world_sim.finish_cues(db_fn, [x.get("id") for x in _old_cues], "asleep")
                else:
                    _rr = run_loft_reaction(db_fn, settings, api_key=api_key_fn() if callable(api_key_fn) else "", now=now, cues=_old_cues)
                    if _rr.get("reacted") or _rr.get("followed"):
                        actions.append("loft_reaction")
                    if _rr.get("ok"):
                        loft_acted = True
    except Exception:
        pass

    iso_week = now.strftime("%Y-W%W")
    if now.hour == int(cfg["dream_hour"]) and now.weekday() == 6 and st.get("last_apt_week") != iso_week and os.path.exists("/usr/local/sbin/gracie-sys-update"):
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

    if cfg["autonomy_mode"] == "auto":
        at_interval = max(1, int(cfg.get("agent_turn_interval_min", 10) or 10))
        try:
            living_provider = mind_role_config(settings, "living")["provider"]
            cloud_ready = living_provider == "local" or bool(str(settings.get("turbo_base_url") or "").strip()) or bool(api_key_fn() if callable(api_key_fn) else "")
        except Exception:
            cloud_ready = False
        if not cloud_ready:
            at_interval = max(at_interval, 30)
        last_at = _parse_dt(st.get("last_agent_turn_at") or "")
        last_chat = _parse_dt(st.get("last_user_chat_at") or "")
        chat_free = (not last_chat) or ((now - last_chat).total_seconds() >= 180)
        ev_gap = max(30, int(cfg.get("event_wake_cooldown_sec", 120) or 120))
        ev_gap_ok = (not last_at) or ((now - last_at).total_seconds() >= ev_gap)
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
        # Step 4: one batch of wake-worthy events becomes one wake. Normal and urgent
        # events wake her; error events wait after a failed wake or inside their own
        # cooldown; the cooldown between wakes and the daily cap keep empty hours quiet.
        pending_evs = []
        try:
            pending_evs = wake.pending(db_fn, limit=wake.MAX_BATCH)
        except Exception:
            pending_evs = []
        last_wake_ok = str(st.get("last_wake_ok", "1")) not in ("0", "False", "false")
        error_ready = wake.error_cooldown_ready(st.get("last_error_wake_at") or "", now=now)
        eligible_evs = wake.select_eligible(pending_evs, last_wake_ok=last_wake_ok, error_ready=error_ready)
        event_cap = max(1, int(cfg.get("event_wake_daily_max", 24) or 24))
        event_cap_ok = wake.count_event_wakes_today(db_fn) < event_cap
        key = api_key_fn() if callable(api_key_fn) else ""
        turn_tool_kw = {}
        if callable(tool_runner_fn):
            turn_tool_kw = {"tool_runner_fn": tool_runner_fn, "tool_schemas_fn": tool_schemas_fn, "tool_text_fn": tool_text_fn}
        event_trigger = wake.trigger_for(eligible_evs)
        event_due = bool(budget_left and chat_free and eligible_evs and ev_gap_ok and event_cap_ok)
        acted = loft_acted

        def _fire_event_wake(from_sleep=False):
            _clear_wake_sleep(db_fn)
            if from_sleep:
                try:
                    life.end_sleep(db_fn, now=now)
                except Exception:
                    pass
            ok = False
            try:
                _res = run_agent_turn(db_fn, settings, api_key=key, ntfy_fn=ntfy_fn, trigger=event_trigger, **turn_tool_kw)
                ok = isinstance(_res, dict) and bool(_res.get("ok"))
                set_state(db_fn, "mind_state", "IDLE")
                if ok:
                    actions.append("event_wake")
                else:
                    log_autonomy(db_fn, "event_wake", "ERROR", f"count={len(eligible_evs)} trigger={event_trigger[:80]} result={str((_res or {}).get('error') or '')[:100]}")
                    set_state(db_fn, "last_wake_ok", "0")
            except Exception as e:
                log_autonomy(db_fn, "agent_turn", "ERROR", str(e)[:180])
                log_autonomy(db_fn, "event_wake", "ERROR", f"trigger={event_trigger[:80]}: {str(e)[:120]}")
                try:
                    set_state(db_fn, "last_wake_ok", "0")
                except Exception:
                    pass
            if ok:
                try:
                    log_autonomy(db_fn, "event_wake", "OK", f"count={len(eligible_evs)} trigger={event_trigger[:80]}")
                    if any(wake.is_error_event(e) for e in eligible_evs):
                        set_state(db_fn, "last_error_wake_at", now.strftime("%Y-%m-%d %H:%M:%S"))
                except Exception:
                    pass
            return ok

        if sleeping_at_start:
            # A wake-worthy event can wake her. Timed sleep and sleep-until-event make zero model calls.
            if event_due:
                if _fire_event_wake(from_sleep=True):
                    acted = True
        else:
            if event_due:
                if _fire_event_wake():
                    acted = True
            elif _in_dream_window(now, cfg.get("dream_hour", 3)) and st.get("last_dream_day") != today and st.get("last_dream_fail_day") != today:
                cap_st = cloud_cap_status(db_fn, settings)
                deep = mind_role_config(settings, "deep")
                if cap_st["capped"] and deep["provider"] == "cloud":
                    if st.get("last_dream_defer_day") != today:
                        set_state(db_fn, "last_dream_defer_day", today)
                        log_autonomy(db_fn, "dream", "DEFERRED", "daily cloud cap reached")
                        record_mind_feed(db_fn, trigger="dream", kind="dream", saw="nightly consolidation due", choice="dream deferred", why="daily cloud cap reached", result="deep mind waits; living can still fall back to local", next_wake=_next_wake_text(db_fn, settings), role="deep")
                    actions.append("dream_deferred")
                else:
                    try:
                        _dres = run_dream_cycle(db_fn, settings, api_key=key, now=now)
                        if isinstance(_dres, dict) and _dres.get("ok"):
                            actions.append("dream")
                            acted = True
                        else:
                            set_state(db_fn, "last_dream_fail_day", today)
                    except Exception as e:
                        log_autonomy(db_fn, "dream", "ERROR", str(e)[:180])
                        set_state(db_fn, "last_dream_fail_day", today)
            if (not acted) and _weekly_due(st, now, cfg.get("dream_hour", 3)):
                cap_st = cloud_cap_status(db_fn, settings)
                deep = mind_role_config(settings, "deep")
                if cap_st["capped"] and deep["provider"] == "cloud":
                    if st.get("last_weekly_defer_week") != iso_week:
                        set_state(db_fn, "last_weekly_defer_week", iso_week)
                        log_autonomy(db_fn, "weekly_review", "DEFERRED", "daily cloud cap reached")
                        record_mind_feed(db_fn, trigger="weekly_review", kind="weekly", saw="weekly review due", choice="weekly review deferred", why="daily cloud cap reached", result="deep mind waits; living can still fall back to local", next_wake=_next_wake_text(db_fn, settings), role="deep")
                    actions.append("weekly_deferred")
                else:
                    try:
                        _wres = run_weekly_review(db_fn, settings, api_key=key, now=now)
                        if isinstance(_wres, dict) and _wres.get("ok"):
                            actions.append("weekly_review")
                            acted = True
                        else:
                            set_state(db_fn, "last_weekly_fail_day", today)
                    except Exception as e:
                        log_autonomy(db_fn, "weekly_review", "ERROR", str(e)[:180])
                        set_state(db_fn, "last_weekly_fail_day", today)
            if not acted and budget_left and chat_free:
                next_at = _parse_dt(st.get("next_wake_at") or "")
                chosen = bool(st.get("next_wake_chosen"))
                if chosen and next_at:
                    at_due = now >= next_at
                    wake_trigger = "chosen_time"
                elif next_at:
                    at_due = now >= next_at
                    wake_trigger = "heartbeat_timer"
                else:
                    at_due = (not last_at) or ((now - last_at).total_seconds() >= at_interval * 60)
                    wake_trigger = "heartbeat_timer"
                if at_due:
                    _clear_wake_sleep(db_fn)
                    try:
                        run_agent_turn(db_fn, settings, api_key=key, ntfy_fn=ntfy_fn, trigger=wake_trigger, **turn_tool_kw)
                        set_state(db_fn, "mind_state", "IDLE")
                        actions.append(wake_trigger)
                    except Exception as e:
                        log_autonomy(db_fn, "agent_turn", "ERROR", str(e)[:180])
                    acted = True
            if not acted:
                due_loops = []
                ok_pro, _why = can_send_proactive(db_fn, settings, now=now)
                if ok_pro:
                    try:
                        due_loops = memory_mind.due_open_loops(db_fn, now=now)
                    except Exception:
                        due_loops = []
                if ok_pro and due_loops:
                    lp = due_loops[0]
                    try:
                        res = run_proactive_checkin(db_fn, settings, api_key=key, ntfy_fn=ntfy_fn, reason=f"open_loop: {lp['topic']}", force=False)
                        res = res if isinstance(res, dict) else {}
                        if res.get("sent"):
                            memory_mind.resolve_open_loop(db_fn, lp["id"])
                            actions.append("open_loop_followup")
                        if res.get("sent") or res.get("model_called") or res.get("engine"):
                            acted = True
                    except Exception as e:
                        log_autonomy(db_fn, "open_loop", "ERROR", str(e)[:180])
                elif ok_pro:
                    try:
                        res = run_proactive_checkin(db_fn, settings, api_key=key, ntfy_fn=ntfy_fn, reason="2h_proactive_pulse")
                        res = res if isinstance(res, dict) else {}
                        if res.get("sent"):
                            actions.append("proactive_sent")
                        if res.get("sent") or res.get("model_called") or res.get("engine"):
                            acted = True
                    except Exception as e:
                        log_autonomy(db_fn, "proactive", "ERROR", str(e)[:180])

    # 4. Critical outage alert (system safety alerts still push even if Isaac's door is closed)
    if down and st.get("last_down_alert") != ",".join(sorted(down)):
        set_state(db_fn, "last_down_alert", ",".join(sorted(down)))
        if cfg["autonomy_mode"] == "auto" and callable(ntfy_fn):
            ntfy_fn(settings, "Gracie", f"Oye — I see these containers down: {', '.join(down)}.")
        log_autonomy(db_fn, "watchdog", "ALERT", ",".join(down))
        world_sim.push_event(db_fn, "alert", f"Container(s) down: {', '.join(sorted(down))}", 1, source="alert", batch_key="down_alert")
        actions.append("down_alert")
    elif not down and st.get("last_down_alert"):
        set_state(db_fn, "last_down_alert", "")

    try:
        import error_log as _el
        _el.maybe_report_issue(db_fn, settings, version=version, now=now)
    except Exception:
        pass

    if paused:
        set_state(db_fn, "mind_state", "PAUSED")
    st_after = get_state_all(db_fn)
    sleeping_after = _is_sleeping(st_after, now)
    state_after = "PAUSED" if paused else ("SLEEPING" if sleeping_after else "IDLE")
    return {"ok": True, "state": state_after, "somatic": somatic, "fired_reminders": fired_reminders, "actions": actions,
            "door": get_door(db_fn), "sleeping": sleeping_after, "next_wake_at": st_after.get("next_wake_at") or "", "next_wake": _next_wake_text(db_fn, settings)}


def autonomy_status(db_fn, settings, version="6.0.0"):
    st = get_state_all(db_fn)
    cfg = get_autonomy_config(settings)
    journal_closed = False
    try:
        journal_closed = bool(soul.journal_is_closed(db_fn))
    except Exception:
        journal_closed = False
    with db_fn() as c:
        logs = [dict(r) for r in c.execute("SELECT id, kind, decision, detail, created_at FROM autonomy_log ORDER BY id DESC LIMIT 20").fetchall()]
        diaries = [] if journal_closed else [dict(r) for r in c.execute("SELECT id, day, summary, mood, created_at FROM diary_entries ORDER BY id DESC LIMIT 7").fetchall()]
    mind = memory_mind.mind_summary(db_fn)
    door = get_door(db_fn)
    roles = {"living": mind_role_config(settings, "living"), "deep": mind_role_config(settings, "deep")}
    cap = cloud_cap_status(db_fn, settings)
    feed = get_mind_feed(db_fn, limit=30)
    pending_wake = []
    try:
        pending_wake = wake.pending(db_fn, limit=wake.MAX_BATCH)
    except Exception:
        pass
    return {
        "version": version,
        "config": cfg,
        "wake_events": pending_wake,
        "event_wakes_today": wake.count_event_wakes_today(db_fn),
        "event_wake_daily_max": int(cfg.get("event_wake_daily_max", 24) or 24),
        "last_wake_ok": str(st.get("last_wake_ok", "1")) not in ("0", "False", "false"),
        "quiet_now": is_quiet_hours(datetime.now(), cfg.get("quiet_start", "22:00"), cfg.get("quiet_end", "08:00")),
        "door": door,
        "door_open": door == "open",
        "door_label": "Open to talk" if door == "open" else "Not now",
        "sleeping": _is_sleeping(st, datetime.now()),
        "sleep_until_event": bool(st.get("sleep_until_event")),
        "next_wake_at": st.get("next_wake_at") or "",
        "next_wake": _next_wake_text(db_fn, settings),
        "next_wake_chosen": bool(st.get("next_wake_chosen")),
        "roles": roles,
        "cloud_cap": cap,
        "feed": feed,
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
        "projects": life.list_projects(db_fn, status="all", limit=12),
        "project_wants": life.projects_brief(db_fn),
        "timeline": life.list_timeline(db_fn, limit=20),
        "live_state": life.get_live_state(db_fn),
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

    body_th = None
    try:
        body_th = life.start_body_clock(db_fn, interval_sec=1)
    except Exception:
        pass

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
                if body_th is not None and getattr(body_th, "stop_event", None) is not None:
                    body_th.stop_event.set()
            except Exception:
                pass
            try:
                os.close(lock_fd)
            except Exception:
                pass
    th = threading.Thread(target=_loop, name="gracie-heartbeat", daemon=True)
    th.start()
    return th


def start_body_clock(db_fn, interval_sec=1):
    """Start the one-second zero-model body clock beside the heartbeat loop."""
    return life.start_body_clock(db_fn, interval_sec=interval_sec)
