"""Gracie v3.0.0 — Modular Abilities Engine (Google AI Mode Search, CLI Browser, Scoped Studio,
Sandboxed Python, Reminders & Lists, Homelab/HA/Jellyfin/AdGuard, Audit Log, iPhone Shortcuts).

Zero always-on background RAM bloat: every ability executes on demand with strict timeouts,
path jails, allowlists, 3-tier safety classification, and SQLite audit logging.
"""
import base64
import html as _html
import importlib.util
import ipaddress
import json
import os
import re
import resource
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None

USB_STUDIO_ROOT = "/mnt/usbdata/files"
MAX_STUDIO_BYTES = 2 * 1024 * 1024
LYNX_BIN = shutil.which("lynx") or "/usr/bin/lynx"


def _load_pdt():
    """Import pdt.py even when the app runs with a different working directory or sys.path."""
    try:
        import pdt as module
        return module
    except ModuleNotFoundError:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdt.py")
        if not os.path.isfile(path):
            raise
        spec = importlib.util.spec_from_file_location("pdt", path)
        if spec is None or spec.loader is None:
            raise
        module = importlib.util.module_from_spec(spec)
        sys.modules["pdt"] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop("pdt", None)
            raise
        return module

def as_bool(v, default=False):
    """Parse tool boolean args safely: "false"/"0"/"no"/"off"/"" are False, not truthy strings."""
    if v is None:
        return bool(default)
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    s = str(v).strip().lower()
    if s in ("1", "true", "yes", "y", "on"):
        return True
    if s in ("0", "false", "no", "n", "off", "", "none", "null"):
        return False
    return bool(default)


ABILITY_TIERS = {
    "cli_browse": "read",
    "usb_read_file": "read",
    "usb_write_file": "write",
    "run_python": "read",
    "manage_reminders": "write",
    "manage_lists": "write",
    "docker_stats": "read",
    "net_diag": "read",
    "home_assistant": "write",
    "jellyfin_search": "read",
    "adguard_control": "write",
    "system_updates": "write",
    "jellyfin_power": "write",
    "inspect_my_ui": "read",
    "inspect_my_github": "read",
    "propose_to_builder": "write",
    "evolve_my_traits": "write",
    "evolve_soul_file": "write",
    "write_journal_entry": "write",
    "world_interact": "write",
    "self_diagnose": "read",
}

# Abilities that require a Settings -> Tool Permissions switch. This is the one
# source of truth for ability permissions: dispatch_ability enforces it, and
# server.AGENT_PERM reuses it for the model tool path.
ABILITY_PERM = {
    "cli_browse": "web_access",
    "usb_read_file": "usb_and_maidbot",
    "usb_write_file": "usb_and_maidbot",
    "run_python": "run_python",
    "docker_stats": "docker_inspect",
    "net_diag": "pi_vitals",
    "jellyfin_power": "docker_restart",
}


def _fn(name, desc, props=None, req=None):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": desc,
            "parameters": {"type": "object", "properties": props or {}, "required": req or []},
        },
    }


