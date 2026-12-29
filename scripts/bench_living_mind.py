#!/usr/bin/env python3
"""Measure the living mind on local Ollama vs the cloud provider.

Run this on the Pi (it needs the Pi's Ollama and the saved Gemini/Turbo settings):

    python3 scripts/bench_living_mind.py --write-doc

It runs a few living-mind tasks (wake JSON, tool choice, short check-in), records
latency, tokens, cost, JSON validity, and tool-call validity, then writes the
table into docs/living-mind-results.md between the BENCH markers. It never reads
or prints any API key. The default living provider stays cloud until local passes.
"""
import argparse
import json
import os
import re
import socket
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import autonomy  # noqa: E402
import server  # noqa: E402

TASKS = [
    ("wake_json", "json", (
        "You are Gracie, awake in your own loft. Choose one small intention and say why. "
        "Return ONLY valid JSON with this shape: "
        '{"intention": {"what": "short first-person phrase", "why": "real reason", '
        '"action": "rest|read|journal|brew", "duration_min": 10}, "next_wake_min": 30}'
    )),
    ("tool_choice", "json", (
        "You are Gracie. Your hands include: - brew(item*): brew a cafecito; "
        "- read(pages): read your book; - journal(entry*): write in your journal. "
        "You want a warm cafecito. Choose the right tool. Return ONLY valid JSON: "
        '{"tools": [{"name": "exact tool name", "args": {}}]}'
    )),
    ("short_checkin", "text", (
        "You are Gracie. Write one short, warm check-in message to Isaac (1-2 sentences). "
        "Reply with only the message."
    )),
]
JSON_RE = re.compile(r"\{.*\}", re.S)


def _load_settings():
    settings = {}
    key = ""
    try:
        settings = server.get_settings()
        key = server.turbo_key()
    except Exception:
        pass
    settings = dict(settings or {})
    settings.setdefault("model", os.environ.get("GRACIE_LOCAL_MODEL", "qwen2.5:3b"))
    settings.setdefault("turbo_model", "gemini-flash-lite-latest")
    settings["cloud_daily_cap_usd"] = max(1.0, float(settings.get("cloud_daily_cap_usd") or 0.0))
    key = key or os.environ.get("GEMINI_API_KEY", "")
    return settings, key


def _make_db():
    td = tempfile.mkdtemp(prefix="gracie-bench-")
    path = os.path.join(td, "bench.db")

    def db_fn():
        c = sqlite3.connect(path)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    autonomy.init_autonomy_db(db_fn)
    return db_fn, td


def _parse_json(txt):
    if not isinstance(txt, str):
        return None
    m = JSON_RE.search(txt)
    try:
        obj = json.loads(m.group(0) if m else txt)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _check(task, kind, txt):
    if kind == "text":
        return bool(str(txt or "").strip())
    obj = _parse_json(txt)
    if not isinstance(obj, dict):
        return False
    if task == "wake_json":
        intent = obj.get("intention")
        return isinstance(intent, dict) and bool(intent.get("action")) and bool(intent.get("why"))
    if task == "tool_choice":
        calls = obj.get("tools")
        return isinstance(calls, list) and bool(calls) and isinstance(calls[0], dict) and calls[0].get("name") == "brew"
    return True


def _run_provider(provider, settings, key):
    local_settings = dict(settings, mind_living_provider=provider)
    if provider == "local":
        local_settings["model"] = settings.get("model") or os.environ.get("GRACIE_LOCAL_MODEL", "qwen2.5:3b")
    db_fn, td = _make_db()
    results = []
    try:
        for task, kind, prompt in TASKS:
            with db_fn() as c:
                mark = c.execute("SELECT COALESCE(MAX(id),0) FROM mind_calls").fetchone()[0]
            t0 = time.time()
            err = ""
            txt = ""
            try:
                txt, _engine = autonomy.call_autonomy_llm(prompt, local_settings, api_key=key, role="living",
                                                          db_fn=db_fn, trigger="bench_" + provider, max_tokens=320)
            except Exception as e:
                err = str(e)[:200]
            latency_ms = int((time.time() - t0) * 1000)
            with db_fn() as c:
                rows = [dict(r) for r in c.execute("SELECT * FROM mind_calls WHERE id > ? ORDER BY id", (mark,)).fetchall()]
            tokens = sum(int(r["total_tokens"] or 0) for r in rows)
            cost = round(sum(float(r["cost_usd"] or 0.0) for r in rows), 6)
            models = ", ".join(dict.fromkeys(str(r["model"]) for r in rows if r.get("model")))
            ok = (not err) and _check(task, kind, txt)
            results.append({"task": task, "ok": ok, "error": err, "latency_ms": latency_ms,
                            "tokens": tokens, "cost_usd": cost, "model": models})
    finally:
        try:
            import shutil
            shutil.rmtree(td, ignore_errors=True)
        except Exception:
            pass
    return results


def _summary(provider, rows):
    lats = [r["latency_ms"] for r in rows]
    return {
        "provider": provider,
        "runs": len(rows),
        "passed": sum(1 for r in rows if r["ok"]),
        "median_ms": int(statistics.median(lats)) if lats else 0,
        "tokens": sum(r["tokens"] for r in rows),
        "cost_usd": round(sum(r["cost_usd"] for r in rows), 6),
        "models": ", ".join(dict.fromkeys(r["model"] for r in rows if r["model"])),
        "rows": rows,
    }


def _markdown(summaries):
    lines = [
        "Run at **%s** on `%s`." % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), socket.gethostname()),
        "",
        "| Provider | Tasks passed | Median latency | Total tokens | Total cost | Model |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for s in summaries:
        lines.append("| %s | %d/%d | %d ms | %d | $%.6f | %s |" % (
            s["provider"], s["passed"], s["runs"], s["median_ms"], s["tokens"], s["cost_usd"], s["models"] or "—"))
    lines.append("")
    lines.append("| Task | Provider | OK | Latency | Tokens | Cost | Error |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for s in summaries:
        for r in s["rows"]:
            lines.append("| %s | %s | %s | %d ms | %d | $%.6f | %s |" % (
                r["task"], s["provider"], "yes" if r["ok"] else "no", r["latency_ms"], r["tokens"],
                r["cost_usd"], (r["error"] or "").replace("|", "/")[:120]))
    return "\n".join(lines)


def _write_doc(md):
    path = os.path.join(ROOT, "docs", "living-mind-results.md")
    start, end = "<!-- BENCH:START -->", "<!-- BENCH:END -->"
    try:
        with open(path, encoding="utf-8") as f:
            old = f.read()
    except Exception:
        old = "# Local vs cloud: living mind results\n\n" + start + "\n" + end + "\n"
    block = start + "\n" + md + "\n" + end
    if start in old and end in old:
        new = old[:old.index(start)] + block + old[old.index(end) + len(end):]
    else:
        new = old.rstrip() + "\n\n" + block + "\n"
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write-doc", action="store_true", help="write the result table into docs/living-mind-results.md")
    ap.add_argument("--only", choices=("local", "cloud"), help="run only one provider")
    args = ap.parse_args(argv)
    settings, key = _load_settings()
    providers = [args.only] if args.only else ["local", "cloud"]
    summaries = []
    for provider in providers:
        print("Running living-mind bench on %s..." % provider)
        rows = _run_provider(provider, settings, key)
        summaries.append(_summary(provider, rows))
    md = _markdown(summaries)
    print()
    print(md)
    if args.write_doc:
        print("\nWrote " + _write_doc(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
