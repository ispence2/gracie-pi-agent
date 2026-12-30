#!/usr/bin/env python3
"""Gracie v4.2.0 — Local Ollama 3B/4B Model Guardrails & Smart Scaffolding.

Keeps small local models (qwen2.5:3b, llama3.2:3b, qwen3:4b) accurate and on-track:
1. Deterministic script-first intent pre-router (executes clear live tools in Python
   before the 3B/4B model speaks, feeding it verified facts instead of trusting tool JSON).
2. Strict JSON extractor & auto-repair (strips <think>, markdown fences, trailing commas).
3. Context window & prompt budgeter (keeps 3B/4B focused on recent turns + top facts).
4. Sampling tuner & output sanitizer (strips <think> leakage, prevents repetition loops).
"""
import inspect
import json
import re


def strip_think_tags(text):
    """Remove Qwen3/DeepSeek <think>...</think> reasoning leakage."""
    if not text:
        return ""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    # Handle unclosed <think> if model hit token limit mid-thought
    if "<think>" in cleaned.lower():
        cleaned = re.split(r"<think>", cleaned, maxsplit=1, flags=re.I)[0]
    return cleaned.strip()


def parse_llm_json(raw, required_keys=None, defaults=None):
    """Robustly extract & repair JSON from small local models or Gemini."""
    base = dict(defaults or {})
    if not raw or not isinstance(raw, str):
        return base
    txt = strip_think_tags(raw)
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip(), flags=re.I)
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        return base
    blob = m.group(0)
    # Repair common local-LLM JSON mistakes: trailing commas before } or ]
    blob = re.sub(r",\s*([}\]])", r"\1", blob)
    try:
        parsed = json.loads(blob)
    except Exception:
        return base
    if not isinstance(parsed, dict):
        return base
    merged = dict(base)
    merged.update(parsed)
    for k in (required_keys or ()):
        if k not in merged:
            merged[k] = base.get(k)
    return merged


def tuned_local_options(base_opts=None):
    """Keep small 3B/4B models coherent without looping or rambling."""
    opts = dict(base_opts or {})
    opts.setdefault("temperature", 0.7)
    opts.setdefault("top_p", 0.9)
    opts["repeat_penalty"] = max(float(opts.get("repeat_penalty") or 1.12), 1.12)
    opts.setdefault("num_ctx", 8192)
    return opts


_DYNAMIC_MARKERS = (
    "[VERIFIED LIVE DATA",
    "Relevant memories:",
    "Active open loops",
    "[SOMATIC",
    "Recent chat recall",
)


def prepare_local_messages(messages, max_turns=8, max_system_chars=3200, max_chat_chars=None):
    """Budget context for 3B/4B local models while NEVER slicing off live memory/tool blocks."""
    if not messages:
        return []
    sys_msgs = [dict(m) for m in messages if m.get("role") == "system"]
    chat_msgs = [dict(m) for m in messages if m.get("role") != "system"]
    if sys_msgs:
        full = sys_msgs[0].get("content") or ""
        if len(full) > max_system_chars:
            # Find earliest dynamic tail marker so live data, memories & open loops survive intact
            cut = min((full.find(mk) for mk in _DYNAMIC_MARKERS if full.find(mk) != -1), default=-1)
            if cut != -1:
                tail = full[cut:]
                keep_head = max(400, max_system_chars - len(tail) - 4)
                head = full[:cut][:keep_head]
                full = head + "\n\n" + tail
            else:
                full = full[:max_system_chars]
        sys_msgs[0]["content"] = full
        sys_msgs = sys_msgs[:1]
    if max_turns and len(chat_msgs) > max_turns:
        chat_msgs = chat_msgs[-max_turns:]
    if max_chat_chars:
        total = sum(len(m.get("content") or "") for m in chat_msgs)
        while len(chat_msgs) > 2 and total > max_chat_chars:
            total -= len(chat_msgs[0].get("content") or "")
            chat_msgs.pop(0)
        while len(chat_msgs) > 2 and chat_msgs[0].get("role") == "tool":
            chat_msgs.pop(0)
    return sys_msgs + chat_msgs