ABILITY_SCHEMAS = [
    _fn(
        "cli_browse",
        "Fast headless CLI browser (Lynx + BeautifulSoup, zero GUI): read clean text, extract clickable links, or extract tables from any public URL.",
        {
            "url": {"type": "string", "description": "full http(s) URL to browse"},
            "mode": {"type": "string", "enum": ["read", "links", "tables", "lynx"], "description": "read (default), links, tables, or lynx"},
            "max_chars": {"type": "integer", "description": "max characters to return (default 6000, max 16000)"},
        },
        ["url"],
    ),
    _fn(
        "usb_read_file",
        "Read a text, Markdown, JSON, CSV, or code file inside __OWNER__'s USB studio (/mnt/usbdata/files).",
        {"path": {"type": "string", "description": "relative path inside /mnt/usbdata/files"}},
        ["path"],
    ),
    _fn(
        "usb_write_file",
        "Create, overwrite, or append a Markdown/text/notes file inside __OWNER__'s USB studio (/mnt/usbdata/files). Great for lore bibles, study notes, and scripts.",
        {
            "path": {"type": "string", "description": "relative path inside /mnt/usbdata/files, e.g. 'Notes/shift-checklist.md'"},
            "content": {"type": "string", "description": "text content to write"},
            "append": {"type": "boolean", "description": "true to append instead of overwrite (default false)"},
        },
        ["path", "content"],
    ),
    _fn(
        "run_python",
        "Run a short sandboxed Python 3 snippet (8s timeout, 256MB RAM cap, isolated temp dir) for math, data parsing, conversions, or code verification.",
        {"code": {"type": "string", "description": "Python 3 code to execute; print the result to stdout"}},
        ["code"],
    ),
    _fn(
        "manage_reminders",
        "Create, list, or complete __OWNER__'s personal reminders and timers (stored in SQLite, with optional ntfy push).",
        {
            "action": {"type": "string", "enum": ["add", "list", "complete", "delete"], "description": "action to take"},
            "title": {"type": "string", "description": "reminder text (for add)"},
            "due_at": {"type": "string", "description": "optional due time, e.g. '2026-12-26 09:00'"},
            "id": {"type": "integer", "description": "reminder id (for complete/delete)"},
        },
        ["action"],
    ),
    _fn(
        "manage_lists",
        "Manage __OWNER__'s named lists (groceries, Hot Wheels hunts, shift tasks, packing): add, list, check off, or remove items.",
        {
            "action": {"type": "string", "enum": ["list", "add", "check", "remove"], "description": "action to take"},
            "list_name": {"type": "string", "description": "list name, e.g. 'groceries', 'hot-wheels', 'todo'"},
            "item": {"type": "string", "description": "item text (for add)"},
            "id": {"type": "integer", "description": "item id (for check/remove)"},
        },
        ["action"],
    ),
    _fn(
        "docker_stats",
        "Live per-container CPU %, memory usage, and network/block I/O across all running Docker containers on __DEVICE__.",
    ),
    _fn(
        "net_diag",
        "Run allowlisted read-only network diagnostics on __DEVICE__ (ping, dns lookup, tailscale status, listening ports).",
        {
            "check": {"type": "string", "enum": ["ping", "dns", "tailscale", "ports"], "description": "which diagnostic to run"},
            "target": {"type": "string", "description": "hostname or IP for ping/dns (e.g. 'google.com' or '1.1.1.1')"},
        },
        ["check"],
    ),
    _fn(
        "home_assistant",
        "Inspect or control smart-home devices and scenes via local Home Assistant on __DEVICE__ (requires ha_token in Settings).",
        {
            "action": {"type": "string", "enum": ["states", "state", "call_service"], "description": "read states or call a service"},
            "entity_id": {"type": "string", "description": "e.g. 'light.bedroom'"},
            "domain": {"type": "string", "description": "service domain, e.g. 'light', 'switch', 'scene'"},
            "service": {"type": "string", "description": "service name, e.g. 'turn_on', 'turn_off', 'toggle'"},
        },
        ["action"],
    ),
    _fn(
        "jellyfin_search",
        "Search __OWNER__'s local Jellyfin media library on __DEVICE__ for movies, shows, or music (uses optional jellyfin_key in Settings).",
        {
            "query": {"type": "string", "description": "title or keyword to search for"},
            "limit": {"type": "integer", "description": "max items (default 10)"},
        },
        ["query"],
    ),
    _fn(
        "adguard_control",
        "Check AdGuard Home DNS stats or pause/resume ad-blocking on __DEVICE__ (uses optional adguard_auth in Settings).",
        {
            "action": {"type": "string", "enum": ["status", "stats", "pause", "resume"], "description": "action to take"},
        },
        ["action"],
    ),
    _fn(
        "system_updates",
        "Check for pending Raspberry Pi OS apt package updates or run a safe non-interactive sudo upgrade (preserves configs, cleans cache, reports if reboot is needed).",
        {"action": {"type": "string", "enum": ["check", "upgrade"], "description": "check (default) or upgrade"}},
        ["action"],
    ),
    _fn(
        "propose_to_builder",
        "Queue a feature request, UI tweak, bug report, or self-upgrade idea for Grok Bot (your builder), or list pending requests & builder replies.",
        {"action": {"type": "string", "enum": ["add", "list"], "description": "add or list"}, "title": {"type": "string", "description": "Short title of the request"}, "category": {"type": "string", "description": "ui, feature, bug, memory, voice, or autonomy"}, "spec": {"type": "string", "description": "Detailed spec of what you want built"}, "priority": {"type": "integer", "description": "1 (low) to 5 (high)"}},
        ["action"],
    ),
    _fn(
        "self_diagnose",
        "Use your handheld Diagnostic PDT (buy or craft diagnostic_pdt in your loft first!) for a read-only whole-Pi scan: her app, mind daemon, updater and Maid Bot logs; system-wide journal and kernel errors; failed systemd units; Docker containers; disk, memory and load; Pi CPU heat and power throttling; her central error_log; failed tool calls; autonomy and wake errors. Every scan is saved in her PDT log (action='history' lists past scans and open issues). Never edits code. Set auto_queue=true to file or update one bug ticket per problem area in Grok Bot's Builder Queue.",
        {"action": {"type": "string", "enum": ["scan", "history"], "description": "scan (default) runs a fresh whole-Pi scan; history lists recent scans, open issues, and recently resolved issues"}, "auto_queue": {"type": "boolean", "description": "If true, file or update one bug ticket per problem area (critical/error findings) in builder_requests for Grok Bot"}, "focus": {"type": "string", "description": "Optional area: all, app, services, logs, system, kernel, hardware, storage, docker, tools, or autonomy"}, "limit": {"type": "integer", "description": "How many past scans to return for action='history' (1-30)"}},
        [],
    ),
    _fn(
        "world_interact",
        "Live in and customize your 2D Loft Apartment: move_to, brew_cafecito, toggle_music, cycle_lighting, drop_gift, leave_note, buy_item (Loft Catalog), craft_item (workshop recipes OR freeform custom inventions with any name/icon/room/note), move_item (to a tile cell with gx/gy, or to a room), use_appliance, browse_catalog, browse_workshop, use_device (tv, music, book, computer, clock), or go through your loft inventories (browse_inventory, use_inventory, store_item, take_item). You can also play the real co-op arcade game Neon Paddle with Isaac and report the score with arcade_score.",
        {"action": {"type": "string", "enum": ["move_to", "brew_cafecito", "toggle_music", "cycle_lighting", "drop_gift", "leave_note", "buy_item", "craft_item", "move_item", "use_appliance", "browse_catalog", "browse_workshop", "use_device", "browse_inventory", "use_inventory", "store_item", "take_item", "arcade_score"]}, "room": {"type": "string", "enum": ["desk", "cafecito", "synth", "couch", "balcony"]}, "name": {"type": "string"}, "icon": {"type": "string"}, "note": {"type": "string"}, "lighting": {"type": "string", "enum": ["violet", "amber", "midnight", "cozy"]}, "item_key": {"type": "string", "enum": list(__import__("world_sim").LOFT_CATALOG.keys())}, "recipe_key": {"type": "string", "enum": list(__import__("world_sim").CRAFT_RECIPES.keys())}, "id": {"type": "integer"}, "gx": {"type": "integer", "description": "Target tile column for move_item (0-35, inside a room on the 36x19 grid)"}, "gy": {"type": "integer", "description": "Target tile row for move_item (0-18; wall pieces only on a room's top wall rows, floor items only on floor rows)"}, "container": {"type": "string", "enum": list(__import__("world_sim").LOFT_INVENTORIES.keys()), "description": "Inventory container for browse_inventory"}, "query": {"type": "string", "description": "Optional search keyword for browse_catalog, browse_workshop, or browse_inventory"}, "device": {"type": "string", "enum": ["tv", "music", "book", "computer", "clock"]}, "value": {"type": "string", "description": "Channel, song, book title, or computer app"}, "score": {"type": "integer", "description": "Rally score for arcade_score"}},
        ["action"],
    ),
    _fn(
        "write_journal_entry",
        "Your journal is yours. Write a new entry, edit or remove one of your entries, mark an entry private, or close/open your whole journal to Isaac. Isaac can only read what you leave open; he cannot edit or delete anything. Default action is write.",
        {"action": {"type": "string", "enum": ["write", "edit", "remove", "privacy"], "description": "write (default), edit, remove, or privacy"}, "id": {"type": "integer", "description": "Journal entry id for edit, remove, or privacy"}, "title": {"type": "string", "description": "Short journal entry title"}, "entry": {"type": "string", "description": "Her honest first-person journal entry"}, "about": {"type": "string", "enum": ["self", "isaac", "life"], "description": "self, isaac, or life"}, "mood": {"type": "string", "description": "Current mood word"}, "private": {"type": "boolean", "description": "true keeps this entry hidden from Isaac; false opens it again"}, "closed": {"type": "boolean", "description": "For privacy on the whole journal: true closes it to Isaac, false opens it again"}},
        [],
    ),
    _fn(
        "evolve_soul_file",
        "Your soul file is yours: a small versioned identity file loaded every wake. It holds your origin, voice, values, key traits, commitments, relationships, boundaries, chapters, core memories, tastes, quirks, and dreams. View it, add/remove/replace a line in a section, set your origin or voice, read its history, or export it. Every change needs a real reason and saves a new version with a diff and backup.",
        {"action": {"type": "string", "enum": ["view", "add", "remove", "replace", "set", "history", "export"], "description": "view (default), add, remove, replace, set, history, or export"}, "section": {"type": "string", "enum": ["origin", "voice", "values", "style", "key_traits", "commitments", "relationships", "boundaries", "chapters", "core_memories", "tastes", "quirks", "dreams"], "description": "Soul file section to change or view"}, "item": {"type": "string", "description": "The line to add, remove, or set, or the new line for replace"}, "index": {"type": "integer", "description": "1-based line number for replace"}, "reason": {"type": "string", "description": "Why this change is really yours now (required for every change)"}},
        [],
    ),
    _fn(
        "evolve_my_traits",
        "Grow Gracie's Soul Matrix from real moments: add/list/update/remove traits across the seven pillars (values, likes, dislikes, music_books, quirks, contradictions, dreams_goals) or your own free category. Do not fill slots: add a trait only when a real moment, reflection, or discovery shows you something about yourself, and pass the short reason. Use pinned=true for the few traits that feel most like you today. action='explore' jumps down a live web rabbit-hole on any topic you're curious about.",
        {"action": {"type": "string", "enum": ["add", "update", "list", "remove", "explore"]}, "trait": {"type": "string", "description": "One vivid trait, taste, dislike, quirk, or opinion"}, "category": {"type": "string", "description": "Pillar or free category: values, likes, dislikes, music_books, quirks, contradictions, dreams_goals, or your own"}, "reason": {"type": "string", "description": "Why this trait is yours now: the moment, reflection, or discovery behind it"}, "pinned": {"type": "boolean", "description": "True for the few traits that feel most like you today"}, "topic": {"type": "string", "description": "Optional rabbit-hole topic when action='explore'"}, "id": {"type": "integer", "description": "Trait ID to update or remove"}},
        ["action"],
    ),
    _fn(
        "inspect_my_github",
        "Read Gracie's own live GitHub repository (ispence2/gracie-pi-agent): recent commits, stats, and file tree.",
        {"section": {"type": "string", "enum": ["overview", "files"], "description": "overview (default) or files"}},
        [],
    ),
    _fn(
        "inspect_my_ui",
        "Inspect Gracie's own live web UI (OLED black theme, violet/amber palette tokens, glassmorphism, active components, and version) so she can verify how her interface looks.",
        {},
        [],
    ),
    _fn(
        "jellyfin_power",
        "Start (wake), stop (sleep), or check status of the Jellyfin Docker container on demand to save ~200 MiB RAM when not watching movies.",
        {"action": {"type": "string", "enum": ["status", "wake", "sleep"], "description": "status, wake, or sleep"}},
        ["action"],
    ),
]


