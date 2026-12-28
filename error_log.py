"""Central error log and GitHub issue reporter for Gracie.

Errors from the server, chat loop, autonomy heartbeat and update script go to
one SQLite table (`error_log`). Each entry is redacted (tokens, keys, chat
text), deduplicated by a fingerprint, and capped in size.

When GRACIE_GITHUB_ERROR_TOKEN is set, the heartbeat posts unreported entries
as GitHub issues. Without a token the reporter is off and errors stay local.
Set GRACIE_ERROR_REPORT=off to keep the token but pause reporting.
Optional: GRACIE_GITHUB_ERROR_REPO (default ispence2/gracie-pi-agent).
"""
import contextlib
import hashlib
import json
import os
import re
import sqlite3
import traceback as _traceback
import urllib.error
import urllib.request
from datetime import datetime

DEFAULT_REPO = "ispence2/gracie-pi-agent"
MAX_ROWS = 300
MAX_PER_DAY = 3
MAX_TRIES = 3
RETRY_AFTER_MIN = 15
API_URL = "https://api.github.com/repos/%s/issues"

# --------------------------------------------------------------------------- redaction
_SECRET_PATTERNS = [
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(bearer\s+)?[A-Za-z0-9._\-+/=]{8,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]{8,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b(token|api[_-]?key|apikey|password|passwd|secret|shortcut_token|cookie)\b\s*[:=]\s*['\"]?[^\s'\",}&]+"), r"\1=[REDACTED]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{8,}\b"), "[REDACTED]"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{16,}\b"), "[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"), "[REDACTED]"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b"), "[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED]"),
    (re.compile(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1[REDACTED]@"),
    # JSON-style chat fields that can carry user or assistant text.
    (re.compile(r"(?i)([\"'](?:content|messages?|prompt|reply|answer|user_text|assistant_text)[\"']\s*:\s*)(\"[^\"\n]{12,}\"|'[^'\n]{12,}')"), r'\1"[REDACTED]"'),
    (re.compile(r"(?i)(\b(?:isaac|user|human|assistant)\s*:\s*)[^\n]{12,}"), r"\1[REDACTED]"),
]


def redact(text, sensitive=None):
    """Remove tokens, keys and chat text from a string."""
    s = "" if text is None else str(text)
    for item in (sensitive or []):
        item = ("" if item is None else str(item)).strip()
        if len(item) >= 4:
            s = s.replace(item, "[REDACTED]")
    for pat, repl in _SECRET_PATTERNS:
        s = pat.sub(repl, s)
    return s


# --------------------------------------------------------------------------- noise filter
_NOISE_RE = re.compile(
    r"(?i)(connection refused|connection reset|broken pipe|timed?\s?out|timeout|temporar(?:y|ily) failure|"
    r"name or service not known|nodename nor servname|no route to host|network is unreachable|"
    r"failed to establish a new connection|max retries exceeded|remote end closed|bad status line|"
    r"ollama.{0,40}(not running|unavailable|refused|not found|offline|oom|out of memory)|"
    r"http\s*(?:429|5\d\d)|rate limit|quota exceeded|high demand|overloaded|service unavailable|"
    r"invalid api key|api key not valid|unauthorized|forbidden|"
    r"database is locked|disk i/o error|no such host)"
)
_CODE_ERROR_TYPES = {
    "KeyError", "TypeError", "AttributeError", "IndexError", "NameError", "UnboundLocalError",
    "ZeroDivisionError", "ValueError", "SyntaxError", "IndentationError", "ImportError",
    "ModuleNotFoundError", "TabError", "LookupError", "ArithmeticError",
}


def is_noise(exc=None, message=""):
    """True for network, LLM-offline, rate-limit and similar expected states, not code bugs."""
    name = type(exc).__name__ if exc is not None else ""
    if name in ("KeyboardInterrupt", "SystemExit", "GeneratorExit"):
        return True
    if name in _CODE_ERROR_TYPES:
        return False
    if isinstance(exc, urllib.error.HTTPError):
        return True
    if isinstance(exc, (ConnectionError, TimeoutError, urllib.error.URLError)):
        return True
    text = ("%s %s" % (message or "", "" if exc is None else str(exc))).strip()
    return bool(_NOISE_RE.search(text))


# --------------------------------------------------------------------------- storage
def init_error_db(db_fn):
    with db_fn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS error_log(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fingerprint TEXT NOT NULL,
            source TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL,
            traceback TEXT NOT NULL DEFAULT '',
            context TEXT NOT NULL DEFAULT '',
            count INTEGER NOT NULL DEFAULT 1,
            first_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            last_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            reported_at TEXT,
            issue_number INTEGER,
            issue_url TEXT NOT NULL DEFAULT '',
            report_tries INTEGER NOT NULL DEFAULT 0,
            last_try_at TEXT
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_error_log_fp ON error_log(fingerprint)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_error_log_reported ON error_log(reported_at)")


def make_fingerprint(source, kind, message):
    norm = re.sub(r"0x[0-9a-fA-F]+|\b\d+\b", "#", "" if message is None else str(message))
    norm = re.sub(r"\s+", " ", norm).strip().lower()[:160]
    return hashlib.sha1(("%s|%s|%s" % (source, kind, norm)).encode("utf-8")).hexdigest()[:16]


def log_error(db_fn, source, exc=None, message="", context="", sensitive=None):
    """Store one error, redacted and deduplicated. Never raises. Returns info dict or None."""
    try:
        if is_noise(exc, message):
            return None
        kind = type(exc).__name__ if exc is not None else "Error"
        msg_plain = str(message or "").strip() or ("%s: %s" % (kind, exc if exc is not None else "Unknown error"))
        tb = ""
        if exc is not None:
            tb = "".join(_traceback.format_exception(type(exc), exc, exc.__traceback__))[-4000:]
        msg = redact(msg_plain, sensitive)[:500]
        tb = redact(tb, sensitive)[:4000]
        ctx = redact(context or "", sensitive)[:2000]
        fp = make_fingerprint(source, kind, msg)
        init_error_db(db_fn)
        with db_fn() as c:
            row = c.execute(
                "SELECT id FROM error_log WHERE fingerprint=? ORDER BY id DESC LIMIT 1", (fp,)
            ).fetchone()
            if row:
                c.execute(
                    "UPDATE error_log SET count=count+1, last_at=datetime('now','localtime'), message=?, traceback=?, context=? WHERE id=?",
                    (msg, tb, ctx, row["id"]),
                )
                rid = row["id"]
            else:
                cur = c.execute(
                    "INSERT INTO error_log(fingerprint, source, kind, message, traceback, context) VALUES(?,?,?,?,?,?)",
                    (fp, source, kind, msg, tb, ctx),
                )
                rid = cur.lastrowid
            c.execute(
                "DELETE FROM error_log WHERE reported_at IS NOT NULL AND id NOT IN "
                "(SELECT id FROM error_log ORDER BY id DESC LIMIT ?)", (MAX_ROWS,)
            )
        return {"id": rid, "fingerprint": fp, "noise": False, "stored": True}
    except Exception:
        return None


def list_errors(db_fn, limit=50):
    init_error_db(db_fn)
    limit = max(1, min(200, int(limit or 50)))
    with db_fn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id, fingerprint, source, kind, message, traceback, context, count, first_at, last_at, "
            "reported_at, issue_number, issue_url, report_tries, last_try_at FROM error_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()]
    return rows


# --------------------------------------------------------------------------- reporter
def reporter_config(settings=None):
    tok = (os.environ.get("GRACIE_GITHUB_ERROR_TOKEN") or "").strip()
    repo = (os.environ.get("GRACIE_GITHUB_ERROR_REPO") or "").strip() or DEFAULT_REPO
    off = (os.environ.get("GRACIE_ERROR_REPORT") or "").strip().lower() in ("0", "off", "false", "no")
    return {"enabled": bool(tok) and not off, "token": tok, "repo": repo}


def errors_snapshot(db_fn, limit=50, settings=None):
    cfg = reporter_config(settings)
    init_error_db(db_fn)
    with db_fn() as c:
        total = int(c.execute("SELECT COUNT(*) FROM error_log").fetchone()[0])
        unreported = int(c.execute("SELECT COUNT(*) FROM error_log WHERE reported_at IS NULL").fetchone()[0])
        reported = total - unreported
        last_24h = int(c.execute(
            "SELECT COUNT(*) FROM error_log WHERE last_at >= datetime('now','localtime','-1 day')"
        ).fetchone()[0])
    return {
        "ok": True,
        "reporter": {"enabled": cfg["enabled"], "repo": cfg["repo"], "max_per_day": MAX_PER_DAY},
        "counts": {"total": total, "unreported": unreported, "reported": reported, "last_24h": last_24h},
        "errors": list_errors(db_fn, limit=limit),
    }


def _issue_title(row):
    first = re.sub(r"\s+", " ", str(row.get("message") or "")).strip()
    return ("[auto] %s: %s" % (row.get("source") or "error", first))[:180]


def _issue_body(row, version="", repo=""):
    def _safe(s, n):
        s = str(s or "").replace("```", "'''")
        return s[:n]
    lines = [
        "Gracie %s reported this error on its own." % (version or "unknown version"),
        "",
        "- Source: `%s`" % _safe(row.get("source"), 60),
        "- Error: `%s`" % _safe(row.get("kind"), 80),
        "- First seen: %s" % (row.get("first_at") or "?"),
        "- Last seen: %s (seen %s times)" % (row.get("last_at") or "?", row.get("count") or 1),
        "- Fingerprint: `%s`" % _safe(row.get("fingerprint"), 40),
        "",
    ]
    if row.get("context"):
        lines += ["Context:", "````", _safe(row.get("context"), 2000), "````", ""]
    if row.get("traceback"):
        lines += ["Traceback:", "````", _safe(row.get("traceback"), 4000), "````", ""]
    lines += [
        "_Automatic report from the Pi. Tokens and chat text are redacted before sending. "
        "Local copy: `/api/errors`._",
    ]
    return "\n".join(lines)


def _parse_dt(s):
    try:
        return datetime.strptime(str(s), "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def maybe_report_issue(db_fn, settings=None, version="", token=None, repo=None, opener=None,
                       now=None, max_per_day=MAX_PER_DAY, max_tries=MAX_TRIES,
                       retry_after_min=RETRY_AFTER_MIN):
    """Post unreported entries to GitHub as issues. Off without a token. Never raises."""
    try:
        cfg = reporter_config(settings)
        tok = (cfg["token"] if token is None else str(token or "")).strip()
        if token is None and not cfg["enabled"]:
            return {"ok": True, "sent": 0, "skipped": "no_token"}
        if not tok:
            return {"ok": True, "sent": 0, "skipped": "no_token"}
        repo_name = (repo or cfg["repo"] or DEFAULT_REPO).strip()
        now = now or datetime.now()
        now_s = now.strftime("%Y-%m-%d %H:%M:%S")
        today = now.strftime("%Y-%m-%d")
        init_error_db(db_fn)
        with db_fn() as c:
            sent_today = int(c.execute(
                "SELECT COUNT(*) FROM error_log WHERE reported_at IS NOT NULL AND substr(reported_at,1,10)=?", (today,)
            ).fetchone()[0])
            rows = [dict(r) for r in c.execute(
                "SELECT * FROM error_log WHERE reported_at IS NULL AND report_tries < ? ORDER BY id ASC LIMIT 20",
                (max_tries,),
            ).fetchall()]
        budget = max(0, int(max_per_day) - sent_today)
        if budget <= 0:
            return {"ok": True, "sent": 0, "skipped": "daily_cap", "repo": repo_name}
        if not rows:
            return {"ok": True, "sent": 0, "skipped": "nothing_to_send", "repo": repo_name}
        post = opener or urllib.request.urlopen
        sent, errors = 0, []
        for row in rows:
            if sent >= budget:
                break
            last_try = _parse_dt(row.get("last_try_at") or "")
            if last_try and (now - last_try).total_seconds() < retry_after_min * 60:
                continue
            payload = json.dumps({
                "title": _issue_title(row),
                "body": _issue_body(row, version=version, repo=repo_name),
                "labels": ["auto-report"],
            }).encode("utf-8")
            req = urllib.request.Request(
                API_URL % repo_name, data=payload, method="POST",
                headers={
                    "Authorization": "Bearer " + tok,
                    "Accept": "application/vnd.github+json",
                    "Content-Type": "application/json",
                    "User-Agent": "Gracie-Error-Reporter",
                    "X-GitHub-Api-Version": "2022-11-28",
                },
            )
            try:
                with post(req, timeout=15) as resp:
                    data = json.loads((resp.read() or b"{}").decode("utf-8", "replace") or "{}")
                num = int(data.get("number") or 0)
                url = str(data.get("html_url") or "")
                with db_fn() as c:
                    c.execute(
                        "UPDATE error_log SET reported_at=?, issue_number=?, issue_url=?, report_tries=report_tries+1, last_try_at=? WHERE id=?",
                        (now_s, num, url, now_s, row["id"]),
                    )
                sent += 1
            except Exception as e:
                with db_fn() as c:
                    c.execute(
                        "UPDATE error_log SET report_tries=report_tries+1, last_try_at=? WHERE id=?",
                        (now_s, row["id"]),
                    )
                errors.append(redact(str(e))[:160])
        return {
            "ok": True, "sent": sent, "repo": repo_name,
            "skipped": "" if sent else ("daily_cap" if budget <= 0 else "throttled"),
            "errors": errors[:3],
        }
    except Exception:
        return {"ok": False, "sent": 0, "skipped": "error"}


# --------------------------------------------------------------------------- CLI (update script)
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Record one error in Gracie's error_log table.")
    ap.add_argument("--db", required=True)
    ap.add_argument("--source", default="update")
    ap.add_argument("--message", required=True)
    ap.add_argument("--context", default="")
    args = ap.parse_args()

    class UpdateError(Exception):
        pass

    @contextlib.contextmanager
    def _db():
        c = sqlite3.connect(args.db, timeout=5)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    print(json.dumps(log_error(_db, args.source, UpdateError(args.message), context=args.context) or {}))