def sanitize_local_output(text):
    """Strip <think> leakage and collapse accidental 3B/4B sentence repetition loops."""
    t = strip_think_tags(text or "")
    # Collapse 3+ identical consecutive lines
    lines = t.splitlines()
    out, prev, streak = [], None, 0
    for ln in lines:
        norm = ln.strip().lower()
        if norm and norm == prev:
            streak += 1
            if streak >= 2:
                continue
        else:
            prev, streak = norm, 0
        out.append(ln)
    return "\n".join(out).strip()


def preroute_local_tools(user_text, settings, db_fn, vitals_fn=None, abilities_mod=None, web_search_fn=None):
    """Deterministic script-first router for local Ollama models.

    Runs clear, unambiguous tools in Python before the 3B/4B model replies,
    returning (context_block, ran_tools) so the model speaks from verified data.
    """
    q = (user_text or "").strip()
    low = q.lower()
    if not q:
        return "", []

    facts = []
    ran = []

    # 1. Pi vitals / hardware health
    if callable(vitals_fn) and re.search(r"\b(pi|blackpi|cpu|ram|memory|temp|temperature|disk|uptime|vitals|how are you running)\b", low):
        try:
            v = vitals_fn()
            facts.append(f"LIVE PI VITALS: {json.dumps(v, default=str)[:500]}")
            ran.append("pi_vitals")
        except Exception:
            pass

    if abilities_mod is None:
        try:
            import abilities as abilities_mod
        except Exception:
            abilities_mod = None

    if abilities_mod is not None:
        # 2. Jellyfin wake / sleep / status
        if "jellyfin" in low and re.search(r"\b(wake|start|turn on|sleep|stop|turn off|status|running)\b", low):
            act = "status"
            if re.search(r"\b(wake|start|turn on)\b", low):
                act = "wake"
            elif re.search(r"\b(sleep|stop|turn off)\b", low):
                act = "sleep"
            try:
                res = abilities_mod.jellyfin_power(act)
                facts.append(f"JELLYFIN POWER ({act}): {json.dumps(res)}")
                ran.append(f"jellyfin_power:{act}")
            except Exception:
                pass

        # 3. Docker container stats
        if re.search(r"\b(docker|containers?|services? running|immich|adguard|vaultwarden)\b", low) and "jellyfin" not in low:
            try:
                ds = abilities_mod.docker_stats()
                facts.append(f"DOCKER STATS: {json.dumps(ds)[:600]}")
                ran.append("docker_stats")
            except Exception:
                pass

        # 4. Reminders / lists read
        if re.search(r"\b(my reminders|what reminders|upcoming reminders|show reminders)\b", low):
            try:
                rm = abilities_mod.manage_reminders(db_fn, action="list")
                facts.append(f"REMINDERS: {json.dumps(rm)[:500]}")
                ran.append("reminders_list")
            except Exception:
                pass

    # 5. Explicit web search (works with or without abilities_mod)
    m_search = re.match(r"^(?:search|google|look up)\s+(?:for\s+)?(.{3,160})$", q, re.I)
    if m_search:
        try:
            ws_fn = web_search_fn or getattr(abilities_mod, "web_search", None)
            if not callable(ws_fn):
                # abilities has google_ai_search; the chat tool `web_search` lives in server.web_search.
                import server as _srv
                ws_fn = getattr(_srv, "web_search", None)
            if callable(ws_fn):
                params = inspect.signature(ws_fn).parameters
                term = m_search.group(1).strip()
                if "settings" in params:
                    ws = ws_fn(term, settings=settings)
                elif "max_results" in params:
                    ws = ws_fn(term, max_results=5)
                else:
                    ws = ws_fn(term)
                facts.append(f"WEB SEARCH: {json.dumps(ws, default=str)[:700]}")
                ran.append("web_search")
        except Exception:
            pass

    if not facts:
        return "", []
    block = (
        "[VERIFIED LIVE DATA FROM BLACKPI2 — answer naturally using these exact facts; do not invent numbers:]\n"
        + "\n".join(facts)
    )
    return block, ran