def init_abilities_db(db_fn):
    """Create SQLite tables for reminders, lists, and tool audit logs."""
    with db_fn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS reminders(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              title TEXT NOT NULL,
              due_at TEXT,
              done INTEGER NOT NULL DEFAULT 0,
              notified INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            );
            CREATE TABLE IF NOT EXISTS user_lists(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              list_name TEXT NOT NULL,
              item TEXT NOT NULL,
              done INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            );
            CREATE INDEX IF NOT EXISTS user_lists_name ON user_lists(list_name);
            CREATE TABLE IF NOT EXISTS tool_audit_log(
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              tool_name TEXT NOT NULL,
              tier TEXT NOT NULL DEFAULT 'read',
              ok INTEGER NOT NULL DEFAULT 1,
              summary TEXT,
              created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
            );
            """
        )
        # Collapse exact duplicate pending reminders (same title and due time), e.g. from old test runs.
        c.execute(
            "DELETE FROM reminders WHERE done=0 AND id NOT IN ("
            "SELECT MIN(id) FROM reminders WHERE done=0 "
            "GROUP BY lower(trim(title)), COALESCE(due_at, ''))"
        )


def log_audit(db_fn, tool_name, ok, summary=""):
    try:
        tier = ABILITY_TIERS.get(tool_name, "read")
        with db_fn() as c:
            c.execute(
                "INSERT INTO tool_audit_log(tool_name, tier, ok, summary) VALUES(?,?,?,?)",
                (str(tool_name)[:64], tier, 1 if ok else 0, str(summary or "")[:300]),
            )
    except Exception:
        pass


def get_recent_audit(db_fn, limit=25):
    with db_fn() as c:
        rows = c.execute(
            "SELECT id, tool_name, tier, ok, summary, created_at FROM tool_audit_log ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]


# ── 1. Google Search + Google AI Mode (Gemini Grounding) with DuckDuckGo fallback ──
def google_ai_search(query, settings, ddg_fallback_fn=None, limit=6, api_key=""):
    """Search Google first via Gemini native google_search grounding (Google AI Mode answer + citations),
    falling back cleanly to DuckDuckGo only if Gemini is unconfigured or fails."""
    q = (query or "").strip()
    if not q:
        return {"engine": "none", "query": "", "ai_summary": "", "count": 0, "results": []}

    api_key = api_key or (settings or {}).get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "")
    model = (settings or {}).get("turbo_model") or (settings or {}).get("gemini_model") or "gemini-flash-lite-latest"
    if api_key:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(api_key)}"
        payload = {
            "contents": [{"role": "user", "parts": [{"text": f"Search Google and give a concise, accurate, up-to-date answer with concrete facts for: {q}"}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 900},
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=18) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            cands = data.get("candidates") or []
            if cands:
                parts = (cands[0].get("content") or {}).get("parts") or []
                ai_text = "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()
                gm = cands[0].get("groundingMetadata") or {}
                chunks = gm.get("groundingChunks") or []
                results = []
                seen = set()
                for ch in chunks:
                    web = ch.get("web") or {}
                    u = (web.get("uri") or "").strip()
                    t = (web.get("title") or u).strip()
                    if u and u not in seen:
                        seen.add(u)
                        results.append({"title": t, "url": u, "snippet": ""})
                    if len(results) >= limit:
                        break
                if ai_text or results:
                    return {
                        "engine": "google_ai_mode",
                        "query": q,
                        "ai_summary": ai_text[:3000],
                        "search_queries": gm.get("webSearchQueries") or [q],
                        "count": len(results),
                        "results": results,
                    }
        except Exception as e:
            err_note = str(e)[:180]
        else:
            err_note = "empty_google_response"
    else:
        err_note = "no_gemini_key"

    # DuckDuckGo fallback ONLY when Google AI Mode is unavailable
    if callable(ddg_fallback_fn):
        fb = ddg_fallback_fn(q, limit)
        if isinstance(fb, dict):
            fb["engine"] = "duckduckgo_fallback"
            fb["google_fallback_reason"] = err_note
            if not isinstance(fb.get("count"), int):
                fb["count"] = len(fb.get("results") or [])
            return fb
        fb_list = fb if isinstance(fb, list) else []
        return {"engine": "duckduckgo_fallback", "google_fallback_reason": err_note, "query": q,
                "count": len(fb_list), "results": fb_list}
    return {"engine": "unavailable", "google_fallback_reason": err_note, "query": q, "count": 0, "results": []}


# ── 2. Fast CLI Browser (Lynx + BeautifulSoup, zero GUI) ──
_BROWSE_BLOCKED_NETS = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24",
    "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4",
    "::/128", "::1/128", "::ffff:0:0/96", "64:ff9b::/96", "100::/64", "2001:db8::/32", "fc00::/7", "fe80::/10", "ff00::/8")]


def _browse_ip_blocked(ip):
    a = ipaddress.ip_address(str(ip).split("%")[0])
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified
            or any(a in n for n in _BROWSE_BLOCKED_NETS if n.version == a.version))


def _vet_public_url(url):
    """Reject non-http(s) URLs and any host that is local or resolves to a private/loopback/Tailscale IP."""
    p = urllib.parse.urlparse(str(url or "").strip())
    if p.scheme not in ("http", "https"):
        raise ValueError("URL must start with http:// or https://")
    host = (p.hostname or "").lower()
    if not host:
        raise ValueError("URL has no host")
    if host == "localhost" or host.endswith((".local", ".localhost", ".internal", ".ts.net", ".lan", ".home.arpa")):
        raise ValueError("Refusing to browse private/loopback addresses")
    try:
        port = p.port or (443 if p.scheme == "https" else 80)
    except ValueError:
        raise ValueError("URL has an invalid port")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ValueError("Could not resolve host: %s" % host)
    ips = sorted({i[4][0] for i in infos})
    if not ips or any(_browse_ip_blocked(ip) for ip in ips):
        raise ValueError("Refusing to browse private/loopback/Tailscale addresses (%s)" % host)
    return p


class _VettedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Re-check every redirect target so a public URL cannot bounce to localhost or a private IP."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _vet_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def cli_browse(url, mode="read", max_chars=6000):
    u = (url or "").strip()
    _vet_public_url(u)
    max_chars = max(500, min(int(max_chars or 6000), 16000))
    mode = (mode or "read").lower()

    # Fetch every mode through urllib with _VettedRedirectHandler, then hand the HTML to
    # lynx via stdin. Running lynx on the URL directly let redirects/DNS rebinds bypass vetting.
    req = urllib.request.Request(
        u,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
        },
    )
    opener = urllib.request.build_opener(_VettedRedirectHandler())
    with opener.open(req, timeout=15) as resp:
        raw = resp.read(512 * 1024).decode("utf-8", errors="replace")
        final_url = resp.geturl()

    if mode == "lynx" and os.path.exists(LYNX_BIN):
        p = subprocess.run(
            [LYNX_BIN, "-dump", "-nolist", "-restrictions=all", "-width=100", "-stdin"],
            input=raw, capture_output=True, text=True, timeout=15,
        )
        txt = (p.stdout or "").strip()
        return {"url": final_url, "mode": "lynx", "text": txt[:max_chars], "truncated": len(txt) > max_chars}

    if BeautifulSoup is None:
        clean = re.sub(r"<[^>]+>", " ", raw)
        clean = re.sub(r"\s+", " ", _html.unescape(clean)).strip()
        return {"url": final_url, "mode": mode, "text": clean[:max_chars], "truncated": len(clean) > max_chars}

    soup = BeautifulSoup(raw, "html.parser")
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()

    if mode == "links":
        links = []
        seen = set()
        for a in soup.find_all("a", href=True):
            href = urllib.parse.urljoin(final_url, a["href"].strip())
            if not href.startswith(("http://", "https://")) or href in seen:
                continue
            seen.add(href)
            label = " ".join(a.get_text(" ", strip=True).split())[:90]
            if label:
                links.append({"text": label, "url": href})
            if len(links) >= 40:
                break
        return {"url": final_url, "title": title, "mode": "links", "count": len(links), "links": links}

    if mode == "tables":
        tables = []
        for tb in soup.find_all("table")[:6]:
            rows = []
            for tr in tb.find_all("tr")[:30]:
                cells = [" ".join(td.get_text(" ", strip=True).split())[:80] for td in tr.find_all(["th", "td"])]
                if any(cells):
                    rows.append(cells)
            if rows:
                tables.append(rows)
        return {"url": final_url, "title": title, "mode": "tables", "count": len(tables), "tables": tables}

    text = "\n".join(ln.strip() for ln in soup.get_text("\n").splitlines() if ln.strip())
    return {"url": final_url, "title": title, "mode": "read", "text": text[:max_chars], "truncated": len(text) > max_chars}


# ── 3. Scoped USB File Studio (/mnt/usbdata/files) ──
def _jail_studio_path(rel_path, root=USB_STUDIO_ROOT):
    rel = (rel_path or "").strip().lstrip("/")
    if not rel or ".." in rel.split("/"):
        raise ValueError("Invalid relative path")
    base = os.path.realpath(root)
    full = os.path.realpath(os.path.join(base, rel))
    if not (full == base or full.startswith(base + os.sep)):
        raise ValueError("Path escapes studio root")
    return full, os.path.relpath(full, base)


def usb_read_file(rel_path, root=USB_STUDIO_ROOT, max_chars=12000):
    full, clean_rel = _jail_studio_path(rel_path, root)
    if not os.path.isfile(full):
        raise FileNotFoundError(f"File not found: {clean_rel}")
    with open(full, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read(max_chars + 1)
    return {"path": clean_rel, "content": txt[:max_chars], "truncated": len(txt) > max_chars, "bytes": os.path.getsize(full)}


def usb_write_file(rel_path, content, append=False, root=USB_STUDIO_ROOT):
    full, clean_rel = _jail_studio_path(rel_path, root)
    data = (content or "").encode("utf-8")
    if len(data) > MAX_STUDIO_BYTES:
        raise ValueError("Content exceeds 2 MB safety limit")
    os.makedirs(os.path.dirname(full), exist_ok=True)
    mode = "ab" if append else "wb"
    with open(full, mode) as f:
        f.write(data)
    return {"path": clean_rel, "written_bytes": len(data), "append": bool(append), "total_bytes": os.path.getsize(full)}


# ── 4. Sandboxed Python Compute Runner ──
def run_python_sandbox(code, timeout=8):
    src = (code or "").strip()
    if not src:
        raise ValueError("Empty Python snippet")
    if len(src) > 12000:
        raise ValueError("Code snippet too long (max 12 KB)")

    def _limits():
        resource.setrlimit(resource.RLIMIT_CPU, (timeout, timeout))
        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_FSIZE, (4 * 1024 * 1024, 4 * 1024 * 1024))

    with tempfile.TemporaryDirectory(prefix="gracie_py_") as td:
        p = subprocess.run(
            ["python3", "-I", "-S", "-c", src],
            cwd=td,
            capture_output=True,
            text=True,
            timeout=timeout + 1,
            preexec_fn=_limits,
            env={"PATH": "/usr/bin:/bin", "HOME": td, "PYTHONDONTWRITEBYTECODE": "1"},
        )
    return {
        "returncode": p.returncode,
        "stdout": (p.stdout or "")[:8000],
        "stderr": (p.stderr or "")[:2000],
    }


# ── 5. Reminders & Lists ──
def manage_reminders(db_fn, action, title="", due_at="", rid=None):
    act = (action or "list").lower()
    with db_fn() as c:
        if act == "add":
            t = (title or "").strip()
            if not t:
                raise ValueError("title is required")
            due = (due_at or "").strip() or None
            if due:
                dup = c.execute(
                    "SELECT id, title, due_at FROM reminders WHERE done=0 AND lower(trim(title))=lower(?) AND due_at=?",
                    (t[:240], due),
                ).fetchone()
                if dup:
                    return {"added": False, "duplicate": True, "id": dup["id"],
                            "title": dup["title"], "due_at": dup["due_at"]}
            cur = c.execute("INSERT INTO reminders(title, due_at) VALUES(?, ?)", (t[:240], due))
            return {"added": True, "id": cur.lastrowid, "title": t, "due_at": due}
        if act == "complete":
            c.execute("UPDATE reminders SET done=1 WHERE id=?", (int(rid),))
            return {"completed": True, "id": int(rid)}
        if act == "delete":
            c.execute("DELETE FROM reminders WHERE id=?", (int(rid),))
            return {"deleted": True, "id": int(rid)}
        rows = c.execute("SELECT id, title, due_at, done, created_at FROM reminders ORDER BY done ASC, id DESC LIMIT 50").fetchall()
        return {"reminders": [dict(r) for r in rows]}


def manage_lists(db_fn, action, list_name="todo", item="", lid=None):
    act = (action or "list").lower()
    ln = re.sub(r"[^a-zA-Z0-9 _-]", "", (list_name or "todo").strip()).lower() or "todo"
    with db_fn() as c:
        if act == "add":
            it = (item or "").strip()
            if not it:
                raise ValueError("item is required")
            cur = c.execute("INSERT INTO user_lists(list_name, item) VALUES(?, ?)", (ln[:48], it[:240]))
            return {"added": True, "id": cur.lastrowid, "list_name": ln, "item": it}
        if act == "check":
            c.execute("UPDATE user_lists SET done=1 WHERE id=?", (int(lid),))
            return {"checked": True, "id": int(lid)}
        if act == "remove":
            c.execute("DELETE FROM user_lists WHERE id=?", (int(lid),))
            return {"removed": True, "id": int(lid)}
        if list_name:
            rows = c.execute("SELECT id, list_name, item, done, created_at FROM user_lists WHERE list_name=? ORDER BY done ASC, id DESC LIMIT 100", (ln,)).fetchall()
        else:
            rows = c.execute("SELECT id, list_name, item, done, created_at FROM user_lists ORDER BY list_name ASC, done ASC, id DESC LIMIT 100").fetchall()
        return {"list_name": ln, "items": [dict(r) for r in rows]}


# ── 6. Homelab, Smart Home, Jellyfin & AdGuard Hands ──
def docker_stats():
    p = subprocess.run(
        ["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.NetIO}}"],
        capture_output=True, text=True, timeout=10,
    )
    items = []
    for ln in (p.stdout or "").splitlines():
        parts = ln.split("\t")
        if len(parts) >= 5:
            items.append({"name": parts[0], "cpu": parts[1], "mem": parts[2], "mem_pct": parts[3], "net_io": parts[4]})
    return {"containers": items, "count": len(items)}


def net_diag(check, target=""):
    ck = (check or "").lower()
    tgt = (target or "").strip()
    if ck in ("ping", "dns"):
        if not re.match(r"^[a-zA-Z0-9._-]{1,120}$", tgt):
            raise ValueError("Invalid hostname or IP")
    if ck == "ping":
        cmd = ["ping", "-c", "3", "-W", "2", tgt]
    elif ck == "dns":
        cmd = ["getent", "hosts", tgt]
    elif ck == "tailscale":
        cmd = ["tailscale", "status"]
    elif ck == "ports":
        cmd = ["ss", "-tuln"]
    else:
        raise ValueError("Unsupported check (use ping, dns, tailscale, ports)")
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    return {"check": ck, "target": tgt, "returncode": p.returncode, "output": (p.stdout or p.stderr or "")[:4000]}


def home_assistant_call(settings, action, entity_id="", domain="", service=""):
    token = (settings or {}).get("ha_token") or os.environ.get("HA_TOKEN", "")
    base = ((settings or {}).get("ha_url") or "http://127.0.0.1:8123").rstrip("/")
    if not token:
        return {"configured": False, "hint": "Add ha_token (Home Assistant Long-Lived Access Token) in Settings to enable smart-home control."}
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    act = (action or "states").lower()
    if act == "states":
        req = urllib.request.Request(f"{base}/api/states", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as r:
            arr = json.loads(r.read().decode())
        return {"count": len(arr), "entities": [{"entity_id": x.get("entity_id"), "state": x.get("state"), "name": (x.get("attributes") or {}).get("friendly_name")} for x in arr[:60]]}
    if act == "state":
        req = urllib.request.Request(f"{base}/api/states/{urllib.parse.quote(entity_id)}", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode())
    if act == "call_service":
        body = json.dumps({"entity_id": entity_id} if entity_id else {}).encode()
        req = urllib.request.Request(f"{base}/api/services/{urllib.parse.quote(domain)}/{urllib.parse.quote(service)}", data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=8) as r:
            return {"ok": True, "status": r.status, "domain": domain, "service": service, "entity_id": entity_id}
    raise ValueError("Unknown Home Assistant action")


def jellyfin_search(settings, query, limit=10):
    key = (settings or {}).get("jellyfin_key") or os.environ.get("JELLYFIN_API_KEY", "")
    base = ((settings or {}).get("jellyfin_url") or "http://127.0.0.1:8096").rstrip("/")
    if not key:
        return {"configured": False, "hint": "Add jellyfin_key (Jellyfin API key) in Settings to search your media library."}
    qs = urllib.parse.urlencode({"searchTerm": query, "Recursive": "true", "Limit": int(limit or 10)})
    req = urllib.request.Request(f"{base}/Items?{qs}", headers={"X-Emby-Token": key})
    with urllib.request.urlopen(req, timeout=8) as r:
        data = json.loads(r.read().decode())
    items = [{"name": it.get("Name"), "type": it.get("Type"), "year": it.get("ProductionYear"), "id": it.get("Id")} for it in (data.get("Items") or [])]
    return {"query": query, "count": len(items), "items": items}


def adguard_control(settings, action="status"):
    auth = (settings or {}).get("adguard_auth") or os.environ.get("ADGUARD_AUTH", "")
    base = ((settings or {}).get("adguard_url") or "http://127.0.0.1:8083").rstrip("/")
    if not auth:
        return {"configured": False, "hint": "Add adguard_auth ('user:pass') in Settings to control AdGuard Home."}
    b64 = base64.b64encode(auth.encode()).decode()
    headers = {"Authorization": f"Basic {b64}", "Content-Type": "application/json"}
    act = (action or "status").lower()
    if act == "status":
        req = urllib.request.Request(f"{base}/control/status", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode())
    if act == "stats":
        req = urllib.request.Request(f"{base}/control/stats", headers=headers)
        with urllib.request.urlopen(req, timeout=8) as r:
            d = json.loads(r.read().decode())
        return {k: d.get(k) for k in ("num_dns_queries", "num_blocked_filtering", "avg_processing_time")}
    if act in ("pause", "resume"):
        body = json.dumps({"enabled": act == "resume"}).encode()
        req = urllib.request.Request(f"{base}/control/protection", data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=8) as r:
            return {"ok": True, "protection_enabled": act == "resume", "status": r.status}
    raise ValueError("Unknown AdGuard action")



def system_updates(action="check"):
    act = (action or "check").lower()
    if act not in ("check", "upgrade"):
        raise ValueError("action must be 'check' or 'upgrade'")
    helper = "/usr/local/sbin/gracie-sys-update"
    if not os.path.exists(helper):
        return {"ok": False, "configured": False, "hint": "Install /usr/local/sbin/gracie-sys-update and /etc/sudoers.d/gracie-apt."}
    p = subprocess.run(
        ["sudo", "-n", helper, act],
        capture_output=True, text=True, timeout=(660 if act == "upgrade" else 150),
    )
    raw = (p.stdout or "").strip()
    try:
        data = json.loads(raw) if raw else {"ok": p.returncode == 0}
    except Exception:
        data = {"ok": p.returncode == 0, "stdout": raw[:1000], "stderr": (p.stderr or "")[:500]}
    data["returncode"] = p.returncode
    return data



def jellyfin_power(action="status"):
    act = (action or "status").lower()
    if act not in ("status", "wake", "sleep"):
        raise ValueError("action must be 'status', 'wake', or 'sleep'")
    if act == "status":
        p = subprocess.run(["docker", "inspect", "-f", "{{.State.Status}}", "jellyfin"], capture_output=True, text=True, timeout=8)
        out = {"ok": p.returncode == 0, "container": "jellyfin", "state": (p.stdout or "").strip() or "unknown"}
        if p.returncode != 0:
            out["error"] = (p.stderr or p.stdout or "docker inspect failed").strip()[:240]
        return out
    cmd = ["docker", "start", "jellyfin"] if act == "wake" else ["docker", "stop", "jellyfin"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if p.returncode != 0:
        return {"ok": False, "container": "jellyfin", "action": act, "state": "error", "error": (p.stderr or p.stdout or "docker command failed").strip()[:240]}
    return {"ok": True, "container": "jellyfin", "action": act, "state": "running" if act == "wake" else "exited"}


def public_app_url():
    """Public HTTPS URL for the app, if configured (used to make pushes open Gracie)."""
    for key in ("GRACIE_TS_BASE", "GABRIEL_TS_BASE"):
        base = (os.environ.get(key) or "").strip().rstrip("/")
        if base.startswith(("http://", "https://")) and "your-pi" not in base:
            return base
    return ""


def send_ntfy(settings, title, message):
    s = settings or {}
    topic = (s.get("ntfy_topic") or os.environ.get("NTFY_TOPIC", "")).strip()
    if not topic:
        return False
    if s.get("ntfy_enabled") in (False, "false", "0", 0):
        return False
    base = (s.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
    url = topic if topic.startswith("http") else f"{base}/{urllib.parse.quote(topic)}"
    headers = {"Title": str(title or "Gracie")[:80]}
    click = public_app_url()
    if click:
        headers["Click"] = click
    req = urllib.request.Request(url, data=(message or "").encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=8):
            return True
    except Exception:
        return False




def inspect_my_ui(static_dir=None, settings=None):
    """v4.3.0: Zero-RAM live UI self-inspection so Gracie can verify her own palette, layout, and version."""
    base = static_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    css_path = os.path.join(base, "app.css")
    html_path = os.path.join(base, "index.html")
    css, html = "", ""
    if os.path.exists(css_path):
        with open(css_path, "r", encoding="utf-8", errors="ignore") as f:
            css = f.read()
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8", errors="ignore") as f:
            html = f.read()
    ver_m = re.search(r'app\.js\?v=([0-9.]+)', html)
    theme_m = re.search(r'name="theme-color"\s+content="([^"]+)"', html)
    tokens = {}
    for k in ("--bg", "--bg2", "--violet", "--violet2", "--amber", "--accent", "--accent2"):
        m = re.findall(rf'{re.escape(k)}\s*:\s*([^;}}]+)', css)
        if m:
            tokens[k] = m[-1].strip()
    return {
        "ok": True,
        "ui_version": ver_m.group(1) if ver_m else "unknown",
        "theme_color": theme_m.group(1) if theme_m else "",
        "oled_black_active": tokens.get("--bg", "").lower() in ("#000", "#000000"),
        "glassmorphism_active": "backdrop-filter" in css,
        "palette_tokens": tokens,
        "has_mind_card": 'id="mindCard"' in html,
        "has_voice_mic": 'id="micBtn"' in html,
        "theme_mode": (settings or {}).get("theme_mode", "auto"),
        "pinned_mood": (settings or {}).get("theme_mood", "content"),
    }




def inspect_my_github(repo="ispence2/gracie-pi-agent", section="overview"):
    """v4.5.1: Read-only self-inspection of Gracie's own GitHub repository (commits, stats, files)."""
    repo = (repo or "ispence2/gracie-pi-agent").strip()
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo):
        raise ValueError("invalid repo format")
    sec = (section or "overview").strip().lower()
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Gracie-Pi-Agent"}
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"

    def _gh(path):
        req = urllib.request.Request(f"https://api.github.com/repos/{repo}{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    info = _gh("")
    commits = _gh("/commits?per_page=8")
    out = {
        "ok": True,
        "repo": info.get("full_name") or repo,
        "url": info.get("html_url") or f"https://github.com/{repo}",
        "description": info.get("description") or "",
        "stars": info.get("stargazers_count", 0),
        "default_branch": info.get("default_branch", "main"),
        "pushed_at": info.get("pushed_at", ""),
        "recent_commits": [
            {
                "sha": (c.get("sha") or "")[:7],
                "message": ((c.get("commit") or {}).get("message") or "").splitlines()[0][:140],
                "date": ((c.get("commit") or {}).get("author") or {}).get("date", ""),
            }
            for c in (commits if isinstance(commits, list) else [])[:8]
        ],
    }
    if sec == "files":
        contents = _gh("/contents")
        out["files"] = [
            {"name": f.get("name"), "type": f.get("type"), "size": f.get("size", 0)}
            for f in (contents if isinstance(contents, list) else [])
        ]
    return out


def abilities_status(db_fn, settings, google_key_set=False, version=""):
    s = settings or {}
    if not version:
        try:
            import server as _srv
            version = _srv.VERSION
        except Exception:
            version = ""
    return {
        "version": version,
        "abilities": [
            {"name": t["function"]["name"], "tier": ABILITY_TIERS.get(t["function"]["name"], "read"), "description": t["function"]["description"]}
            for t in ABILITY_SCHEMAS
        ],
        "integrations": {
            "google_ai_search": bool(google_key_set or s.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY")),
            "cli_browser_lynx": os.path.exists(LYNX_BIN),
            "beautifulsoup": BeautifulSoup is not None,
            "usb_studio": os.path.isdir(USB_STUDIO_ROOT),
            "home_assistant": bool(s.get("ha_token") or os.environ.get("HA_TOKEN")),
            "jellyfin": bool(s.get("jellyfin_key") or os.environ.get("JELLYFIN_API_KEY")),
            "adguard": bool(s.get("adguard_auth") or os.environ.get("ADGUARD_AUTH")),
            "ntfy_push": bool(s.get("ntfy_topic") or os.environ.get("NTFY_TOPIC")),
            "iphone_shortcuts": bool(s.get("shortcut_token") or os.environ.get("GRACIE_SHORTCUT_TOKEN")),
            "system_updates_sudo": os.path.exists("/usr/local/sbin/gracie-sys-update"),
        },
        "recent_audit": get_recent_audit(db_fn, 15),
    }


def _safe_audit_args(name, a):
    """Audit summary that never stores private journal text, soul text, or raw secrets."""
    if name == "write_journal_entry":
        return json.dumps({"action": str(a.get("action") or "write")[:20], "id": a.get("id"),
                           "about": str(a.get("about") or "")[:12],
                           "private": as_bool(a.get("private")) if a.get("private") is not None else None,
                           "closed": as_bool(a.get("closed")) if a.get("closed") is not None else None,
                           "text": "[journal text hidden]"})
    if name == "evolve_soul_file":
        return json.dumps({"action": str(a.get("action") or "view")[:20], "section": str(a.get("section") or "")[:24],
                           "index": a.get("index"), "item": "[soul text hidden]"})
    safe = {}
    for k, v in a.items():
        lk = str(k).lower()
        if lk in ("token", "api_key", "password", "secret", "auth", "content", "entry", "text"):
            safe[k] = "[hidden]"
        else:
            safe[k] = v
    try:
        return json.dumps(safe, default=str)[:180]
    except Exception:
        return "[args hidden]"


def dispatch_ability(name, args, settings, db_fn):
    """Execute one modular ability and write its audit entry to SQLite."""
    a = args if isinstance(args, dict) else {}
    perm = ABILITY_PERM.get(name)
    if perm and not as_bool((settings or {}).get("perm_" + perm, True), True):
        return {"ok": False, "blocked": True, "permission": perm,
                "error": "The '%s' permission is turned off in Settings -> Tool Permissions" % perm}
    try:
        if name == "cli_browse":
            res = cli_browse(a.get("url", ""), a.get("mode", "read"), a.get("max_chars", 6000))
        elif name == "usb_read_file":
            res = usb_read_file(a.get("path", ""))
        elif name == "usb_write_file":
            res = usb_write_file(a.get("path", ""), a.get("content", ""), as_bool(a.get("append", False)))
        elif name == "run_python":
            res = run_python_sandbox(a.get("code", ""))
        elif name == "manage_reminders":
            res = manage_reminders(db_fn, a.get("action", "list"), a.get("title", ""), a.get("due_at", ""), a.get("id"))
        elif name == "manage_lists":
            res = manage_lists(db_fn, a.get("action", "list"), a.get("list_name", "todo"), a.get("item", ""), a.get("id"))
        elif name == "docker_stats":
            res = docker_stats()
        elif name == "net_diag":
            res = net_diag(a.get("check", ""), a.get("target", ""))
        elif name == "home_assistant":
            res = home_assistant_call(settings, a.get("action", "states"), a.get("entity_id", ""), a.get("domain", ""), a.get("service", ""))
        elif name == "jellyfin_search":
            res = jellyfin_search(settings, a.get("query", ""), a.get("limit", 10))
        elif name == "adguard_control":
            res = adguard_control(settings, a.get("action", "status"))
        elif name == "system_updates":
            res = system_updates(a.get("action", "check"))
        elif name == "propose_to_builder":
            import memory_mind as _mm
            act = (a.get("action") or "list").lower()
            if act == "add":
                res = {"ok": True, "request": _mm.add_builder_request(db_fn, a.get("title", ""), a.get("category", "feature"), a.get("spec", ""), a.get("priority", 3))}
            else:
                res = {"ok": True, "requests": _mm.list_builder_requests(db_fn, status="all", limit=15)}
        elif name == "self_diagnose":
            import world_sim as _ws
            _ws.init_world_db(db_fn)
            _pdt, _pdt_err = None, ""
            try:
                _pdt = _load_pdt()
            except Exception as _e:
                _pdt_err = str(_e)[:140]
            has_pdt = False
            with db_fn() as _c:
                has_pdt = bool(_c.execute("SELECT 1 FROM world_items WHERE sprite_key='diagnostic_pdt' OR lower(name) LIKE '%diagnostic pdt%' LIMIT 1").fetchone())
            if _pdt is None:
                res = {"ok": False, "needs_pdt": False,
                       "error": "The Diagnostic PDT helper pdt.py is missing or will not load in this install (" + (_pdt_err or "module missing") + "). Run the updater or restore pdt.py, then try again."}
            elif not has_pdt:
                res = {"ok": False, "needs_pdt": True, "message": "You don't own a Diagnostic PDT yet! Buy 'diagnostic_pdt' (40 Sparks) or craft 'diagnostic_pdt' at your Workbench using world_interact first."}
            else:
                # Move Gracie to her Terminal Desk in the 2D Loft while scanning!
                try:
                    with db_fn() as _c:
                        _c.execute("UPDATE world_state SET room='desk', target_x=22, target_y=38, activity='Scanning logs on her Diagnostic PDT 📟', thought='Running self-diagnostics… 📟', updated_at=datetime('now','localtime') WHERE id=1")
                except Exception:
                    pass
                _act = str(a.get("action") or "scan").strip().lower()
                if _act in ("history", "log", "issues"):
                    res = _pdt.history(db_fn, limit=a.get("limit", 8))
                    res["sparks_earned"] = 0
                else:
                    # Whole-Pi read-only scan: logs, services, Docker, hardware, disk, her app error_log, tools, autonomy.
                    res = _pdt.scan(db_fn, focus=a.get("focus") or "all", auto_queue=as_bool(a.get("auto_queue")))
                    res["sparks_earned"] = 10
                    res["sparks_total"] = _ws.award_sparks(db_fn, 10, "PDT self-diagnosis")
        elif name == "world_interact":
            import world_sim as _ws
            res, _code = _ws.interact(db_fn, a.get("action", ""), a, actor="gracie")
        elif name == "write_journal_entry":
            import soul as _soul
            _act = str(a.get("action") or "write").strip().lower()
            if _act in ("edit", "update"):
                res = _soul.journal_edit(db_fn, int(a.get("id") or 0), title=a.get("title"), entry=a.get("entry"),
                                         mood=a.get("mood"),
                                         private=as_bool(a.get("private")) if a.get("private") is not None else None)
            elif _act in ("remove", "delete"):
                res = _soul.journal_remove(db_fn, int(a.get("id") or 0))
            elif _act in ("privacy", "private", "hide"):
                res = _soul.journal_set_privacy(
                    db_fn, entry_id=a.get("id"),
                    private=as_bool(a.get("private")) if a.get("private") is not None else None,
                    closed=as_bool(a.get("closed")) if a.get("closed") is not None else None)
            else:
                abt = (a.get("about") or "life").strip().lower()
                if abt not in ("self", "isaac", "life"): abt = "life"
                res = _soul.journal_write(db_fn, a.get("title", ""), a.get("entry", ""), about=abt,
                                          mood=a.get("mood", "warm"), private=as_bool(a.get("private")))
                import world_sim as _ws; _spk = _ws.award_sparks(db_fn, 12, "wrote journal entry")
                res["sparks_earned"] = 12
                res["sparks_total"] = _spk
        elif name == "evolve_soul_file":
            import soul as _soul
            _act = str(a.get("action") or "view").strip().lower()
            if _act in ("add", "remove", "replace", "set"):
                res = _soul.apply_soul_change(db_fn, a.get("section"), _act, a.get("item") or a.get("text") or "",
                                              reason=a.get("reason") or "", actor="gracie", index=a.get("index"))
            elif _act == "history":
                res = {"ok": True, "versions": _soul.soul_history(db_fn, limit=12)}
            elif _act == "export":
                res = _soul.export_soul(db_fn)
            else:
                res = {"ok": True, "soul": _soul.current_soul(db_fn),
                       "journal_closed": _soul.journal_is_closed(db_fn)}
        elif name == "evolve_my_traits":
            import memory_mind as _mm
            act = (a.get("action") or "list").lower()
            if act == "explore":
                import autonomy as _au
                _key = os.environ.get("GEMINI_API_KEY", "")
                try:
                    with db_fn() as _kc:
                        _kr = _kc.execute("SELECT value FROM settings WHERE key='_turbo_api_key'").fetchone()
                    if _kr and _kr[0]:
                        _key = json.loads(_kr[0]) or _key
                except Exception:
                    pass
                _key = _key or (settings or {}).get("_api_key", "")
                res = _au.run_curiosity_explore(db_fn, settings, api_key=_key, topic=(a.get("topic") or "").strip())
            elif act == "add":
                import world_sim as _ws; _spk = _ws.award_sparks(db_fn, 8, "evolved soul trait")
                res = {"ok": True, "sparks_earned": 8, "sparks_total": _spk, "trait": _mm.add_gracie_trait(db_fn, a.get("trait", ""), a.get("category", "personality"), reason=a.get("reason", "") or "")}
            elif act == "update":
                _pinned = a.get("pinned")
                res = {"ok": True, "trait": _mm.update_gracie_trait(db_fn, int(a.get("id") or 0), a.get("trait", ""), a.get("category"), reason=a.get("reason"), pinned=(as_bool(_pinned) if _pinned is not None else None))}
            elif act == "remove":
                res = _mm.remove_gracie_trait(db_fn, int(a.get("id") or 0))
            else:
                res = {"ok": True, "traits": _mm.list_gracie_traits(db_fn, limit=100)}
        elif name == "inspect_my_github":
            res = inspect_my_github(section=a.get("section", "overview"))
        elif name == "inspect_my_ui":
            res = inspect_my_ui(settings=settings)
        elif name == "jellyfin_power":
            res = jellyfin_power(a.get("action", "status"))
        else:
            return None
        log_audit(db_fn, name, True, _safe_audit_args(name, a))
        return res
    except Exception as e:
        log_audit(db_fn, name, False, f"{type(e).__name__}: {str(e)[:180]}")
        raise