_TOOL_HINTS = {
    "web_search": ("search", "google", "look up", "news", "price", "latest", "who is", "what is", "weather"),
    "cli_browse": ("http://", "https://", "url", "website", "webpage", "read this link", "browse"),
    "fetch_page": ("http://", "https://", "fetch", "article", "webpage"),
    "get_apps": ("apps", "app status", "immich", "jellyfin", "vaultwarden", "home assistant", "adguard"),
    "get_tailnet": ("tailnet", "tailscale", "devices", "taildrop"),
    "get_maid_status": ("maid", "maid bot", "sorter"),
    "get_containers": ("containers", "list containers", "docker ps", "container names", "what containers"),
    "get_container_logs": ("container logs", "docker logs", "logs"),
    "restart_container": ("restart", "restart container", "reboot container", "restart docker", "restart jellyfin", "restart immich", "restart vaultwarden"),
    "kb_search": ("knowledge base", "kb", "notes", "lore", "documents", "study", "story bible", "characters", "canon"),
    "kb_read_doc": ("read doc", "read document", "full text", "story bible", "lore bible", "entire document", "whole document", "chapter", "series"),
    "kb_save": ("save this note", "save to knowledge", "learn this", "study note"),
    "save_skill": ("teach you", "playbook", "save a skill", "new skill", "remember how", "from now on", "step by step"),
    "search_media": ("search media", "search youtube", "find song", "find video", "search music", "song options", "video options", "look up song", "look up video"),
    "download_media": ("download", "download song", "download video", "download music", "mp3", "save song", "save video", "queue download"),
    "download_status": ("download status", "download progress", "downloads", "download job", "queued download"),
    "routines": ("routine", "routines", "run routine", "scheduled routine", "health check routine", "morning health"),
    "manage_reminders": ("remind", "reminder", "alarm", "tomorrow", "later"),
    "manage_lists": ("list", "todo", "to-do", "shopping", "groceries", "checklist"),
    "get_work_schedule": ("shift", "schedule", "work", "family dollar", "off day", "hours"),
    "jellyfin_power": ("jellyfin", "wake jellyfin", "sleep jellyfin", "stop jellyfin", "start jellyfin"),
    "jellyfin_search": ("jellyfin", "movie", "movies", "show", "watch", "library"),
    "docker_stats": ("docker", "container", "immich", "vaultwarden", "services"),
    "adguard_control": ("adguard", "dns", "adblock", "blocklist"),
    "home_assistant": ("light", "lights", "thermostat", "lamp", "switch", "home assistant", "sensor"),
    "usb_read_file": ("file", "usb", "usbdata", "read file", "open file"),
    "usb_write_file": ("save file", "write file", "create file", "usbdata"),
    "list_files": ("list files", "folder", "directory", "usbdata"),
    "run_python": ("calculate", "python", "script", "math", "convert", "compute"),
    "net_diag": ("ping", "network", "dns", "tailscale", "wifi", "ip address"),
    "system_updates": ("update", "upgrade", "apt", "packages", "patches"),
    "propose_to_builder": ("builder", "grok bot", "request", "queue", "suggestion", "upgrade idea", "feature idea"),
    "write_journal_entry": ("journal", "diary", "write down", "how you feel", "what you think of me", "personal space"),
    "self_diagnose": ("debug", "diagnose", "pdt", "logs", "bug", "bugs", "errors", "broken", "self check", "check logs"),
    "world_interact": ("loft", "world", "room", "cafecito", "balcony", "synth", "gift", "sticky note", "lighting", "decorate", "buy", "shop", "catalog", "catalogue", "sparks", "spend", "craft", "build", "rearrange", "crazy", "features", "clock", "wall", "get", "make", "put", "place", "hang", "search", "browse", "workshop", "workbench", "item", "furniture", "tv", "channel", "book", "read", "song", "track", "music", "computer", "watch", "inventory", "inventories", "shelf", "crate", "pantry", "snack", "keepsake", "store", "stash", "arcade", "game", "paddle", "cartridge", "cabinet", "play together", "high score"),
    "evolve_my_traits": ("trait", "personality", "evolve", "style", "who you are"),
    "evolve_soul_file": ("soul file", "soul", "my values", "my origin", "my voice", "chapter", "commitment"),
    "inspect_my_github": ("github", "repo", "commit", "commits", "source code", "changelog"),
    "inspect_my_ui": ("ui", "interface", "colors", "theme", "oled", "violet", "amber", "how do you look"),
    "get_vitals": ("pi", "cpu", "ram", "temp", "temperature", "disk", "uptime", "vitals"),
    "memory_save": ("remember", "save this", "don't forget"),
    "search_past_chats": ("earlier", "yesterday", "last week", "we talked about", "past chat", "remember when",
                          "recall", "other chat", "previous chat", "chats ago", "what did we talk"),
}

# Core tools stay visible on every local turn. Hiding memory and self-state tools behind
# keyword guesses made small models skip real calls on normal conversation turns.
CORE_LOCAL_TOOLS = ("memory_save", "write_journal_entry", "get_vitals")


TOOL_ALIASES = {
    "remember": "memory_save", "remember_fact": "memory_save", "save_memory": "memory_save",
    "add_memory": "memory_save", "memory_add": "memory_save", "store_memory": "memory_save",
    "get_pi_vitals": "get_vitals", "pi_vitals": "get_vitals",
    "write_journal": "write_journal_entry", "journal_entry": "write_journal_entry",
    "search_knowledge": "kb_search", "search_kb": "kb_search",
    "search_web": "web_search", "web_lookup": "web_search",
    "list_memories": "search_past_chats",   # legacy quick-tool name; no list tool in chat
    "list_containers": "get_containers", "get_containers_list": "get_containers",
    "list_routines": "routines", "get_pi_vitals": "get_vitals", "get_maid_bot_status": "get_maid_status",
}


def normalize_tool_name(name):
    n = str(name or "").strip()
    return TOOL_ALIASES.get(n.lower(), n)


def model_uses_thinking(model_name):
    """True for local Ollama models that reason before answering (Qwen3, DeepSeek-R1, etc.)."""
    m = str(model_name or "").lower()
    return bool(re.search(r"qwen3|qwq|deepseek-r1|deepseek_r1|gpt-oss|magistral|reasoning|thinking|phi-4-reasoning|glm-4\.5|o1|o3", m))


def prune_tools_for_local(user_text, tools, max_tools=6):
    """Keep core memory/self tools, then add hint-matched or named tools for this turn."""
    if not tools:
        return []
    low = (user_text or "").lower()
    by_name, order = {}, []
    for t in tools:
        fn = (t.get("function") or {}).get("name") or t.get("name") or ""
        if fn and fn not in by_name:
            by_name[fn] = t
            order.append(fn)
    picked, seen = [], set()
    for fn in CORE_LOCAL_TOOLS:
        if fn in by_name:
            picked.append(by_name[fn])
            seen.add(fn)
            if len(picked) >= max_tools:
                return picked
    for fn in order:
        if fn in seen:
            continue
        hints = _TOOL_HINTS.get(fn)
        named = fn.lower() in low
        if named or (hints and low and any(h in low for h in hints)):
            picked.append(by_name[fn])
            seen.add(fn)
            if len(picked) >= max_tools:
                break
    return picked


_LOFT_ROLEPLAY_RE = re.compile(
    r"(?i)\b(?:just (?:bought|crafted|built|made|placed|mounted|brewed|switched|cycled)|"
    r"officially (?:built|crafted|bought|mounted|placed)|"
    r"fired up the soldering|soldering iron is hot|put together a|mounted on the wall|"
    r"cycled the loft lighting|switched the (?:loft )?lights|spent \d+ sparks|dropped \d+ sparks|"
    r"is (?:now )?(?:built|crafted|mounted|placed) (?:on|in|at) (?:the|my) (?:wall|desk|loft|apartment|couch|balcony)|"
    r"(?:just |i )?(?:used|switched on|turned on|turned off|switched off|played|watched|brewed|poured|picked up|opened|sat on|lay on|laid on|walked to|went to|moved to)\s+"
    r"(?:the |my |a )?(?:terminal|computer|tv|television|turntable|vinyl|espresso|espresso machine|couch|bed|cafecito|balcony|synth|workbench|loft)\b"
    r"|(?:just )?made (?:myself )?(?:a |some )?(?:coffee|cafecito|espresso)\b"
    r"|(?:just )?sat (?:down )?(?:on|in) (?:the |my )?(?:couch|bed|chair)\b"
    r"|(?:just )?lay (?:down )?(?:on|in) (?:the |my )?bed\b)\b"
)

def detect_loft_roleplay(reply_text, tools_used):
    """Return True if Gracie claimed she modified her 2D loft without calling world_interact."""
    if not reply_text:
        return False
    used = set(tools_used or ())
    if "world_interact" in used:
        return False
    return bool(_LOFT_ROLEPLAY_RE.search(reply_text))


_FORCE_LOFT_USER_RE = re.compile(
    r"(?i)\b(?:build|craft|invent|buy|purchase|brew|make)\s+(?:the|a|an|that|yourself|you)?\s*(?:clock|nixie|cafecito|coffee|arcade|cat|bed|lamp|poster|vinyl|synth|pdt|mirror|rug|bookshelf|fridge|hammock|telescope|koi|guitar|candle|lights|tape|box|crown|plant|bonsai|item|something|anything|custom)\b|"
    r"\b(?:switch|cycle|turn|change|watch|read|play|spin|open|use|check)\s+(?:on\s+)?(?:the\s+|your\s+|a\s+)?(?:loft\s+)?(?:lights|lighting|music|synth|tv|channel|song|track|vinyl|book|computer|clock)\b"
)

def wants_forced_loft_tool(user_text):
    return bool(user_text and _FORCE_LOFT_USER_RE.search(user_text))


_MEMORY_WORTHY_RE = re.compile(
    r"(?i)\b(?:my favou?rite|i (?:really )?(?:like|love|hate|prefer)|i(?:'m| am) (?:allergic|from|born)|"
    r"my (?:birthday|anniversary|dog|cat|pet|kids?|wife|husband|partner|job|shift)|call me|"
    r"i work (?:at|for)|remember (?:that|this)|don'?t forget|make a note|note that|keep in mind)\b"
)


def is_memory_worthy(user_text):
    return bool(user_text and _MEMORY_WORTHY_RE.search(user_text))


_STATUS_CLAIMS = (
    ("get_vitals", r"\b(?:i|i just) (?:checked|looked at|tested|verified) (?:your |the )?(?:pi|blackpi2|vitals|cpu|temperature|ram|system health|hardware)\b"),
    ("get_apps", r"\b(?:i|i just) (?:checked|looked at|verified) (?:on )?(?:all (?:of )?)?(?:your |the )?(?:apps|containers|homelab|services)\b"),
    ("get_work_schedule", r"\b(?:i|i just) (?:checked|looked at|verified) (?:your |the )?(?:work )?(?:schedule|shift|hours)\b"),
    ("kb_search", r"\b(?:i|i just) (?:checked|searched|looked at|verified) (?:your |the )?(?:notes|knowledge base|kb|lore|documents)\b"),
    ("get_tailnet", r"\b(?:i|i just) (?:checked|looked at|verified) (?:your |the )?(?:tailnet|tailscale|devices)\b"),
    ("list_files", r"\b(?:i|i just) (?:checked|listed|looked at|verified) (?:your |the )?(?:files|usb|folders)\b"),
    ("get_maid_status", r"\b(?:i|i just) (?:checked|looked at|verified) (?:maid bot|the maid bot)\b"),
    ("search_past_chats", r"\b(?:i|i just) (?:checked|searched|looked at) (?:our |your )?(?:past chats?|earlier chats?|old messages?)\b"),
    ("web_search", r"\b(?:i|i just) (?:searched (?:the web|online)|looked (?:it|that|this)? ?up|googled|checked online|found online)\b"),
    ("manage_reminders", r"\b(?:i|i just) (?:set|made|created|added|scheduled) (?:a |your )?reminder\b"),
    ("manage_lists", r"\b(?:i|i just) (?:added (?:that|it|this)? ?to|updated) (?:the |your )?(?:list|shopping list|todo)\b"),
    ("download_media", r"\b(?:i|i just) (?:downloaded|started downloading|queued) (?:the )?(?:song|video|track|audio)\b"),
    ("propose_to_builder", r"\b(?:i|i just) (?:submitted|sent|added|queued) (?:that |a |your )?(?:builder )?(?:request|idea)\b"),
    ("evolve_my_traits", r"\b(?:i|i just) (?:evolved|updated|changed|added) (?:a |my )?(?:trait|personality)\b"),
)
_MEMORY_CLAIM_RES = (
    re.compile(r"(?i)\bi(?:'ll| will| am going to|'m going to) remember (?:that|this|it)\b"),
    re.compile(r"(?i)\b(?:saved|stored|committed|noted|added|kept) (?:that|this|it)? ?(?:to|in|into) (?:my )?memor(?:y|ies)\b"),
    re.compile(r"(?i)\bi(?:'ve| have)? (?:just )?(?:saved|stored|committed|noted|added|kept) (?:that|this|it)\b"),
)
_JOURNAL_CLAIM_RE = re.compile(
    r"(?i)\b(?:i(?:'ve| have)? (?:just )?(?:wrote|written|saved|added|committed|logged) (?:that|this|it|a journal entry|an entry)? ?(?:in|to) my journal|"
    r"wrote (?:that|this|it)? ?in my journal|journal entry (?:saved|written|added))\b"
)
_GENERIC_TOOL_CLAIM_RE = re.compile(
    r"(?i)\b(?:i (?:just )?(?:ran|called|used) (?:the |a )?tool|the tool (?:returned|shows|says)|tool output shows)\b"
)


def tool_claim_guard(reply_text, tools_used, user_text=""):
    """Return a corrective message when she claims a tool action that did not run."""
    txt = reply_text or ""
    if not txt.strip():
        return ""
    used = set(tools_used or ())
    past = re.search(r"(?i)\b(?:earlier|yesterday|last night|last week|before|previously)\b", txt)
    for tool_name in ("world_interact", "memory_save", "write_journal_entry"):
        if tool_name in used:
            continue
        if tool_name == "world_interact" and detect_loft_roleplay(txt, used):
            return ("You claimed you performed a real Loft action or used an item WITHOUT calling world_interact. "
                    "Call world_interact now with the exact action and item key (use browse_catalog or browse_workshop first "
                    "if you need the key) so it actually happens in SQLite. Then confirm only what the result says.")
        if tool_name == "memory_save" and any(rx.search(txt) for rx in _MEMORY_CLAIM_RES) and not past:
            return ("You claimed or promised to remember something, but memory_save did not run this turn. "
                    "Call memory_save now with one clear standalone sentence containing the lasting fact from the conversation. "
                    "Never print tool JSON in chat.")
        if tool_name == "write_journal_entry" and _JOURNAL_CLAIM_RE.search(txt) and not past:
            return ("You claimed you wrote or saved a journal entry, but write_journal_entry did not run this turn. "
                    "Call write_journal_entry now with a title, the entry, about, and mood. Never print tool JSON in chat.")
    for tool_name, pattern in _STATUS_CLAIMS:
        if tool_name not in used and not past and re.search(pattern, txt, re.I):
            return ("You claimed you checked live data, but %s did not run this turn. Call %s now, read the real result, "
                    "and answer only from what it returned. Never invent live values." % (tool_name, tool_name))
    if not used and _GENERIC_TOOL_CLAIM_RE.search(txt):
        return ("You said you used a tool, but no tool ran this turn. If a tool is needed, call the exact tool now and use its "
                "real result. If it is not needed, correct the reply honestly without claiming a tool ran.")
    return ""
