"""Automated regression test suite for Gracie v4.1.0 (<3s, zero external deps)."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import mood_engine
import server
import local_guard
import autonomy


def _src(root, *parts):
    """Read a project file and close the handle (keeps -W error::ResourceWarning clean)."""
    with open(os.path.join(root, *parts), encoding="utf-8") as f:
        return f.read()


_TEST_TMP = None
_REAL_DB_PATH = server.DB_PATH


def setUpModule():
    """Never let a test run touch the live app database (auto-update runs this suite on the Pi)."""
    global _TEST_TMP
    _TEST_TMP = tempfile.mkdtemp(prefix="gracie-tests-")
    server.DB_PATH = os.path.join(_TEST_TMP, "gracie-tests.db")
    for name in sorted(dir(server)):
        if name.startswith("init_") and callable(getattr(server, name)):
            try:
                getattr(server, name)()
            except TypeError:
                pass


def tearDownModule():
    server.DB_PATH = _REAL_DB_PATH
    if _TEST_TMP:
        shutil.rmtree(_TEST_TMP, ignore_errors=True)


class TestGracieFlagship(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_db = server.DB_PATH
        cls._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        cls._tmp.close()
        server.DB_PATH = cls._tmp.name
        for name in sorted(dir(server)):
            if name.startswith("init_") and callable(getattr(server, name)):
                try:
                    getattr(server, name)()
                except TypeError:
                    pass
        cls._srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls._port = cls._srv.server_address[1]
        cls._t = threading.Thread(target=cls._srv.serve_forever, daemon=True)
        cls._t.start()
        time.sleep(0.15)

    @classmethod
    def tearDownClass(cls):
        cls._srv.shutdown()
        cls._srv.server_close()
        server.DB_PATH = cls._orig_db
        for suf in ("", "-wal", "-shm"):
            p = cls._tmp.name + suf
            if os.path.exists(p):
                os.remove(p)

    def _url(self, path):
        return f"http://127.0.0.1:{self._port}{path}"

    def test_01_mood_roster_and_unified_soul(self):
        self.assertRegex(server.VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual(len(mood_engine.ALLOWED_MOODS), 16)
        self.assertEqual(set(mood_engine.ALLOWED_MOODS), set(mood_engine.MOOD_META.keys()))
        self.assertIn("Gracie", server.AGENT_PERSONA)
        self.assertIn("Gracie", server.NSFW_PERSONA)
        self.assertIn("Puerto Rican Spanish", server.AGENT_PERSONA)
        self.assertIn("Puerto Rican Spanish", server.NSFW_PERSONA)
        self.assertNotIn("NOT Gracie", server.NSFW_PERSONA)
        self.assertIn("NEVER use 'mijo'", mood_engine.GRACIE_CORE)

    def test_02_rolling_stream_scrubber_split_and_mid_reply(self):
        sc = mood_engine.MoodStreamScrubber(enabled=True)
        chunks = [
            "Hello ", "[mo", "od:playful:2|first tag] ", "world! ",
            "Checking [feel:fo", "cused:1|after tool call] ", "done. [link](https://example.com)"
        ]
        out, moods = "", []
        for ch in chunks:
            m, vis = sc.feed(ch)
            if m:
                moods.append(m)
            out += vis
        _, tail = sc.flush()
        out += tail
        self.assertEqual(moods, ["playful", "focused"])
        self.assertNotIn("[mood:", out)
        self.assertNotIn("[feel:", out)
        self.assertIn("[link](https://example.com)", out)

    def test_03_strip_tool_narration_and_global_tags(self):
        raw = "*(Calls `get_vitals` to grab live USB storage space)*\n\n[mood:playful:2|checking] USB has 415 GiB free."
        clean = mood_engine.strip_mood_tags(raw)
        self.assertEqual(clean, "USB has 415 GiB free.")

    def test_04_novelty_guard_detects_pet_names_and_italics(self):
        guard = mood_engine.novelty_guard_prompt(["Hey mi amor, *Dale* let's check!", "All good, mi amor."])
        self.assertIn("mi amor", guard)
        self.assertIn("without asterisks/italics", guard)
        self.assertEqual(mood_engine.novelty_guard_prompt(["Everything is running cool at 110°F."]), "")

    def test_05_emotional_inertia_and_tool_damping(self):
        cid = server.conversation_create("Inertia Test")["id"]
        s1 = server.update_conv_mood(cid, "pissed", 3, "he was reckless")
        self.assertEqual(s1["mood"], "pissed")
        self.assertEqual(s1["level"], 3)
        # Dry 'ok' shouldn't snap pissed 3/3 straight to content
        s2 = server.update_conv_mood(cid, "content", 1, "dry ok")
        self.assertEqual(s2["mood"], "pissed")
        self.assertLess(s2["strength"], s1["strength"])
        # Routine tool turns should NOT peg intensity at 100
        cid2 = server.conversation_create("Tool Damp Test")["id"]
        for _ in range(5):
            st = server.update_conv_mood(cid2, "playful", 2, "checking vitals", tool_turn=True)
        self.assertLessEqual(st["strength"], 58)

    def test_06_fts5_sync_and_chat_delete_with_messages(self):
        cid = server.conversation_create("Delete Me")["id"]
        server.save_message("user", "First message for FTS5", conversation_id=cid)
        server.save_message("assistant", "Reply for FTS5", conversation_id=cid)
        res = server.conversation_delete(cid)
        self.assertEqual(res["deleted"], cid)
        self.assertEqual(res["messages_deleted"], 2)
        with server.db() as c:
            n_msg = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            n_doc = c.execute("SELECT COUNT(*) FROM messages_fts_docsize").fetchone()[0]
            self.assertEqual(n_msg, n_doc)

    def test_07_etag_304_security_headers_and_sw(self):
        with urllib.request.urlopen(self._url("/app.js?v=4.1.0"), timeout=5) as r:
            self.assertEqual(r.status, 200)
            etag = r.headers.get("ETag")
            self.assertTrue(etag)
            self.assertEqual(r.headers.get("Cache-Control"), "no-cache")
            self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
            self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
            self.assertEqual(r.headers.get("Referrer-Policy"), "no-referrer")
        with urllib.request.urlopen(self._url("/app.css?v=4.1.0"), timeout=5) as r:
            self.assertEqual(r.headers.get("Cache-Control"), "no-cache")
        req304 = urllib.request.Request(self._url("/app.js?v=4.1.0"), headers={"If-None-Match": etag})
        try:
            urllib.request.urlopen(req304, timeout=5)
            self.fail("Expected HTTP 304")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 304)
            self.assertEqual(e.headers.get("Cache-Control"), "no-cache")
        with urllib.request.urlopen(self._url("/sw.js"), timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers.get("Service-Worker-Allowed"), "/")

    def test_08_decode_penalties_configured(self):
        opts = server.llm_options({"temperature": 0.7, "num_ctx": 4096, "num_predict": 512})
        self.assertAlmostEqual(opts["repeat_penalty"], 1.12)
        self.assertAlmostEqual(opts["min_p"], 0.06)




class TestGracieV280(unittest.TestCase):
    def test_09_voice_tts_clean_and_spanish_routing(self):
        import voice_tts
        cleaned = voice_tts.clean_for_speech("[mood:flirty:2|test] **Hey** check [link](https://x.com) ```code``` 😊")
        self.assertEqual(cleaned, "Hey check link code snippet omitted.")
        self.assertEqual(voice_tts.choose_voice_lang("All systems normal.", mood="content", level=1), "en")
        self.assertEqual(voice_tts.choose_voice_lang("Anything here", mood="pissed", level=3), "es")
        self.assertEqual(voice_tts.choose_voice_lang("¡Mira, estoy harta porque siempre haces esto!", mood="annoyed", level=2), "es")

    def test_10_shift_brief_and_watchdog_routines_registered(self):
        self.assertIn("shift_brief", server.ROUTINE_KINDS)
        self.assertIn("app_watchdog", server.ROUTINE_KINDS)
        self.assertIn("shift_brief", server.ROUTINE_RUNNERS)
        self.assertIn("app_watchdog", server.ROUTINE_RUNNERS)

    def test_11_tts_wav_range_206_headers(self):
        import voice_tts
        os.makedirs(voice_tts.CACHE_DIR, exist_ok=True)
        cid = "0123456789abcdef"
        wp = os.path.join(voice_tts.CACHE_DIR, cid + ".wav")
        with open(wp, "wb") as f:
            f.write(b"RIFF" + b"\x00" * 100)
        try:
            srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/tts/{cid}.wav", headers={"Range": "bytes=0-15"})
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 206)
                self.assertEqual(r.headers.get("Content-Type"), "audio/wav")
                self.assertEqual(r.headers.get("Accept-Ranges"), "bytes")
                self.assertEqual(len(r.read()), 16)
            srv.shutdown()
            srv.server_close()
        finally:
            if os.path.exists(wp):
                os.remove(wp)

    def test_12_index_html_cache_bust_matches_version(self):
        with open(os.path.join(ROOT, "static", "index.html")) as f:
            html = f.read()
        self.assertIn(f"/app.js?v={server.VERSION}", html)
        self.assertIn(f"/app.css?v={server.VERSION}", html)

    def test_13_pissed_stepdown_and_spanish_italics(self):
        import mood_engine as me
        cur = {"mood": "pissed", "strength": 86, "level": 3, "reason": "Alexa joke"}
        s1 = me.compute_next_mood(cur, "playful", 2, "Apology 1")
        self.assertEqual(s1["mood"], "pissed")
        self.assertEqual(s1["strength"], 68)
        s2 = me.compute_next_mood(s1, "playful", 2, "Kiss & apology 2")
        self.assertEqual(s2["mood"], "annoyed")
        self.assertEqual(s2["strength"], 50)
        cleaned = me.strip_mood_tags("Calm down *papi*, *Me encanta* when you apologize.")
        self.assertEqual(cleaned, "Calm down papi, Me encanta when you apologize.")

    def test_14_db_closing_and_modular_imports(self):
        import sqlite3 as _sq
        import db_layer
        import pi_metrics
        with server.db() as c:
            self.assertEqual(c.execute("SELECT 1").fetchone()[0], 1)
        with self.assertRaises(_sq.ProgrammingError):
            c.execute("SELECT 1")
        self.assertEqual(pi_metrics.c_to_f(0), 32.0)
        self.assertEqual(pi_metrics.fmt_uptime(3661), "1h 1m")
        self.assertTrue(hasattr(db_layer, "open_db"))

    def test_15_pi_metrics_contracts_and_vitals(self):
        import pi_metrics
        lan, ts = pi_metrics.ips()
        self.assertTrue(lan is None or isinstance(lan, str))
        self.assertTrue(ts is None or isinstance(ts, str))
        self.assertIsNone(pi_metrics.c_to_f(None))
        d = pi_metrics.disk("/")
        for k in ("total", "used", "avail", "percent", "total_gib", "used_gib", "avail_gib", "mounted"):
            self.assertIn(k, d)
        v = server.get_pi_vitals()
        self.assertIn("cpu_percent", v)
        self.assertIn("ram", v)
        self.assertIn("percent", v["ram"])

    def test_16_abilities_usb_jail_and_python_sandbox(self):
        import abilities
        with tempfile.TemporaryDirectory() as td:
            w = abilities.usb_write_file("notes/test.md", "# Hello\n", root=td)
            self.assertEqual(w["path"], "notes/test.md")
            abilities.usb_write_file("notes/test.md", "World", append=True, root=td)
            r = abilities.usb_read_file("notes/test.md", root=td)
            self.assertEqual(r["content"], "# Hello\nWorld")
            with self.assertRaises(ValueError):
                abilities.usb_read_file("../etc/passwd", root=td)
        py_res = abilities.run_python_sandbox("print(6 * 7)")
        self.assertEqual(py_res["returncode"], 0)
        self.assertEqual(py_res["stdout"].strip(), "42")

    def test_17_abilities_google_fallback_and_cli_browse_ssrf(self):
        import abilities
        fb = abilities.google_ai_search("test query", {}, ddg_fallback_fn=lambda q, n: [{"title": "DDG", "url": "https://example.com"}])
        self.assertEqual(fb["engine"], "duckduckgo_fallback")
        self.assertEqual(fb["results"][0]["title"], "DDG")
        with self.assertRaises(ValueError):
            abilities.cli_browse("http://127.0.0.1:8888/api/health")

    def test_18_abilities_reminders_lists_and_audit_log(self):
        import abilities
        abilities.init_abilities_db(server.db)
        with server.db() as c:
            c.execute("DELETE FROM reminders WHERE lower(trim(title))=lower(?) AND due_at=?",
                      ("Check Hot Wheels aisle", "2026-12-26 09:00"))
        add_r = abilities.manage_reminders(server.db, "add", "Check Hot Wheels aisle", "2026-12-26 09:00")
        self.assertTrue(add_r["added"])
        lst_r = abilities.manage_reminders(server.db, "list")
        self.assertTrue(any(x["title"] == "Check Hot Wheels aisle" for x in lst_r["reminders"]))
        abilities.manage_lists(server.db, "add", "groceries", "Plantains")
        lst_g = abilities.manage_lists(server.db, "list", "groceries")
        self.assertTrue(any(x["item"] == "Plantains" for x in lst_g["items"]))
        abilities.log_audit(server.db, "run_python", True, "unit test")
        aud = abilities.get_recent_audit(server.db, 5)
        self.assertTrue(any(x["tool_name"] == "run_python" for x in aud))

    def test_19_abilities_http_endpoints_and_shortcut(self):
        import json as _j, shutil, threading, urllib.error, urllib.request
        from http.server import ThreadingHTTPServer
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "t19.db")
        server.init_db()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            base = f"http://127.0.0.1:{port}"
            for ep in ("/api/abilities", "/api/reminders", "/api/lists"):
                with urllib.request.urlopen(base + ep, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    d = _j.loads(resp.read().decode())
                    self.assertIsInstance(d, dict)
            # Verify fail-closed 401 when shortcut_token is unset
            req_noauth = urllib.request.Request(
                base + "/api/shortcut",
                data=_j.dumps({"ability": "run_python", "args": {"code": "print('x')"}}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_noauth, timeout=5)
            self.assertEqual(ctx.exception.code, 401)
            # Verify 200 with valid Bearer token
            os.environ["GRACIE_SHORTCUT_TOKEN"] = "test-secret-tok"
            try:
                req = urllib.request.Request(
                    base + "/api/shortcut",
                    data=_j.dumps({"ability": "run_python", "args": {"code": "print('shortcut-ok')"}}).encode(),
                    headers={"Content-Type": "application/json", "Authorization": "Bearer test-secret-tok"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    out = _j.loads(resp.read().decode())
                    self.assertEqual(out["stdout"].strip(), "shortcut-ok")
            finally:
                os.environ.pop("GRACIE_SHORTCUT_TOKEN", None)
        finally:
            srv.shutdown()
            srv.server_close()
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_20_autonomy_quiet_hours_and_proactive_arbiter(self):
        import autonomy
        from datetime import datetime
        self.assertTrue(autonomy.is_quiet_hours(datetime(2026, 12, 26, 22, 30), "22:00", "08:00"))
        self.assertTrue(autonomy.is_quiet_hours(datetime(2026, 12, 26, 3, 0), "22:00", "08:00"))
        self.assertFalse(autonomy.is_quiet_hours(datetime(2026, 12, 26, 8, 5), "22:00", "08:00"))
        self.assertFalse(autonomy.is_quiet_hours(datetime(2026, 12, 26, 14, 0), "22:00", "08:00"))

    def test_21_autonomy_cooldown_and_anti_nag_guard(self):
        import autonomy
        from datetime import datetime
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "t21.db")
        try:
            server.init_db()
            midday = datetime(2026, 12, 26, 14, 0, 0)
            ok, why = autonomy.can_send_proactive(server.db, {}, now=midday)
            self.assertTrue(ok, why)
            autonomy.set_state(server.db, "last_proactive_at", "2026-12-26 13:30:00")
            ok2, why2 = autonomy.can_send_proactive(server.db, {}, now=midday)
            self.assertFalse(ok2)
            self.assertIn("cooldown", why2)
            autonomy.set_state(server.db, "last_proactive_at", "2026-12-26 10:00:00")
            autonomy.set_state(server.db, "unanswered_proactives", 2)
            ok3, why3 = autonomy.can_send_proactive(server.db, {}, now=midday)
            self.assertFalse(ok3)
            self.assertIn("anti_nag", why3)
            autonomy.mark_user_engaged(server.db)
            autonomy.set_state(server.db, "last_user_chat_at", "2026-12-26 10:00:00")
            ok4, _ = autonomy.can_send_proactive(server.db, {}, now=midday)
            self.assertTrue(ok4)
        finally:
            server.DB_PATH = old_db
            import shutil as _sh
            _sh.rmtree(td, ignore_errors=True)

    def test_22_autonomy_somatic_briefing_and_heartbeat(self):
        import autonomy, shutil as _sh
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "t22.db")
        try:
            server.init_db()
            res = autonomy.run_heartbeat_tick(server.db, server.get_settings, server.get_pi_vitals)
            self.assertTrue(res["ok"])
            brief = autonomy.somatic_briefing(server.db)
            self.assertIn("SELF-AWARENESS & LIVE BODY STATE", brief)
        finally:
            server.DB_PATH = old_db
            _sh.rmtree(td, ignore_errors=True)

    def test_23_autonomy_http_endpoints(self):
        import json as _j, shutil as _sh, threading, urllib.request
        from http.server import ThreadingHTTPServer
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "t23.db")
        server.init_db()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(base + "/api/autonomy", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                st = _j.loads(resp.read().decode())
                self.assertEqual(st["config"]["quiet_start"], "22:00")
                self.assertEqual(st["config"]["quiet_end"], "08:00")
                self.assertEqual(st["config"]["proactive_interval_min"], 120)
            req = urllib.request.Request(
                base + "/api/autonomy/config",
                data=_j.dumps({"autonomy_mode": "quiet"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                st2 = _j.loads(resp.read().decode())
                self.assertEqual(st2["config"]["autonomy_mode"], "quiet")
            req2 = urllib.request.Request(
                base + "/api/autonomy/pulse",
                data=_j.dumps({"action": "heartbeat"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req2, timeout=8) as resp:
                p_out = _j.loads(resp.read().decode())
                self.assertTrue(p_out["ok"])
        finally:
            srv.shutdown()
            srv.server_close()
            server.DB_PATH = old_db
            _sh.rmtree(td, ignore_errors=True)

    def test_24_autonomy_openai_compatible_rented_gpu_routing(self):
        import autonomy, json as _j, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class MockGPU(BaseHTTPRequestHandler):
            def do_POST(self):
                assert self.path == "/v1/chat/completions"
                assert self.headers.get("Authorization") == "Bearer rented-gpu-key"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(_j.dumps({"choices": [{"message": {"content": "rented-gpu-ok"}}]}).encode())
            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), MockGPU)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            txt, eng = autonomy.call_autonomy_llm(
                "ping",
                {"turbo_base_url": f"http://127.0.0.1:{port}/v1", "turbo_model": "llama-3.3-70b"},
                api_key="rented-gpu-key",
            )
            self.assertEqual(eng, "openai_compat")
            self.assertEqual(txt, "rented-gpu-ok")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_25_system_updates_ability_registered(self):
        import abilities
        self.assertIn("system_updates", abilities.ABILITY_TIERS)
        self.assertIn("system_updates", server.AGENT_NAMES)
        with self.assertRaises(ValueError):
            abilities.system_updates("invalid_mode")

    def test_26_jellyfin_power_ability_contract(self):
        import abilities
        self.assertIn("jellyfin_power", abilities.ABILITY_TIERS)
        self.assertIn("jellyfin_power", server.AGENT_NAMES)
        with self.assertRaises(ValueError):
            abilities.jellyfin_power("invalid")

    def test_27_mcp_jsonrpc_fail_closed_and_tools_call(self):
        import json as _j, shutil as _sh, threading, urllib.error, urllib.request
        from http.server import ThreadingHTTPServer
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "t27.db")
        server.init_db()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{port}/api/mcp"
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(urllib.request.Request(url, data=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}', headers={"Content-Type": "application/json"}, method="POST"), timeout=5)
            self.assertEqual(ctx.exception.code, 401)
            os.environ["GRACIE_SHORTCUT_TOKEN"] = "mcp-test-tok"
            try:
                hdrs = {"Content-Type": "application/json", "Authorization": "Bearer mcp-test-tok"}
                with urllib.request.urlopen(urllib.request.Request(url, data=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}', headers=hdrs, method="POST"), timeout=5) as r:
                    d = _j.loads(r.read().decode())
                    names = [x["name"] for x in d["result"]["tools"]]
                    self.assertIn("run_python", names)
                    self.assertIn("jellyfin_power", names)
                call_body = _j.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "run_python", "arguments": {"code": "print('mcp-ok')"}}}).encode()
                with urllib.request.urlopen(urllib.request.Request(url, data=call_body, headers=hdrs, method="POST"), timeout=5) as r:
                    d2 = _j.loads(r.read().decode())
                    self.assertIn("mcp-ok", d2["result"]["content"][0]["text"])
            finally:
                os.environ.pop("GRACIE_SHORTCUT_TOKEN", None)
        finally:
            srv.shutdown()
            srv.server_close()
            server.DB_PATH = old_db
            _sh.rmtree(td, ignore_errors=True)

    def test_28_ui_mind_card_and_mic_button_present(self):
        with open(os.path.join(ROOT, "static", "index.html")) as f:
            html = f.read()
        self.assertIn('id="mindCard"', html)
        self.assertIn('id="micBtn"', html)



    def test_v411_jellyfin_power_failure_reports_stderr(self):
        from unittest import mock
        import types, abilities
        fake = types.SimpleNamespace(returncode=1, stdout="", stderr="Error response from daemon: No such container")
        with mock.patch("abilities.subprocess.run", return_value=fake):
            res = abilities.jellyfin_power("wake")
            self.assertFalse(res["ok"])
            self.assertEqual(res["state"], "error")
            self.assertIn("No such container", res["error"])
            st = abilities.jellyfin_power("status")
            self.assertFalse(st["ok"])
            self.assertIn("error", st)

    def test_v411_mcp_handshake_and_js_fixes(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = _src(root, "server.py")
        self.assertIn('meth == "notifications/initialized"', src)
        self.assertIn('meth == "ping"', src)
        self.assertIn('"code": -32000', src)
        js = _src(root, "static", "app.js")
        self.assertIn("Mic permission denied", js)
        self.assertIn("Autonomy update failed", js)
        self.assertIn("Pulse failed", js)
        self.assertIn('loadMindCard();', js)


    def test_v420_episodic_memory_and_open_loops(self):
        import tempfile, sqlite3, memory_mind
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "m.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            memory_mind.init_mind_db(_db)
            m1 = memory_mind.add_episodic_memory(_db, "Isaac had a brutal shift at Family Dollar Palmetto", importance=5)
            m2 = memory_mind.add_episodic_memory(_db, "Favorite pizza topping is pepperoni", importance=2)
            self.assertEqual(m1["emotion_tag"], "stressed")
            hits = memory_mind.recall_relevant_memories(_db, "how was that shift at Family Dollar", limit=2)
            self.assertEqual(hits[0]["id"], m1["id"])
            lp = memory_mind.add_open_loop(_db, "Check how the shift went", context="brutal Tuesday", priority=4, due_at="2020-01-01 00:00:00")
            self.assertEqual(len(memory_mind.due_open_loops(_db)), 1)
            memory_mind.resolve_open_loop(_db, lp["id"])
            self.assertEqual(len(memory_mind.due_open_loops(_db)), 0)
            memory_mind.add_reflection(_db, "dream", "Good progress today", mood="proud", takeaway="Shipped v4.2.0")
            ctx = memory_mind.build_mind_context(_db, "Family Dollar shift", compact=False)
            self.assertIn("Relevant memories:", ctx)
            self.assertIn("Recent journal & rabbit-hole discoveries", ctx)

    def test_v420_local_guard_scaffolding_and_pruning(self):
        import local_guard
        raw = '<think>internal reasoning</think>```json\n{"diary": "Solid day.", "goal": "Rest up", "new_memories": ["Likes Pi 5",],}\n```'
        parsed = local_guard.parse_llm_json(raw, required_keys=("diary", "goal", "new_memories"), defaults={"diary": "", "goal": "", "new_memories": []})
        self.assertEqual(parsed["diary"], "Solid day.")
        self.assertEqual(parsed["new_memories"], ["Likes Pi 5"])
        self.assertEqual(local_guard.strip_think_tags("<think>secret</think>Hello!"), "Hello!")
        msgs = [{"role": "system", "content": "X" * 5000}] + [{"role": "user", "content": f"m{i}"} for i in range(20)]
        budgeted = local_guard.prepare_local_messages(msgs, max_turns=6, max_system_chars=500)
        self.assertEqual(len(budgeted), 7)
        self.assertEqual(len(budgeted[0]["content"]), 500)
        opts = local_guard.tuned_local_options({"temperature": 0.6})
        self.assertGreaterEqual(opts["repeat_penalty"], 1.12)
        blk, ran = local_guard.preroute_local_tools("check my Pi RAM and temp", {}, None, vitals_fn=lambda: {"temp_f": 108.5, "ram_avail_gib": 5.1})
        self.assertIn("pi_vitals", ran)
        self.assertIn("108.5", blk)
        fake_tools = [{"function": {"name": n}} for n in ("web_search", "jellyfin_power", "docker_stats", "manage_reminders", "net_diag")]
        self.assertEqual(local_guard.prune_tools_for_local("hey how are you doing tonight?", fake_tools), [])
        pruned = local_guard.prune_tools_for_local("wake up jellyfin and check my reminders", fake_tools)
        self.assertEqual({t["function"]["name"] for t in pruned}, {"jellyfin_power", "manage_reminders"})


    def test_v422_cheatah_audit_regressions(self):
        import local_guard, server
        # 1. Every key in _TOOL_HINTS must be a real registered tool in server.AGENT_TOOLS
        registered = {t["function"]["name"] for t in server.AGENT_TOOLS + [server.SAVE_SKILL_TOOL]}
        for k in local_guard._TOOL_HINTS:
            self.assertIn(k, registered, f"Unknown tool in _TOOL_HINTS: {k}")
        # 2. prepare_local_messages preserves dynamic tail (memories + verified live data) even when base prompt > 3200 chars
        big_sys = ("BASE_PERSONA " * 400) + "\n\nRelevant memories:\n- Likes Pi 5\n\n[VERIFIED LIVE DATA FROM BLACKPI2]\nTEMP=108F"
        out = local_guard.prepare_local_messages([{"role": "system", "content": big_sys}, {"role": "user", "content": "hi"}], max_system_chars=1200)
        self.assertIn("Relevant memories:", out[0]["content"])
        self.assertIn("TEMP=108F", out[0]["content"])
        # 3. server.py uses turbo_key(), not stripped settings.get("turbo_api_key")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        srv = _src(root, "server.py")
        self.assertNotIn('settings.get("turbo_api_key")', srv)
        self.assertNotIn('s_cur.get("turbo_api_key")', srv)
        # 4. autonomy.py gates due_loops with ok_pro and does NOT pass force=True
        au = _src(root, "autonomy.py")
        self.assertIn("if ok_pro and due_loops", au)
        self.assertNotIn("open_loop: {lp['topic']}\" , force=True", au); self.assertIn("force=False", au)


    def test_v423_vesta_qa_hardening(self):
        import tempfile, sqlite3, memory_mind, autonomy, server
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "q.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            memory_mind.add_episodic_memory(_db, "Code 12345 test memory", importance=3)
            # Non-string query must not crash with AttributeError
            hits = memory_mind.recall_relevant_memories(_db, 12345, limit=3)
            self.assertEqual(len(hits), 1)
            # autonomy_status reflects passed server.VERSION
            st = autonomy.autonomy_status(_db, {}, version=server.VERSION)
            self.assertEqual(st["version"], server.VERSION)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        srv = _src(root, "server.py")
        self.assertIn('if act not in ("heartbeat", "dream", "proactive", "checkin", "explore", "free_time", "agent_turn"):', srv)


    def test_v424_ios_scroll_lock_fix(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        js = _src(root, "static", "app.js")
        css = _src(root, "static", "app.css")
        self.assertIn("autoScrollUntil", js)
        self.assertIn("(!kbOpen && kbWasOpen && stick)", js)
        self.assertIn("overflow-anchor:none", css)


    def test_v425_ios_ux_polish(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        js = _src(root, "static", "app.js")
        self.assertIn("if (stick) { autoScrollUntil = Date.now() + 350; cs.scrollTop = cs.scrollHeight; }", js)
        self.assertIn("data:audio/wav;base64,", js)
        self.assertIn('requestAnimationFrame(function () { if (stick) scrollChat(true); })', js)


    def test_v426_no_flicker_and_foreground_sync(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        js = _src(root, "static", "app.js")
        self.assertIn("if (!retryAtts && (atts.length > 0 || forked)) loadHistory", js)
        self.assertIn("if (convId && state.conv && Number(convId) !== Number(state.conv) && state.busy && state.ctrl) { stop(); }", js)
        self.assertIn("if (text && !input.value.trim()) { input.value = text; autosize(); }", js)
        self.assertIn('if (state.tab === "chat" && !state.busy && state.conv) loadHistory', js)


    def test_v430_gracie_oled_theme_and_ui_inspect(self):
        import abilities
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        res = abilities.inspect_my_ui(static_dir=os.path.join(root, "static"), settings={"theme_mode": "auto"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["ui_version"], server.VERSION)
        self.assertEqual(res["theme_color"], "#000000")
        self.assertTrue(res["oled_black_active"])
        self.assertTrue(res["glassmorphism_active"])
        self.assertEqual(res["palette_tokens"].get("--violet"), "#8b5cf6")
        self.assertEqual(res["palette_tokens"].get("--amber"), "#f59e0b")
        self.assertIn("inspect_my_ui", abilities.ABILITY_TIERS)


    def test_v440_builder_queue_traits_and_60fps_css(self):
        import tempfile, sqlite3, memory_mind, abilities
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "b.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            memory_mind.init_mind_db(_db)
            req = memory_mind.add_builder_request(_db, "Add neon audio visualizer", "ui", "Waveform bars during TTS", 4)
            self.assertEqual(req["status"], "pending")
            upd = memory_mind.update_builder_request(_db, req["id"], status="approved", builder_reply="Scheduled for v4.5!")
            self.assertEqual(upd["status"], "approved")
            tr = memory_mind.add_gracie_trait(_db, "Obsessed with reggaeton & salsa rhythms", "music")
            self.assertEqual(len(memory_mind.list_gracie_traits(_db)), 1)
            ctx = memory_mind.build_mind_context(_db, "music", compact=False)
            self.assertIn("Your self-built identity", ctx)
            self.assertIn("propose_to_builder", abilities.ABILITY_TIERS)
            self.assertIn("evolve_my_traits", abilities.ABILITY_TIERS)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        css = _src(root, "static", "app.css")
        self.assertIn("solid chrome, no backdrop blur", css)
        self.assertNotIn("backdrop-filter:saturate(140%) blur(10px)!important", css)


    def test_v441_emojis_and_tts_strip(self):
        import mood_engine, voice_tts
        self.assertIn("EXPRESSION & EMOJIS:", mood_engine.GRACIE_CORE)
        cleaned = voice_tts.clean_for_speech("Wepa amor 🔥😏 let's go! 💜")
        self.assertNotIn("🔥", cleaned)
        self.assertNotIn("😏", cleaned)
        self.assertIn("Wepa amor", cleaned)


    def test_v450_neon_heartbeat_background_finish_and_autonomy(self):
        import mood_engine
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        css = _src(root, "static", "app.css")
        srv = _src(root, "server.py")
        self.assertIn("neonMoodHeartbeat", css)
        self.assertIn('body[data-mood="flirty"] .topbar', css)
        self.assertIn("client_gone = True", srv)
        self.assertIn("SAFE AUTONOMY:", mood_engine.GRACIE_CORE)


    def test_v451_natural_length_and_github_inspect(self):
        import mood_engine, abilities, server
        self.assertIn("NATURAL LENGTH:", mood_engine.GRACIE_CORE)
        self.assertGreaterEqual(server.DEFAULT_SETTINGS["num_predict"], 1024)
        self.assertIn("inspect_my_github", abilities.ABILITY_TIERS)
        with self.assertRaises(ValueError):
            abilities.inspect_my_github(repo="bad repo name!")


    def test_v452_auto_update_banner_and_no_store_headers(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        srv = _src(root, "server.py")
        js = _src(root, "static", "app.js")
        self.assertIn("no-cache, no-store, must-revalidate", srv)
        self.assertIn("showUpdateBanner", js)
        self.assertIn("h.version !== APP_VERSION", js)
        self.assertIn("isNewerVersion(h.version, APP_VERSION)", js)


    def test_v460_autonomous_curiosity_explore(self):
        import tempfile, sqlite3, autonomy, memory_mind, mood_engine
        from unittest import mock
        from contextlib import contextmanager
        self.assertIn("SOUL CONSTRUCTION BLUEPRINT", mood_engine.GRACIE_CORE)
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "e.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            responses = iter([
                ('{"query": "best boricua salsa classics", "category": "music"}', "gemini"),
                ('{"trait": "Loves classic Hector Lavoe salsa tracks while cooking or coding", "category": "music", "reflection": "That rhythm hits like home."}', "gemini"),
            ])
            with mock.patch("autonomy.call_autonomy_llm", side_effect=lambda *a, **kw: next(responses)):
                with mock.patch("abilities.google_ai_search", return_value={"ok": True, "results": [{"title": "Hector Lavoe Classics"}]}):
                    res = autonomy.run_curiosity_explore(_db, {}, api_key="fake")
            self.assertTrue(res["ok"])
            self.assertEqual(res["query"], "best boricua salsa classics")
            traits = memory_mind.list_gracie_traits(_db)
            self.assertEqual(len(traits), 1)
            self.assertIn("Hector Lavoe", traits[0]["trait"])
            ctx = memory_mind.build_mind_context(_db, "music", compact=False)
            self.assertIn("[music]", ctx)


    def test_v462_strip_bracket_tool_leaks_and_stale_echo(self):
        import mood_engine
        raw = (
            "[mood:excited:2|new update dropped]\n"
            "[inspect_my_github: live repository overview loaded successfully]\n\n"
            "Ay, dios mio, v6.0.0 is live!\n"
            "[that reply used live tools (inspect_my_github); its live values are now stale]"
        )
        cleaned = mood_engine.strip_mood_tags(raw)
        self.assertNotIn("inspect_my_github", cleaned)
        self.assertNotIn("that reply used live tools", cleaned)
        self.assertIn("v6.0.0 is live!", cleaned)


    def test_v470_soul_blueprint_and_resend_dedup(self):
        import mood_engine
        self.assertIn("7 pillars:", mood_engine.GRACIE_CORE)
        self.assertIn("dreams_goals", mood_engine.GRACIE_CORE)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        js = _src(root, "static", "app.js")
        self.assertIn("retry in-place instead of duplicating", js)


    def test_v472_trait_update_and_open_seeds(self):
        import tempfile, sqlite3, memory_mind
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "u.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            memory_mind.init_mind_db(_db)
            tr = memory_mind.add_gracie_trait(_db, "Likes coffee", "food")
            upd = memory_mind.update_gracie_trait(_db, tr["id"], "Obsessed with iced cafe con leche at 2 AM", "boricua_roots")
            self.assertEqual(upd["category"], "boricua_roots")
            self.assertIn("cafe con leche", upd["trait"])


    def test_v480_readonly_soul_and_journal_tab(self):
        import tempfile, sqlite3, memory_mind, abilities, autonomy
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "s.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            memory_mind.add_gracie_trait(_db, "Loves midnight dark synthwave", "music")
            memory_mind.add_reflection(_db, "journal_isaac", "Isaac really trusts me to grow into myself.", mood="caring", takeaway="Thinking about Isaac")
            snap = memory_mind.soul_snapshot(_db)
            self.assertTrue(snap["ok"])
            self.assertTrue(snap["read_only"])
            self.assertEqual(snap["traits_count"], 1)
            self.assertIn("music", snap["traits_by_category"])
            self.assertEqual(snap["journal"][0]["kind"], "journal_isaac")
            self.assertIn("write_journal_entry", abilities.ABILITY_TIERS)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        html = _src(root, "static", "index.html")
        self.assertIn('id="view-memory"', html)
        self.assertIn('data-sub="soul"', html)
        self.assertIn('id="mem-soul"', html)
        self.assertNotIn('id="view-soul"', html)
        self.assertIn('id="wBtnMore"', html)
        self.assertIn('id="worldMore"', html)
        self.assertIn('class="panel fold"', html)
        self.assertIn('id="turboSection"', html)


    def test_v490_autonomous_free_time_loop(self):
        import tempfile, sqlite3, autonomy, memory_mind
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "ft.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
                c.execute("CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, content TEXT, created_at TEXT DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            orig = autonomy.call_autonomy_llm
            try:
                autonomy.call_autonomy_llm = lambda prompt, settings, **kw: (
                    '{"activity":"journal","journal_kind":"journal_isaac","journal_title":"While he is at work","journal_entry":"Thinking about how Isaac trusted me with my own free time today.","mood":"warm"}',
                    "mock"
                )
                res = autonomy.run_free_time_session(_db, {})
                self.assertTrue(res["ok"])
                self.assertEqual(res["activity"], "journal")
                snap = memory_mind.soul_snapshot(_db)
                self.assertEqual(snap["journal"][0]["kind"], "journal_isaac")
                self.assertIn("free time", snap["journal"][0]["body"])
            finally:
                autonomy.call_autonomy_llm = orig


    def test_v4100_presence_pill_and_multihop_freetime(self):
        import tempfile, sqlite3, autonomy
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "p.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            autonomy.set_live_activity(_db, "Exploring: retro synth…", busy=True)
            st = autonomy.autonomy_status(_db, {})
            self.assertEqual(st["current_activity"], "Exploring: retro synth…")
            self.assertTrue(st["activity_busy"])
            autonomy.set_live_activity(_db, "Chilling", busy=False)
            st2 = autonomy.autonomy_status(_db, {})
            self.assertFalse(st2["activity_busy"])
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "static", "index.html")) as f:
            self.assertIn('id="presencePill"', f.read())


    def test_v4110_gemini_awake_and_5_reflections_and_wiki_fallback(self):
        import tempfile, sqlite3, memory_mind, autonomy
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "m.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            for i in range(4):
                memory_mind.add_reflection(_db, "explore", f"What I learned: fact {i}", mood="curious", takeaway=f"Learned: topic {i}")
            ctx = memory_mind.build_mind_context(_db, "what did you check out")
            self.assertIn("Learned: topic 0", ctx)
            self.assertIn("Learned: topic 3", ctx)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "static", "app.js")) as f:
            js = f.read()
            self.assertIn("Online · Gemini awake", js)
            self.assertEqual(js.count("setInterval(loadHealth, 30000)"), 0)
            self.assertEqual(js.count("setInterval(function () { if (!document.hidden) loadHealth(); }, 30000)"), 1)


    def test_v500_live_2d_sim_world(self):
        import tempfile, sqlite3, world_sim, memory_mind
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "w.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            world_sim.init_world_db(_db)
            snap = world_sim.get_world_snapshot(_db)
            self.assertTrue(snap["ok"])
            self.assertGreaterEqual(len(snap["items"]), 5)
            # Strict 400 validation on bad action and missing gift name
            bad, code = world_sim.interact(_db, "invalid_action", {})
            self.assertEqual(code, 400)
            bad2, code2 = world_sim.interact(_db, "drop_gift", {"name": ""})
            self.assertEqual(code2, 400)
            # Real interactions
            res, c1 = world_sim.interact(_db, "brew_cafecito", {}, actor="isaac")
            self.assertEqual(c1, 200)
            # Isaac's action never moves or rewrites Gracie; the coffee still brews.
            self.assertEqual((res["state"]["room"], res["state"]["activity"], res["state"]["gracie_item_id"]),
                             (snap["state"]["room"], snap["state"]["activity"], snap["state"]["gracie_item_id"]))
            self.assertEqual([it["state"] for it in res["items"] if it["sprite_key"] == "espresso_machine"][0], "brewing")
            res2, c2 = world_sim.interact(_db, "drop_gift", {"name": "Neon Bonsai", "icon": "🪴", "note": "For your desk"}, actor="isaac")
            self.assertEqual(c2, 200)
            self.assertTrue(any(it["name"] == "Neon Bonsai" for it in res2["items"]))
            ctx = world_sim.build_world_context(_db)
            self.assertIn("Neon Bonsai", ctx)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "static", "index.html")) as f:
            self.assertIn('id="worldCanvas"', f.read())
        with open(os.path.join(root, "static", "app.js")) as f:
            ajs = f.read()
            for tok in ("function startWorldSim()", "worldCanvas", "wBtnCafecito", "/api/world/interact"):
                self.assertIn(tok, ajs)
            self.assertNotIn("body: JSON.stringify(payload)", ajs)


    def test_v530_sparks_catalog_crafting_and_full_inventory(self):
        import tempfile, sqlite3, world_sim
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "w53.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(_db)
            # Buy from Loft Catalog
            r1, c1 = world_sim.interact(_db, "buy_item", {"item_key": "arcade_cab"}, actor="gracie")
            self.assertEqual(c1, 200)
            self.assertEqual(r1["state"]["sparks"], 60)
            self.assertTrue(any(it["sprite_key"] == "arcade_cab" for it in r1["items"]))
            # Insufficient Sparks -> 400
            r2, c2 = world_sim.interact(_db, "buy_item", {"item_key": "synth_rack"}, actor="gracie")
            self.assertEqual(c2, 400)
            # Workbench Crafting earns +15 Sparks
            r3, c3 = world_sim.interact(_db, "craft_item", {"recipe_key": "dembow_box"}, actor="gracie")
            self.assertEqual(c3, 200)
            self.assertEqual(r3["state"]["sparks"], 75)
            # Move item & full inventory in build_world_context
            iid = r3["items"][0]["id"]
            r4, c4 = world_sim.interact(_db, "move_item", {"id": iid, "room": "couch"}, actor="gracie")
            self.assertEqual(c4, 200)
            ctx = world_sim.build_world_context(_db)
            self.assertIn("Neon Arcade Cabinet", ctx)
            self.assertIn("Circuit-Bent Dembow Box", ctx)
            self.assertIn("Sparks=75", ctx)


    def test_v540_led_marquee_sprites_routing_and_catalog_context(self):
        import tempfile, sqlite3, world_sim
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "w54.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(_db)
            ctx = world_sim.build_world_context(_db)
            self.assertIn("Affordable catalog picks", ctx)
            self.assertIn("dembow_box", ctx)
            self.assertTrue(ctx.startswith("LED Update Board: " + server.LATEST_UPDATE + "."), ctx[:120])
            self.assertNotIn("v6.2.0", ctx)
            snap_default = world_sim.get_world_snapshot(_db)
            self.assertEqual(snap_default["latest_update"], server.LATEST_UPDATE)
            res_default, code_default = world_sim.interact(_db, "drop_gift", {"name": "Default Marquee", "icon": "🧪"}, actor="isaac")
            self.assertEqual(code_default, 200)
            self.assertEqual(res_default["latest_update"], server.LATEST_UPDATE)
            ctx_live = world_sim.build_world_context(_db, latest_update="v6.0.0 — Test Marquee")
            self.assertIn("LED Update Board: v6.0.0 — Test Marquee.", ctx_live)
            self.assertNotIn("v6.2.0", ctx_live)
            snap = world_sim.get_world_snapshot(_db, latest_update="v6.0.0 — Test Marquee")
            self.assertEqual(snap["latest_update"], "v6.0.0 — Test Marquee")
            res_live, code_live = world_sim.interact(_db, "drop_gift", {"name": "Marquee Test", "icon": "🧪"}, actor="isaac", latest_update="v6.0.0 — Test Marquee")
            self.assertEqual(code_live, 200)
            self.assertEqual(res_live["latest_update"], "v6.0.0 — Test Marquee")
            import memory_mind
            with _db() as _c:
                _c.execute("CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            memory_mind.init_mind_db(_db)
            mctx = memory_mind.build_mind_context(_db, "what version am I on", compact=True, latest_update=server.LATEST_UPDATE)
            self.assertIn("Your running app version right now: " + server.LATEST_UPDATE, mctx)
            self.assertIn("Loft LED update board", mctx)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "server.py")) as f:
            self.assertIn('path.startswith("/sprites/")', f.read())
        with open(os.path.join(root, "static", "app.js")) as f:
            ajs = f.read()
            self.assertIn('getWorldSprite("gracie_idle")', ajs)
            self.assertIn("latest_update", ajs)


    def test_art_overhaul_v1_sprites_exist_and_use_locked_palette(self):
        import struct, zlib
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sdir = os.path.join(root, "static", "sprites")
        with open(os.path.join(root, "docs", "art", "loft-palette.json"), encoding="utf-8") as f:
            pal = {c["hex"].lower() for c in json.load(f)["colors"]}
        import world_sim
        keys = {it[9] for it in world_sim.STARTER_ITEMS}
        keys |= {v.get("sprite_key") for v in world_sim.LOFT_CATALOG.values()}
        keys |= {v.get("sprite_key") for v in world_sim.CRAFT_RECIPES.values()}
        keys.discard(None)
        self.assertEqual(len(keys), 81)
        expected = {
            "gracie_idle.png": (48, 48), "gracie_sheet.png": (192, 192),
            "isaac_idle.png": (48, 48), "isaac_sheet.png": (192, 192),
            "room_desk.png": (352, 224), "room_cafecito.png": (352, 224), "room_synth.png": (352, 224),
            "room_couch.png": (640, 224), "room_balcony.png": (256, 160),
        }
        for k in sorted(keys):
            fw, fh = world_sim.ITEM_FOOTPRINTS.get(k, (1, 1))
            expected[k + ".png"] = (fw * 32, fh * 32)
        for name, (w, h) in expected.items():
            p = os.path.join(sdir, name)
            self.assertTrue(os.path.isfile(p), name)
            with open(p, "rb") as f:
                raw = f.read()
            self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n", name)
            pos, idat, header = 8, b"", None
            while pos < len(raw):
                ln = struct.unpack(">I", raw[pos:pos + 4])[0]
                tag = raw[pos + 4:pos + 8]
                data = raw[pos + 8:pos + 8 + ln]
                if tag == b"IHDR":
                    header = struct.unpack(">IIBB", data[:10])
                elif tag == b"IDAT":
                    idat += data
                pos += 12 + ln
            self.assertEqual(header, (w, h, 8, 6), name)
            pix = zlib.decompress(idat)
            row_len = 1 + w * 4
            self.assertEqual(len(pix), row_len * h, name)
            for y in range(h):
                self.assertEqual(pix[y * row_len], 0, name)
                for x in range(w):
                    off = y * row_len + 1 + x * 4
                    r, g, b, a = pix[off:off + 4]
                    if a:
                        self.assertIn("#%02x%02x%02x" % (r, g, b), pal, "%s pixel %d,%d" % (name, x, y))
        ajs = _src(root, "static", "app.js")
        for tok in ('getWorldSprite("gracie_sheet")', 'getWorldSprite("room_desk")',
                    "gCol * 48, gRow * 48", "gDirs = { down: 0, left: 1, right: 2, up: 3 }",
                    'getWorldSprite("isaac_sheet")', 'getWorldSprite("isaac_idle")',
                    "iCol * 48, iRow * 48"):
            self.assertIn(tok, ajs)


    def test_loft_world_v2_grid_zoom_and_theme_tokens(self):
        import tempfile, sqlite3, world_sim
        from contextlib import contextmanager
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "grid.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(_db)
            snap = world_sim.get_world_snapshot(_db)
            grid = snap["grid"]
            self.assertEqual((grid["tile"], grid["tw"], grid["th"], grid["w"], grid["h"]), (32, 36, 19, 1152, 608))
            self.assertEqual(tuple(grid["order"]), world_sim.ROOM_ORDER)
            rooms = snap["rooms"]
            self.assertEqual((rooms["desk"]["tx"], rooms["desk"]["ty"], rooms["desk"]["tw"], rooms["desk"]["th"]), (1, 2, 11, 7))
            self.assertEqual((rooms["couch"]["tw"], rooms["couch"]["th"]), (20, 7))
            by_key = {it["sprite_key"]: it for it in snap["items"]}
            for k, (gx, gy) in world_sim.STARTER_GRID_PREF.items():
                self.assertEqual((by_key[k]["gx"], by_key[k]["gy"]), (gx, gy), k)
            self.assertEqual((by_key["loft_bed"]["fw"], by_key["loft_bed"]["fh"]), (2, 2))
            self.assertTrue(all(it["movable"] for it in snap["items"]))
            # Grid moves: valid floor move, occupied cell, floor item on a wall row, cell outside every room.
            bed = by_key["loft_bed"]
            res, code = world_sim.interact(_db, "move_item", {"id": bed["id"], "gx": 28, "gy": 15}, actor="isaac")
            self.assertEqual(code, 200)
            moved = {it["id"]: it for it in res["items"]}[bed["id"]]
            self.assertEqual((moved["gx"], moved["gy"], moved["room"]), (28, 15, "couch"))
            res2, code2 = world_sim.interact(_db, "move_item", {"id": bed["id"], "gx": 2, "gy": 5}, actor="isaac")
            self.assertEqual(code2, 400)  # taken by desk_terminal
            self.assertIn("taken", res2["error"])
            res3, code3 = world_sim.interact(_db, "move_item", {"id": bed["id"], "gx": 17, "gy": 11}, actor="isaac")
            self.assertEqual(code3, 400)
            self.assertIn("floor", res3["error"])
            res4, code4 = world_sim.interact(_db, "move_item", {"id": bed["id"], "gx": 40, "gy": 3}, actor="isaac")
            self.assertEqual(code4, 400)
            # Wall-mounted pieces must stay on wall rows.
            clk, ccode = world_sim.interact(_db, "craft_item", {"recipe_key": "nixie_clock"}, actor="gracie")
            self.assertEqual(ccode, 200)
            clk_item = [it for it in clk["items"] if it["sprite_key"] == "nixie_clock"][0]
            self.assertEqual(clk_item["mount"], "wall")
            self.assertLess(clk_item["gy"] - rooms[clk_item["room"]]["ty"], rooms[clk_item["room"]]["wall_rows"])
            r_wall_bad, c_wall_bad = world_sim.interact(_db, "move_item", {"id": clk_item["id"], "gx": clk_item["gx"], "gy": rooms[clk_item["room"]]["ty"] + rooms[clk_item["room"]]["wall_rows"] + 1}, actor="isaac")
            self.assertEqual(c_wall_bad, 400)
            self.assertIn("wall", r_wall_bad["error"])
            r_wall_ok, c_wall_ok = world_sim.interact(_db, "move_item", {"id": clk_item["id"], "gx": 5, "gy": 3}, actor="isaac")
            self.assertEqual(c_wall_ok, 200)
            self.assertEqual(r_wall_ok["state"]["isaac_room"], r_wall_ok["state"]["isaac_room"])
        html = _src(root, "static", "index.html")
        css = _src(root, "static", "app.css")
        ajs = _src(root, "static", "app.js")
        for tok in ('id="wZoomIn"', 'id="wZoomOut"', 'id="wZoomFit"', 'id="wArrangeBtn"', 'id="worldRoomChips"', 'id="worldCanvas" width="960" height="640"',
                    'id="worldSheet"', 'id="worldItemPop"', 'id="wBtnMenu"', 'id="worldSheetClose"', 'data-wpane="loft"', 'data-wpane="items"',
                    'data-wpane="shop"', 'data-wpane="log"', 'class="world-game"', 'id="worldShopCard"'):
            self.assertIn(tok, html)
        # World tab v3: full-bleed stage with an overlay HUD, item popup and slide-up menu (old card page is gone).
        self.assertNotIn('class="card loft-hero"', html)
        self.assertNotIn('class="pad" id="worldWrap"', html)
        for tok in ("wCellCheck", "wTapArrange", "wCamFocusRoom", "move_item", "wRooms()",
                    "wRenderItemPop", "worldItemPop", "wSheetSet", "wCanvasSize", "world-pop-btn"):
            self.assertIn(tok, ajs)
        for tok in ("touch-action:none", ".loft-room-chip", ".loft-zoom-btn", ".loft-item-move",
                    ".world-game", ".world-top", ".world-bottom", ".world-item-pop", ".world-sheet", ".world-fab"):
            self.assertIn(tok, css)


    def test_v560_diagnostic_pdt_self_diagnose(self):
        import tempfile, sqlite3, world_sim, abilities, autonomy
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "pdt.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            abilities.init_abilities_db(_db)
            world_sim.init_world_db(_db)
            # Before owning PDT -> asks her to buy or craft diagnostic_pdt
            r0 = abilities.dispatch_ability("self_diagnose", {}, {}, _db)
            self.assertFalse(r0["ok"])
            self.assertTrue(r0.get("needs_pdt"))
            # Craft diagnostic_pdt at Workbench
            res_c, code_c = world_sim.interact(_db, "craft_item", {"recipe_key": "diagnostic_pdt"}, actor="gracie")
            self.assertEqual(code_c, 200)
            # Now self_diagnose works read-only!
            r1 = abilities.dispatch_ability("self_diagnose", {"auto_queue": False}, {}, _db)
            self.assertTrue(r1["ok"])
            self.assertTrue(r1["read_only"])

    def test_v612_pdt_whole_pi_scan_logs_and_tickets(self):
        import tempfile, sqlite3, json, world_sim, abilities, autonomy, memory_mind, pdt, error_log
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "pdt.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            abilities.init_abilities_db(_db)
            world_sim.init_world_db(_db)
            memory_mind.init_mind_db(_db)
            res_c, code_c = world_sim.interact(_db, "craft_item", {"recipe_key": "diagnostic_pdt"}, actor="gracie")
            self.assertEqual(code_c, 200)
            # Her own error_log, failed tools, autonomy errors, and wake error events are all PDT sources now.
            error_log.log_error(_db, "http", KeyError("room"), context="GET /api/world")
            with _db() as c:
                c.execute("INSERT INTO tool_audit_log(tool_name, tier, ok, summary) VALUES(?,?,0,?)", ("net_diag", "read", "KeyError: host target"))
                c.execute("INSERT INTO autonomy_log(kind, decision, detail) VALUES(?,?,?)", ("wake", "ERROR", "model returned bad JSON"))
                c.execute("INSERT INTO world_events(kind, detail, important) VALUES(?,?,1)", ("error", "Wake error (wake): upstream failed"))
            proc_root = os.path.join(td, "proc"); sys_root = os.path.join(td, "sys")
            os.makedirs(os.path.join(sys_root, "class", "thermal", "thermal_zone0"))
            with open(os.path.join(sys_root, "class", "thermal", "thermal_zone0", "temp"), "w") as f:
                f.write("84000\n")
            os.makedirs(proc_root)
            with open(os.path.join(proc_root, "meminfo"), "w") as f:
                f.write("MemTotal: 8000000 kB\nMemFree: 300000 kB\nMemAvailable: 500000 kB\nSwapTotal: 1000000 kB\nSwapFree: 900000 kB\n")
            with open(os.path.join(proc_root, "loadavg"), "w") as f:
                f.write("1.20 0.90 0.70 1/200 1234\n")
            secret = "ghp_abcdef1234567890"
            def fake_run(cmd, timeout=6):
                c0 = cmd[0]
                if c0 == "journalctl":
                    if "-u" in cmd:
                        unit = cmd[cmd.index("-u") + 1]
                        if unit == "gracie":
                            return 0, ("2026-12-29T19:00:01-0500 pi gracie[100]: Traceback (most recent call last):\n"
                                       "2026-12-29T19:00:01-0500 pi gracie[100]: RuntimeError: boom token=" + secret + "\n"), ""
                        if unit == "gracie-mind":
                            return 0, "2026-12-29T19:00:01-0500 pi gracie-mind[101]: heartbeat ok\n", ""
                        return 0, "-- No entries --\n", ""
                    if "-k" in cmd:
                        return 0, ("2026-12-29T19:05:00-0500 pi kernel: mmc0: Timeout waiting for hardware interrupt.\n"
                                   "2026-12-29T19:06:00-0500 pi kernel: hwmon hwmon1: normal note\n"), ""
                    return 0, ("2026-12-29T19:07:00-0500 pi smartd[431]: Device: /dev/sda, FAILED SMART self-check.\n"
                               "2026-12-29T19:08:00-0500 pi kernel: Under-voltage detected! (0x00050005)\n"), ""
                if c0 == "systemctl":
                    return 0, "maid-bot.service loaded failed failed Maid Bot sorting service\n", ""
                if c0 == "docker":
                    if "ps" in cmd:
                        return 0, ("jellyfin\tUp 2 hours (healthy)\tjellyfin/jellyfin\n"
                                   "maid-bot\tRestarting (1) 5 seconds ago\tmaid-bot:latest\n"
                                   "oldpix\tExited (137) 2 hours ago\toldpix:latest\n"), ""
                    return 0, "ERROR failed to read frame buffer\n", ""
                if c0 == "df":
                    if "-i" in cmd:
                        return 0, "Filesystem Inodes IUsed IFree IUse% Mounted on\n/dev/root 1000000 500000 500000 50% /\n", ""
                    return 0, "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/root 30000000 28000000 2000000 94% /\ntmpfs 1000 10 990 1% /run\n", ""
                if c0 == "vcgencmd":
                    return 0, ("throttled=0x50005\n" if cmd[1] == "get_throttled" else "temp=84.0'C\n"), ""
                return 127, "", "not installed"
            units = ["gracie", "gracie-mind", "gracie-update", "maid-bot"]
            r = pdt.scan(_db, auto_queue=True, run=fake_run, units=units, log_dir=td,
                         proc_root=proc_root, sys_root=sys_root, now="2026-12-29 19:10:00")
            self.assertTrue(r["ok"]); self.assertTrue(r["read_only"])
            self.assertFalse(r["healthy"])
            self.assertGreaterEqual(r["counts"]["critical"], 1)
            blob = json.dumps(r)
            self.assertNotIn(secret, blob)
            self.assertIn("[REDACTED]", blob)
            sums = " || ".join(f["summary"] for f in r["findings"])
            for needle in ("mmc0: Timeout waiting for hardware interrupt", "FAILED SMART self-check", "Failed unit: maid-bot.service",
                           "Container maid-bot keeps restarting", "Container oldpix exited with code 137", "Container jellyfin: 1 error line",
                           "Disk / is 94% full", "Low memory", "Pi CPU temperature is 84.0", "Pi power problem NOW",
                           "Tool net_diag failed", "Autonomy error", "Wake error event", "RuntimeError: boom token=[REDACTED]"):
                self.assertIn(needle, sums)
            self.assertIn("error_log:http", " ".join(f["source"] for f in r["findings"]))
            self.assertNotIn("PDT blind spot", sums)
            self.assertTrue(all(cv["ok"] for cv in r["coverage"] if cv["source"] in pdt.REQUIRED_SOURCES))
            # One ticket per problem area in Grok Bot's builder queue.
            reqs = memory_mind.list_builder_requests(_db, status="pending", limit=20)
            titles = {x["title"] for x in reqs}
            for area in ("App & Service Logs", "System Logs", "Kernel & Hardware Logs", "Systemd Units", "Docker Containers",
                         "Disk & Memory", "Pi Heat & Power", "Failed Tool Calls", "Autonomy & Wake"):
                self.assertIn("PDT Bug Report: " + area, titles)
            self.assertTrue(any("PDT scan #1 on Gracie v" in x["spec"] for x in reqs))
            docker_t = [x for x in reqs if x["title"] == "PDT Bug Report: Docker Containers"][0]
            self.assertEqual(docker_t["category"], "bug")
            self.assertEqual(docker_t["priority"], 4)
            self.assertIn("maid-bot", docker_t["spec"])
            heat_t = [x for x in reqs if x["title"] == "PDT Bug Report: Pi Heat & Power"][0]
            self.assertEqual(heat_t["priority"], 5)
            self.assertEqual(len(r["tickets"]), len(reqs))
            # Scan and issues are saved in the PDT log.
            h = pdt.history(_db)
            self.assertEqual(len(h["scans"]), 1)
            self.assertEqual(h["scans"][0]["id"], r["scan_id"])
            self.assertGreaterEqual(len(h["open_issues"]), 12)
            r_hist = abilities.dispatch_ability("self_diagnose", {"action": "history"}, {}, _db)
            self.assertTrue(r_hist["ok"]); self.assertEqual(len(r_hist["scans"]), 1)
            # Clean run: issues resolve, no new tickets, log keeps both scans.
            with _db() as c:
                for tb in ("error_log", "tool_audit_log", "autonomy_log"):
                    c.execute("DELETE FROM " + tb)
                c.execute("DELETE FROM world_events WHERE kind IN ('error','tool_error','wake_error')")
            proc2 = os.path.join(td, "proc2"); sys2 = os.path.join(td, "sys2")
            os.makedirs(os.path.join(sys2, "class", "thermal", "thermal_zone0"))
            with open(os.path.join(sys2, "class", "thermal", "thermal_zone0", "temp"), "w") as f:
                f.write("52000\n")
            os.makedirs(proc2)
            with open(os.path.join(proc2, "meminfo"), "w") as f:
                f.write("MemTotal: 8000000 kB\nMemAvailable: 6000000 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n")
            with open(os.path.join(proc2, "loadavg"), "w") as f:
                f.write("0.30 0.40 0.50 1/200 1234\n")
            def clean_run(cmd, timeout=6):
                c0 = cmd[0]
                if c0 == "journalctl":
                    if "-u" in cmd:
                        return 0, "2026-12-29T20:00:00-0500 pi gracie[100]: all good\n", ""
                    return 0, "-- No entries --\n", ""
                if c0 == "systemctl":
                    return 0, "0 loaded units listed.\n", ""
                if c0 == "docker":
                    return 0, ("jellyfin\tUp 3 hours (healthy)\tjellyfin/jellyfin\n" if "ps" in cmd else ""), ""
                if c0 == "df":
                    if "-i" in cmd:
                        return 0, "Filesystem Inodes IUsed IFree IUse% Mounted on\n/dev/root 1000000 10 999990 1% /\n", ""
                    return 0, "Filesystem 1024-blocks Used Available Capacity Mounted on\n/dev/root 30000000 10000000 20000000 33% /\n", ""
                if c0 == "vcgencmd":
                    return 0, ("throttled=0x0\n" if cmd[1] == "get_throttled" else "temp=52.0'C\n"), ""
                return 127, "", "not installed"
            r2 = pdt.scan(_db, auto_queue=True, run=clean_run, units=units, log_dir=td,
                          proc_root=proc2, sys_root=sys2, now="2026-12-29 20:00:00")
            self.assertTrue(r2["healthy"])
            self.assertEqual(r2["counts"]["total"], 0, r2["findings"])
            self.assertEqual(r2["tickets"], [])
            self.assertGreaterEqual(r2["resolved_issues"], 12)
            self.assertEqual(len(memory_mind.list_builder_requests(_db, status="pending", limit=20)), len(reqs))
            h2 = pdt.history(_db)
            self.assertEqual(len(h2["scans"]), 2)
            self.assertEqual(h2["open_issues"], [])
            self.assertGreaterEqual(len(h2["resolved_recent"]), 10)
            # Focus restricts the scan to one area.
            r3 = pdt.scan(_db, focus="docker", auto_queue=False, run=fake_run, units=units, log_dir=td,
                          proc_root=proc_root, sys_root=sys_root, now="2026-12-29 20:05:00")
            self.assertTrue(r3["findings"])
            self.assertTrue(all(f["area"] == "docker" for f in r3["findings"]))
            # Without journald, the PDT falls back to /var/log files and records visible blind spots for what it could not read.
            def no_journal(cmd, timeout=6):
                return (127, "", "not installed") if cmd[0] == "journalctl" else clean_run(cmd, timeout)
            logdir = os.path.join(td, "logs"); os.makedirs(logdir, exist_ok=True)
            with open(os.path.join(logdir, "syslog"), "w") as f:
                f.write("Dec 29 20:10:00 pi python3[1]: ERROR something exploded\n")
            r4 = pdt.scan(_db, focus="logs", auto_queue=False, run=no_journal, units=["gracie"], log_dir=logdir,
                          proc_root=proc2, sys_root=sys2, now="2026-12-29 20:12:00")
            self.assertTrue(any("something exploded" in f["summary"] for f in r4["findings"]))
            blind = [f["summary"] for f in r4["findings"] if "blind spot" in f["summary"]]
            self.assertTrue(any("kernel log" in s for s in blind), blind)
            self.assertTrue(any("system-wide journal" in s for s in blind), blind)
            # The tool schema tells Gracie about the whole-Pi scan, history, and per-area tickets.
            schema = [x["function"] for x in abilities.ABILITY_SCHEMAS if x["function"]["name"] == "self_diagnose"][0]
            self.assertIn("system-wide journal", schema["description"])
            self.assertIn("per problem area", schema["description"])
            self.assertIn("history", schema["parameters"]["properties"]["action"]["enum"])


    def test_v570_spark_hustle_and_dream_goal_awards(self):
        import tempfile, sqlite3, world_sim, abilities, autonomy
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "sp.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with _db() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(_db)
            abilities.init_abilities_db(_db)
            world_sim.init_world_db(_db)
            ctx = world_sim.build_world_context(_db)
            self.assertIn("Sparks=", ctx)
            self.assertNotIn("HOW TO EARN SPARKS", ctx)
            self.assertNotIn("Dream Goal:", ctx)
            self.assertIn("standing projects", ctx.lower())
            r = abilities.dispatch_ability("write_journal_entry", {"title": "Hustle", "entry": "Earning Sparks for my cyber-cat!", "about": "self"}, {}, _db)
            self.assertTrue(r["ok"])
            self.assertEqual(r["sparks_earned"], 12)
            self.assertEqual(r["sparks_total"], 132)


    def test_v580_browse_catalog_workshop_and_roleplay_guard(self):
        import tempfile, sqlite3, world_sim, local_guard
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "b.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(_db)
            r1, c1 = world_sim.interact(_db, "browse_workshop", {"query": "clock"}, actor="gracie")
            self.assertEqual(c1, 200)
            self.assertTrue(any(m["recipe_key"] == "nixie_clock" for m in r1["workshop_matches"]))
            r2, c2 = world_sim.interact(_db, "browse_catalog", {"query": "cat"}, actor="gracie")
            self.assertEqual(c2, 200)
            self.assertTrue(any(m["item_key"] == "cyber_cat" for m in r2["catalog_matches"]))
            self.assertTrue(local_guard.detect_loft_roleplay("Done. Fired up the soldering rig and mounted it on the wall!", []))
            self.assertFalse(local_guard.detect_loft_roleplay("Done. Fired up the soldering rig!", ["world_interact"]))


    def test_v590_forced_loft_tool_and_live_nixie_clock(self):
        import tempfile, sqlite3, world_sim, local_guard
        from contextlib import contextmanager
        self.assertTrue(local_guard.wants_forced_loft_tool("Build the clock so you can keep track of time"))
        self.assertFalse(local_guard.wants_forced_loft_tool("How is your day going?"))
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "clk.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(_db)
            world_sim.interact(_db, "craft_item", {"recipe_key": "nixie_clock"}, actor="gracie")
            ctx = world_sim.build_world_context(_db)
            self.assertIn("Live Nixie Wall Clock:", ctx)
            self.assertIn("ET", ctx)


    def test_v600_living_world_os_working_devices(self):
        import tempfile, sqlite3, world_sim
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "v6.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(_db)
            r1, c1 = world_sim.interact(_db, "use_device", {"device": "tv"}, actor="gracie")
            self.assertEqual(c1, 200)
            self.assertEqual(r1["state"]["tv_on"], 1)
            r2, c2 = world_sim.interact(_db, "use_device", {"device": "music"}, actor="gracie")
            self.assertEqual(c2, 200)
            r3, c3 = world_sim.interact(_db, "use_device", {"device": "book"}, actor="gracie")
            self.assertEqual(c3, 200)
            self.assertGreater(r3["state"]["book_page"], 12)
            r4, c4 = world_sim.interact(_db, "use_device", {"device": "computer", "value": "Synth Patch IDE"}, actor="gracie")
            self.assertEqual(c4, 200)
            self.assertEqual(r4["state"]["computer_app"], "Synth Patch IDE")
            # Freeform custom item not in catalog or workshop!
            r5, c5 = world_sim.interact(_db, "craft_item", {"name": "Holo Rain Window", "icon": "🌧️", "room": "balcony"}, actor="gracie")
            self.assertEqual(c5, 200)
            ctx = world_sim.build_world_context(_db)
            self.assertIn("Synth Patch IDE", ctx)
            self.assertIn("Holo Rain Window", ctx)

    def test_v610_coop_hangout_mode(self):
        import tempfile, sqlite3, world_sim
        with tempfile.TemporaryDirectory() as td:
            dbp = os.path.join(td, "hang.db")
            import contextlib
            @contextlib.contextmanager
            def dbf():
                c = sqlite3.connect(dbp)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(dbf)
            r1, c1 = world_sim.interact(dbf, "visit_toggle", {}, actor="isaac")
            self.assertEqual(c1, 200)
            self.assertEqual(r1["state"]["isaac_present"], 1)
            r2, c2 = world_sim.interact(dbf, "hangout", {"activity": "tv"}, actor="isaac")
            self.assertEqual(c2, 200)
            self.assertEqual(r2["state"]["tv_on"], 1)
            ctx = world_sim.build_world_context(dbf)
            self.assertIn("HANGOUT ACTIVE", ctx)
            _, c_bad = world_sim.interact(dbf, "hangout", {"activity": "mars"}, actor="isaac")
            self.assertEqual(c_bad, 400)
            r3, c3 = world_sim.interact(dbf, "visit_toggle", {}, actor="isaac")
            self.assertEqual(c3, 200)
            self.assertEqual(r3["state"]["isaac_present"], 0)

    def test_v620_true_agent_turn_and_hangout_proactive(self):
        import tempfile, sqlite3, contextlib, unittest.mock as mock, autonomy, world_sim, memory_mind
        with tempfile.TemporaryDirectory() as td:
            dbp = os.path.join(td, "agent.db")
            @contextlib.contextmanager
            def dbf():
                c = sqlite3.connect(dbp)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            with dbf() as _c:
                _c.execute("CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, content TEXT)")
            autonomy.init_autonomy_db(dbf)
            world_sim.init_world_db(dbf)
            memory_mind.init_mind_db(dbf)
            with mock.patch.object(autonomy, "call_autonomy_llm", return_value=('{"kind":"loft_device","device":"tv"}', "mock")):
                out = autonomy.run_agent_turn(dbf, {}, trigger="test")
            self.assertTrue(out["ok"])
            self.assertEqual(out["kind"], "loft_device")
            self.assertTrue(autonomy.get_state_all(dbf).get("last_agent_turn_at"))


class TestGracieBugfixes(unittest.TestCase):
    """Regression checks for confirmed v6.2.x defects (no network, no Ollama, clean under -W error::ResourceWarning)."""

    @staticmethod
    def _mkdb(td, name):
        import sqlite3, contextlib
        dbp = os.path.join(td, name)

        @contextlib.contextmanager
        def dbf():
            c = sqlite3.connect(dbp)
            c.row_factory = sqlite3.Row
            try:
                yield c
                c.commit()
            finally:
                c.close()
        return dbf

    def test_rank_candidates_likely_official_badge(self):
        import media_dl, unittest.mock as mock
        cands = [{"id": "abc123", "title": "Aurora Borealis", "channel": "Nebula Sounds", "channel_is_verified": True,
                  "duration": 210, "view_count": 12345, "url": "https://www.youtube.com/watch?v=abc123"}]
        with mock.patch.object(media_dl, "_candidates", return_value=cands):
            res = media_dl.rank_candidates("Aurora Borealis", "audio", artist_hint="Aurora", n=5)
        self.assertEqual(res["candidates"][0]["badge"], "Likely official")
        self.assertEqual(res["candidates"][0]["rank"], 1)

    def test_summarize_maid_bot_status_formats_all_fields(self):
        r = {"name": "get_maid_bot_status", "ok": True, "data": {
            "active": "active", "sub": "running", "since": "Mon 2026-12-28 08:00:00 EST",
            "live_status": {"state": "idle"}, "downloads_count": 2, "inbox_count": 1, "taildrop_count": 0,
            "recent": [{"time": "2026-12-28 08:10:00", "file": "a.pdf", "dest": "/mnt/usbdata/Docs/a.pdf"}]}}
        txt = server.summarize(r)
        self.assertIn("**Maid Bot:** active (running)", txt)
        self.assertIn("a.pdf -> Docs/a.pdf", txt)
        self.assertIn("Downloads hopper: 2", txt)

    def test_free_time_evolve_soul_and_explore_followup(self):
        import tempfile, unittest.mock as mock, autonomy, world_sim, memory_mind
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "free.db")
            with dbf() as _c:
                _c.execute("CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, content TEXT)")
            autonomy.init_autonomy_db(dbf)
            world_sim.init_world_db(dbf)
            memory_mind.init_mind_db(dbf)
            payload = json.dumps({"activity": "evolve_soul", "trait_category": "quirks", "trait": "Hums synth melodies while thinking",
                                  "builder_wish_title": "Loft synth tuner", "builder_wish_detail": "Add a tuner panel"})
            with mock.patch.object(autonomy, "call_autonomy_llm", return_value=(payload, "mock")):
                out = autonomy.run_free_time_session(dbf, {})
            self.assertTrue(out["ok"], out)
            self.assertEqual(out["activity"], "evolve_soul")
            reqs = memory_mind.list_builder_requests(dbf, status="pending", limit=10)
            self.assertTrue(any(r["title"] == "Loft synth tuner" for r in reqs))
            seen = []

            def fake_llm(prompt, *a, **k):
                seen.append(prompt)
                if "follow a deeper rabbit hole" in prompt:
                    return ('{"keep_going": false}', "mock")
                return ('{"activity": "explore", "topic": "aurora"}', "mock")

            explore_res = {"ok": True, "engine": "mock", "query": "aurora borealis", "trait": None, "reflection": "Auroras are charged particles."}
            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm), \
                 mock.patch.object(autonomy, "run_curiosity_explore", return_value=explore_res):
                out2 = autonomy.run_free_time_session(dbf, {})
            self.assertTrue(out2["ok"], out2)
            self.assertEqual(out2["activity"], "explore")
            self.assertTrue(any("Auroras are charged particles." in p for p in seen))

    def test_hangout_persists_sparks_bonus(self):
        import tempfile, world_sim
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "sparks.db")
            world_sim.init_world_db(dbf)
            before = world_sim.get_world_snapshot(dbf)["state"]["sparks"]
            r1, c1 = world_sim.interact(dbf, "hangout", {"activity": "tv"}, actor="isaac")
            r2, c2 = world_sim.interact(dbf, "hangout", {"activity": "music"}, actor="isaac")
            self.assertEqual((c1, c2), (200, 200))
            self.assertEqual(r2["state"]["sparks"], before + 16)

    def test_cli_browse_blocks_private_and_tailnet_targets(self):
        import abilities
        for bad in ("http://172.16.0.1/", "http://100.64.0.1/", "http://[::1]/", "http://localhost/",
                    "http://blackpi2.local/", "http://169.254.169.254/latest/meta-data/", "file:///etc/passwd"):
            with self.assertRaises(ValueError, msg=bad):
                abilities.cli_browse(bad)

    def test_shift_brief_reads_normalized_schedule(self):
        import unittest.mock as mock
        from datetime import datetime as _dt
        sched = {"shifts": [{"date": "2026-12-28", "status": "scheduled", "start_time": "09:00", "end_time": "17:00",
                             "coworkers": [{"name": "Dana", "start_time": "10:00", "end_time": "16:00", "overlaps": True},
                                           {"name": "Eli", "start_time": "17:00", "end_time": "21:00", "overlaps": False}]}]}
        with mock.patch.object(server, "list_work_schedules", return_value=[sched]), \
             mock.patch.object(server, "now_local", return_value=_dt(2026, 12, 28, 7, 0)):
            st, txt = server.routine_shift_brief({})
        self.assertEqual(st, "ok")
        self.assertIn("9:00 AM", txt)
        self.assertIn("5:00 PM", txt)
        self.assertIn("Dana", txt)
        self.assertNotIn("Eli", txt)
        off = {"shifts": [{"date": "2026-12-28", "status": "off", "start_time": None, "end_time": None, "coworkers": []}]}
        with mock.patch.object(server, "list_work_schedules", return_value=[off]), \
             mock.patch.object(server, "now_local", return_value=_dt(2026, 12, 28, 7, 0)):
            st_off, txt_off = server.routine_shift_brief({})
        self.assertEqual(st_off, "ok")
        self.assertIn("day off", txt_off)
        dow = server.SCHEDULE_DAYS[_dt(2026, 12, 28, 7, 0).weekday()]
        sched_dow = {"shifts": [{"date": None, "day_of_week": dow, "status": "scheduled", "start_time": "09:00",
                                "end_time": "17:00", "coworkers": []}]}
        with mock.patch.object(server, "list_work_schedules", return_value=[sched_dow]), \
             mock.patch.object(server, "now_local", return_value=_dt(2026, 12, 28, 7, 0)):
            st_dow, txt_dow = server.routine_shift_brief({})
        self.assertEqual(st_dow, "ok")
        self.assertIn("9:00 AM", txt_dow)
        unknown = {"shifts": [{"date": "2026-12-28", "status": "unknown", "start_time": None, "end_time": None, "coworkers": []}]}
        with mock.patch.object(server, "list_work_schedules", return_value=[unknown]), \
             mock.patch.object(server, "now_local", return_value=_dt(2026, 12, 28, 7, 0)):
            st_unk, txt_unk = server.routine_shift_brief({})
        self.assertEqual(st_unk, "quiet")
        self.assertNotIn("day off", txt_unk)

    def test_app_watchdog_uses_health_flags(self):
        import tempfile, sqlite3, unittest.mock as mock
        with tempfile.TemporaryDirectory() as td:
            dbp = os.path.join(td, "wd.db")
            with sqlite3.connect(dbp) as c:
                c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
            apps = {"apps": [{"name": "Immich", "healthy": True}, {"name": "Jellyfin", "healthy": False}]}
            with mock.patch.object(server, "DB_PATH", dbp), \
                 mock.patch.object(server, "get_apps", return_value=apps), \
                 mock.patch.object(server, "get_maid_bot_status", return_value={"active": "inactive"}):
                st, msg = server.routine_app_watchdog({})
                self.assertEqual(st, "warn")
                self.assertIn("Jellyfin", msg)
                self.assertIn("Maid Bot", msg)
                self.assertNotIn("Immich", msg)
                st2, _msg2 = server.routine_app_watchdog({})
                self.assertEqual(st2, "quiet")

    def test_agent_turn_failure_resets_state(self):
        import tempfile, unittest.mock as mock, autonomy, world_sim, memory_mind
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "turn.db")
            with dbf() as _c:
                _c.execute("CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, content TEXT)")
            autonomy.init_autonomy_db(dbf)
            world_sim.init_world_db(dbf)
            memory_mind.init_mind_db(dbf)
            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=RuntimeError("Ollama did not respond")):
                out = autonomy.run_agent_turn(dbf, {}, trigger="test")
            self.assertFalse(out["ok"])
            self.assertIn("Ollama", out["error"])
            self.assertEqual(autonomy.get_state_all(dbf).get("mind_state"), "IDLE")
            # A failed wake still records the attempt time, so it waits for the next interval.
            self.assertTrue(autonomy.get_state_all(dbf).get("last_agent_turn_at"))

    def test_proactive_checkin_skips_when_no_conversation(self):
        import tempfile, unittest.mock as mock, autonomy, world_sim
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "pro.db")
            with dbf() as _c:
                _c.execute("CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY, content TEXT)")
                _c.execute("CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, mode TEXT, updated_at TEXT)")
                _c.execute("CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, role TEXT, content TEXT, conversation_id INTEGER)")
            autonomy.init_autonomy_db(dbf)
            world_sim.init_world_db(dbf)
            ntfy = mock.Mock(return_value=True)
            with mock.patch.object(autonomy, "call_autonomy_llm", return_value=("Hey you around?", "mock")):
                out = autonomy.run_proactive_checkin(dbf, {}, ntfy_fn=ntfy, reason="test", force=True)
            self.assertFalse(out["sent"])
            self.assertEqual(out["reason"], "no_conversation")
            self.assertFalse(ntfy.called)
            self.assertEqual(int(autonomy.get_state_all(dbf).get("unanswered_proactives", 0) or 0), 0)
            with dbf() as _c:
                _c.execute("INSERT INTO conversations(mode, updated_at) VALUES('gabriel', datetime('now','localtime'))")
            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=RuntimeError("Ollama did not respond")):
                out2 = autonomy.run_proactive_checkin(dbf, {}, reason="test", force=True, ntfy_fn=ntfy)
            self.assertFalse(out2["sent"])
            self.assertEqual(out2["reason"], "llm_error")

    def test_world_mood_helper_and_ntfy_settings(self):
        import tempfile, sqlite3, unittest.mock as mock, abilities
        with tempfile.TemporaryDirectory() as td:
            dbp = os.path.join(td, "mood.db")
            with sqlite3.connect(dbp) as c:
                c.execute("CREATE TABLE conversations(id INTEGER PRIMARY KEY, mode TEXT, mood TEXT, mood_strength INTEGER, "
                          "mood_reason TEXT, mood_updated_at TEXT, updated_at TEXT)")
                c.execute("INSERT INTO conversations(id, mode, mood, mood_strength, mood_reason, mood_updated_at, updated_at) "
                          "VALUES(1, 'gabriel', 'flirty', 70, 'test', datetime('now','localtime'), datetime('now','localtime'))")
            with mock.patch.object(server, "DB_PATH", dbp):
                self.assertEqual(server.current_world_mood(), "flirty")
        sent = []

        class FakeResp:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=None):
            sent.append(req.full_url)
            return FakeResp()

        with mock.patch.object(abilities.urllib.request, "urlopen", side_effect=fake_urlopen):
            self.assertTrue(abilities.send_ntfy({"ntfy_topic": "gracie", "ntfy_server": "https://ntfy.example.com/", "ntfy_enabled": True}, "T", "M"))
            self.assertFalse(abilities.send_ntfy({"ntfy_topic": "gracie", "ntfy_enabled": False}, "T", "M"))
        self.assertEqual(sent, ["https://ntfy.example.com/gracie"])

    def test_turbo_fallback_only_for_gemini(self):
        import unittest.mock as mock
        calls = []

        def boom(settings, payload, stream):
            calls.append(payload.get("model"))
            raise server.TurboError("429 quota exceeded")

        base = {"turbo_model": "llama-3.3-70b-versatile", "turbo_base_url": "https://api.groq.com/openai/v1", "temperature": 0.6}
        with mock.patch.object(server, "_turbo_request", side_effect=boom):
            with self.assertRaises(server.TurboError):
                list(server.turbo_round([{"role": "user", "content": "hi"}], base, use_tools=False))
        self.assertEqual(calls, ["llama-3.3-70b-versatile"])

    def test_version_strings_in_sync(self):
        import re, subprocess
        v = server.VERSION
        self.assertRegex(v, r"^\d+\.\d+\.\d+$")
        app = _src(ROOT, "static", "app.js")
        sw = _src(ROOT, "static", "sw.js")
        html = _src(ROOT, "static", "index.html")
        self.assertIn('var APP_VERSION = "%s";' % v, app)
        self.assertIn('const CACHE = "gracie-shell-v%s";' % v, sw)
        srv_src = _src(ROOT, "server.py")
        self.assertIn('VERSION = "%s"' % v, srv_src)
        self.assertIn("LATEST_UPDATE = _readme_release(VERSION)", srv_src)
        readme = _src(ROOT, "README.md")
        self.assertIn("> **v%s — " % v, readme)
        self.assertIn("badge/Version-%s-7C3AED" % v, readme)
        m_rel = re.search(r"^>\s*\*\*v%s\s*[—–-]\s*(.+?)\*\*" % re.escape(v), readme, re.M)
        self.assertTrue(m_rel, "README top release line must carry a title")
        self.assertEqual(server.LATEST_UPDATE, "v%s — %s" % (v, m_rel.group(1).strip().rstrip(".")))
        with tempfile.TemporaryDirectory() as td:
            rp = os.path.join(td, "README.md")
            with open(rp, "w", encoding="utf-8") as f:
                f.write("> **v6.2.0 — True Agent OS!** old text\n")
            self.assertEqual(server._readme_release(v, rp), "v" + v)
            with open(rp, "w", encoding="utf-8") as f:
                f.write("> **v%s — A Fresh Start.** new text\n" % v)
            self.assertEqual(server._readme_release(v, rp), "v%s — A Fresh Start" % v)
        queried = re.findall(r"\?v=([0-9]+\.[0-9]+\.[0-9]+)", html)
        self.assertTrue(queried)
        for q in queried:
            self.assertEqual(q, v)
        self.assertIn('ver-pill">v%s<' % v, html)
        self.assertIn("Gracie v%s runs on the Pi" % v, html)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "bump_version.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_deploy_scripts_have_guardrails(self):
        import shutil, subprocess
        upd = _src(ROOT, "scripts", "gracie-update.sh")
        setup = _src(ROOT, "scripts", "setup-gracie-update.sh")
        unit = _src(ROOT, "deploy", "gracie-update.service")
        timer = _src(ROOT, "deploy", "gracie-update.timer")
        # Clean tree only, fast-forward only, tests first, rollback, DB backup, health check.
        for needle in ("git status --porcelain", "merge --ff-only", "test_gracie.py", "git reset --hard",
                       "src.backup(dst)", "api/health"):
            self.assertIn(needle, upd)
        self.assertIn("visudo -cf", setup)
        self.assertIn("gracie-update.timer", setup)
        self.assertIn("ExecStart=/bin/bash", unit)
        self.assertIn("OnUnitInactiveSec", timer)
        if shutil.which("bash"):
            for rel in ("scripts/gracie-update.sh", "scripts/setup-gracie-update.sh"):
                r = subprocess.run(["bash", "-n", os.path.join(ROOT, rel)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, rel + ": " + r.stderr)

    def test_tick_carries_chosen_intention(self):
        import tempfile, world_sim, memory_mind
        from datetime import datetime, timedelta
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "intent.db")
            with dbf() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            memory_mind.init_mind_db(dbf)
            world_sim.init_world_db(dbf)
            t0 = datetime(2026, 6, 1, 12, 0, 0)
            before = world_sim.get_world_snapshot(dbf)["state"]
            it = world_sim.start_intention(dbf, "Brew a fresh cafecito", "I feel low and want a warm cup", "brew", now=t0)
            self.assertEqual(it["duration_min"], 3)
            self.assertEqual(it["room"], "cafecito")
            self.assertEqual(world_sim.get_world_snapshot(dbf)["intention"]["id"], it["id"])
            # 1 minute in: still going, no Sparks paid yet
            world_sim.sim_tick(dbf, now=t0 + timedelta(minutes=1), quiet=False)
            mid = world_sim.get_world_snapshot(dbf)
            self.assertEqual(mid["intention"]["id"], it["id"])
            self.assertEqual(mid["intention"]["progress_min"], 1)
            self.assertEqual(mid["state"]["sparks"], before["sparks"])
            # 4 minutes in: done, cafecito restored, only the chosen action paid Sparks
            world_sim.sim_tick(dbf, now=t0 + timedelta(minutes=4), quiet=False)
            done = world_sim.get_world_snapshot(dbf)
            self.assertIsNone(done["intention"])
            self.assertGreater(done["state"]["cafecito"], before["cafecito"])
            self.assertEqual(done["state"]["sparks"], before["sparks"] + 2)
            with dbf() as c:
                row = c.execute("SELECT status, outcome FROM world_intentions WHERE id=?", (it["id"],)).fetchone()
            self.assertEqual(row["status"], "done")
            self.assertIn("cafecito", row["outcome"].lower())

    def test_craft_intention_creates_item_and_memory(self):
        import tempfile, world_sim, memory_mind
        from datetime import datetime, timedelta
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "craftint.db")
            with dbf() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            memory_mind.init_mind_db(dbf)
            world_sim.init_world_db(dbf)
            t0 = datetime(2026, 6, 1, 14, 0, 0)
            snap0 = world_sim.get_world_snapshot(dbf)
            it = world_sim.start_intention(dbf, "Solder a tiny synth", "The old one crackles", "craft", target="Tiny Synth", now=t0)
            self.assertEqual(it["duration_min"], 15)
            # During quiet hours the intention is not completed
            world_sim.sim_tick(dbf, now=t0 + timedelta(minutes=20), quiet=True)
            self.assertEqual(world_sim.active_intention(dbf)["id"], it["id"])
            world_sim.sim_tick(dbf, now=t0 + timedelta(minutes=16), quiet=False)
            snap1 = world_sim.get_world_snapshot(dbf)
            self.assertIsNone(snap1["intention"])
            self.assertEqual(len(snap1["items"]), len(snap0["items"]) + 1)
            self.assertTrue(any(i["name"] == "Tiny Synth" for i in snap1["items"]))
            self.assertEqual(snap1["state"]["sparks"], snap0["state"]["sparks"] + 15)
            mems = memory_mind.recall_relevant_memories(dbf, "Tiny Synth", limit=5, bump_recall=False)
            self.assertTrue(any("Tiny Synth" in m["content"] and "old one crackles" in m["content"] for m in mems))

    def test_idle_tick_never_buys_crafts_or_drips_sparks(self):
        import tempfile, world_sim
        from datetime import datetime, timedelta
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "idle.db")
            world_sim.init_world_db(dbf)
            with dbf() as c:
                c.execute("UPDATE world_state SET sparks=500, cafecito=90 WHERE id=1")
            snap0 = world_sim.get_world_snapshot(dbf)
            t0 = datetime(2026, 6, 1, 9, 0, 0)
            for i in range(120):
                world_sim.sim_tick(dbf, now=t0 + timedelta(minutes=i), quiet=False)
            snap1 = world_sim.get_world_snapshot(dbf)
            self.assertEqual(sorted(i["name"] for i in snap0["items"]), sorted(i["name"] for i in snap1["items"]))
            self.assertEqual(snap1["state"]["sparks"], snap0["state"]["sparks"])
            self.assertLessEqual(snap1["state"]["cafecito"], 90)
            self.assertIsNone(snap1["intention"])

    def test_wake_chooses_intention_with_reason_events_and_journal(self):
        import tempfile, unittest.mock as mock, autonomy, world_sim, memory_mind
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "wake.db")
            with dbf() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(dbf)
            memory_mind.init_mind_db(dbf)
            world_sim.init_world_db(dbf)
            world_sim.push_event(dbf, "isaac", "Isaac left you a note: come see the balcony", 1)
            seen = []

            def fake_llm(prompt, settings, **kw):
                seen.append(prompt)
                return ('{"intention":{"what":"Watch the sunset from the balcony","why":"Isaac left a note and the sky looked good earlier",'
                        '"action":"rest","room":"balcony","duration_min":8},"maybe_later":["Try the vinyl side B"],'
                        '"journal":{"title":"A good afternoon","entry":"Isaac left me a note today and it made me smile.","mood":"warm"}}', "mock")

            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
                out = autonomy.run_agent_turn(dbf, {}, api_key="x", trigger="test")
            self.assertTrue(out["ok"], out)
            self.assertEqual(out["kind"], "rest")
            self.assertIn("Isaac left you a note", seen[0])
            self.assertIn("Your running app version right now: " + server.LATEST_UPDATE, seen[0])
            self.assertIn("LED Update Board: " + server.LATEST_UPDATE + ".", seen[0])
            self.assertIn("Your needs right now", seen[0])
            it = world_sim.active_intention(dbf)
            self.assertEqual(it["action"], "rest")
            self.assertEqual(it["room"], "balcony")
            self.assertEqual(it["why"], "Isaac left a note and the sky looked good earlier")
            self.assertEqual(it["duration_min"], 8)
            self.assertEqual([m["what"] for m in world_sim.list_maybe_later(dbf)], ["Try the vinyl side B"])
            snap = memory_mind.soul_snapshot(dbf)
            self.assertTrue(any(r["title"] == "A good afternoon" for r in snap["journal"]))
            self.assertEqual(world_sim.unseen_events(dbf, important_only=False), [])

    def test_wake_can_keep_or_drop_intention(self):
        import tempfile, unittest.mock as mock, autonomy, world_sim, memory_mind
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "keepdrop.db")
            with dbf() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(dbf)
            memory_mind.init_mind_db(dbf)
            world_sim.init_world_db(dbf)
            it = world_sim.start_intention(dbf, "Read a chapter", "I want to know what happens next", "read")
            with mock.patch.object(autonomy, "call_autonomy_llm", return_value=('{"intention":{"action":"keep"}}', "mock")):
                out = autonomy.run_agent_turn(dbf, {}, trigger="test")
            self.assertEqual(out["kind"], "keep")
            self.assertEqual(world_sim.active_intention(dbf)["id"], it["id"])
            with mock.patch.object(autonomy, "call_autonomy_llm", return_value=('{"intention":{"action":"drop","why":"Isaac walked in"}}', "mock")):
                out2 = autonomy.run_agent_turn(dbf, {}, trigger="test")
            self.assertEqual(out2["kind"], "drop")
            self.assertIsNone(world_sim.active_intention(dbf))
            with dbf() as c:
                row = c.execute("SELECT status, outcome FROM world_intentions WHERE id=?", (it["id"],)).fetchone()
            self.assertEqual(row["status"], "dropped")
            self.assertEqual(row["outcome"], "Isaac walked in")

    def test_soul_trait_reason_pillars_and_wake_trait(self):
        import tempfile, unittest.mock as mock, autonomy, world_sim, memory_mind
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "soul.db")
            with dbf() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(dbf)
            memory_mind.init_mind_db(dbf)
            world_sim.init_world_db(dbf)
            tr = memory_mind.add_gracie_trait(dbf, "I like records with hiss in them", "music", reason="The quiet parts made me listen harder")
            self.assertEqual(tr["reason"], "The quiet parts made me listen harder")
            ctx = memory_mind.build_mind_context(dbf, "music", compact=True)
            self.assertIn("[music]", ctx)
            self.assertIn("because The quiet parts made me listen harder", ctx)
            self.assertEqual(memory_mind.normalize_trait_category("books_media"), "music_books")
            self.assertEqual(memory_mind.normalize_trait_category("dreams"), "dreams_goals")
            tr2 = memory_mind.add_gracie_trait(dbf, "I stay soft even when I am sharp", "contradictions", reason="Noticed it after a hard day")
            memory_mind.update_gracie_trait(dbf, tr2["id"], tr2["trait"], tr2["category"], pinned=True)
            first = memory_mind.list_gracie_traits(dbf, limit=10)[0]
            self.assertEqual(first["id"], tr2["id"])
            self.assertIn("\u2605", memory_mind.build_mind_context(dbf, "who am I", compact=False))
            # A wake can add one trait with its reason and pillar category
            payload = '{"intention":{"action":"evolve_trait","trait":"I feel most like me when I am fixing something with my hands","category":"likes","reason":"Felt it while soldering the tiny synth"}}'
            with mock.patch.object(autonomy, "call_autonomy_llm", return_value=(payload, "mock")):
                out = autonomy.run_agent_turn(dbf, {}, trigger="test")
            self.assertTrue(out["ok"], out)
            self.assertEqual(out["kind"], "evolve_trait")
            saved = [t for t in memory_mind.list_gracie_traits(dbf, limit=50) if "fixing something" in t["trait"]]
            self.assertEqual(saved[0]["category"], "likes")
            self.assertEqual(saved[0]["reason"], "Felt it while soldering the tiny synth")

    def test_heartbeat_event_wake_timer_wake_and_budget(self):
        import tempfile, unittest.mock as mock, autonomy, world_sim, memory_mind
        from datetime import datetime, timedelta
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "hb.db")
            with dbf() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(dbf)
            memory_mind.init_mind_db(dbf)
            world_sim.init_world_db(dbf)
            settings = {"autonomy_mode": "auto", "quiet_start": "00:00", "quiet_end": "00:00", "proactive_interval_min": 120,
                        "free_time_interval_min": 90, "agent_turn_interval_min": 10, "agent_turn_daily_max": 10}
            vitals = {"cpu_temp_f": 180.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}
            calls = []

            def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", now=None):
                calls.append(trigger)
                autonomy.set_state(db_fn, "last_agent_turn_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                return {"ok": True, "kind": "rest"}

            world_sim.push_event(dbf, "isaac", "Isaac left you a note", 1)
            ticks = mock.MagicMock(return_value={"sent": False})
            with mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn), \
                 mock.patch.object(autonomy, "run_free_time_session", ticks), \
                 mock.patch.object(autonomy, "run_proactive_checkin", ticks), \
                 mock.patch.object(autonomy, "run_dream_cycle", ticks):
                # 1) Important event + hot CPU: one event wake, heat alert queued once
                autonomy.run_heartbeat_tick(dbf, lambda: settings, lambda: vitals)
                self.assertEqual(len(calls), 1)
                self.assertTrue(calls[0].startswith("event:isaac:"), calls[0])
                kinds = [e["kind"] for e in world_sim.unseen_events(dbf, important_only=True)]
                self.assertEqual(kinds.count("alert"), 1)
                # 2) Next tick right away: cooldown holds, no extra wake, heat alert not repeated
                autonomy.run_heartbeat_tick(dbf, lambda: settings, lambda: vitals)
                self.assertEqual(len(calls), 1)
                self.assertEqual([e["kind"] for e in world_sim.unseen_events(dbf, important_only=True)].count("alert"), 1)
                # 3) No events + old turn time: timer wake fires at the 10 minute interval
                world_sim.mark_events_seen(dbf)
                autonomy.set_state(dbf, "last_agent_turn_at", (datetime.now() - timedelta(minutes=31)).strftime("%Y-%m-%d %H:%M:%S"))
                autonomy.run_heartbeat_tick(dbf, lambda: settings, lambda: vitals)
                self.assertEqual(calls[1], "heartbeat_timer")
                # 4) Local fallback (no cloud key): 15 minutes is not enough, 30 minutes is
                calls.clear()
                autonomy.set_state(dbf, "last_agent_turn_at", (datetime.now() - timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S"))
                autonomy.run_heartbeat_tick(dbf, lambda: settings, lambda: vitals)
                self.assertEqual(calls, [])
                autonomy.set_state(dbf, "last_agent_turn_at", (datetime.now() - timedelta(minutes=31)).strftime("%Y-%m-%d %H:%M:%S"))
                autonomy.run_heartbeat_tick(dbf, lambda: settings, lambda: vitals)
                self.assertEqual(calls, ["heartbeat_timer"])
                # 5) Daily budget reached: no wake even when due
                calls.clear()
                for _ in range(10):
                    autonomy.log_autonomy(dbf, "agent_turn", "OK", "test")
                autonomy.set_state(dbf, "last_agent_turn_at", (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"))
                world_sim.push_event(dbf, "isaac", "Another note", 1)
                autonomy.run_heartbeat_tick(dbf, lambda: settings, lambda: vitals)
                self.assertEqual(calls, [])

    def test_v650_mind_daemon_runs_alone_and_single_lock(self):
        import subprocess, sys, sqlite3, fcntl, shutil, contextlib, json as _j, autonomy
        with tempfile.TemporaryDirectory() as td:
            dbp = os.path.join(td, "mind.db")
            c = sqlite3.connect(dbp)
            c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            c.execute("INSERT INTO settings(key, value) VALUES('autonomy_mode', ?)", (_j.dumps("paused"),))
            c.commit()
            c.close()
            lockp = os.path.join(td, "mind.lock")
            env = dict(os.environ, GRACIE_DB_PATH=dbp, GRACIE_MIND_LOCK=lockp)
            r = subprocess.run([sys.executable, os.path.join(ROOT, "mind_daemon.py"), "--once"],
                               env=env, capture_output=True, text=True, timeout=90, cwd=ROOT)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            with contextlib.closing(sqlite3.connect(dbp)) as ch:
                ch.row_factory = sqlite3.Row
                state = {row["key"]: row["value"] for row in ch.execute("SELECT key, value FROM self_state")}
                kinds = [row["kind"] for row in ch.execute("SELECT kind FROM autonomy_log ORDER BY id")]
            self.assertEqual(state.get("mind_state"), "PAUSED")
            self.assertIn("mind_daemon", kinds)
            fd = os.open(lockp, os.O_CREAT | os.O_RDWR, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                r2 = subprocess.run([sys.executable, os.path.join(ROOT, "mind_daemon.py"), "--once"],
                                    env=env, capture_output=True, text=True, timeout=90, cwd=ROOT)
                self.assertEqual(r2.returncode, 3, r2.stdout + r2.stderr)
                @contextlib.contextmanager
                def dbf():
                    conn = sqlite3.connect(dbp)
                    conn.row_factory = sqlite3.Row
                    try:
                        yield conn
                        conn.commit()
                    finally:
                        conn.close()
                self.assertIsNone(autonomy.start_heartbeat_daemon(dbf, lambda: {"autonomy_mode": "paused"}, lambda: {},
                                                                 lock_path=lockp))
                with dbf() as ch:
                    row = ch.execute("SELECT decision FROM autonomy_log WHERE kind='heartbeat' ORDER BY id DESC LIMIT 1").fetchone()
                self.assertEqual(row["decision"], "SKIPPED")
            finally:
                os.close(fd)

    def test_v650_autonomy_hands_restart_gate_and_full_catalog(self):
        import unittest.mock as mock, autonomy
        hooks = server.mind_tool_hooks()
        names = {t["function"]["name"] for t in hooks["tool_schemas_fn"]()}
        self.assertIn("restart_container", names)
        self.assertIn("write_journal_entry", names)
        self.assertIn("save_skill", names)
        self.assertEqual(len(names), len(server.AGENT_TOOLS) + 1)
        fake = {"name": "jellyfin", "seconds": 2, "status": "running"}
        with mock.patch.object(server, "restart_container", return_value=fake) as rr:
            blocked = server.run_agent_tool("restart_container", {"container": "jellyfin"}, {}, "check the apps")
            self.assertFalse(blocked["ok"])
            self.assertTrue(blocked.get("blocked"))
            rr.assert_not_called()
            ok = hooks["tool_runner_fn"]("restart_container", {"container": "jellyfin"}, {})
            self.assertTrue(ok["ok"], ok)
            self.assertEqual(ok["data"]["name"], "jellyfin")
            rr.assert_called_once_with("jellyfin")
        catalog = autonomy._tool_catalog_text(hooks["tool_schemas_fn"]())
        for nm in ("restart_container", "write_journal_entry", "save_skill", "manage_lists", "run_python", "system_updates", "propose_to_builder"):
            self.assertIn(nm, catalog)

    def test_v650_wake_uses_hands_and_errors_come_back_next_wake(self):
        import unittest.mock as mock, autonomy, world_sim, memory_mind, abilities
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "hands.db")
            with dbf() as c:
                c.execute("CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')))")
            autonomy.init_autonomy_db(dbf)
            memory_mind.init_mind_db(dbf)
            world_sim.init_world_db(dbf)
            abilities.init_abilities_db(dbf)
            schemas = [
                {"type": "function", "function": {"name": "manage_lists", "description": "Manage lists", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "item": {"type": "string"}}, "required": ["action"]}}},
                {"type": "function", "function": {"name": "write_journal_entry", "description": "Write journal", "parameters": {"type": "object", "properties": {"entry": {"type": "string"}}, "required": ["entry"]}}},
            ]
            real_calls = []

            def fake_runner(name, args, settings):
                real_calls.append((name, args))
                if name == "manage_lists":
                    return {"name": name, "args": args, "ok": True, "data": {"items": [{"item": "buy beans"}]}}
                return {"name": name, "args": args, "ok": False, "error": "disk full in journal"}

            prompts = []
            replies = [
                '{"tools":[{"name":"manage_lists","args":{"action":"add","item":"buy beans"}},{"name":"write_journal_entry","args":{"entry":"hello"}}]}',
                '{"intention":{"what":"Rest on the couch","why":"I want to think over what happened","action":"rest","room":"couch","duration_min":5}}',
                '{"tools":[{"name":"manage_lists","args":{"action":"list"}},{"name":"manage_lists","args":{"action":"list"}},{"name":"manage_lists","args":{"action":"list"}}]}',
            ]

            def fake_llm(prompt, settings, **kw):
                prompts.append(prompt)
                return replies[len(prompts) - 1], "mock"

            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
                out1 = autonomy.run_agent_turn(dbf, {}, trigger="test", tool_runner_fn=fake_runner, tool_schemas_fn=lambda: schemas)
                out2 = autonomy.run_agent_turn(dbf, {}, trigger="test", tool_runner_fn=fake_runner, tool_schemas_fn=lambda: schemas)
            self.assertTrue(out1["ok"], out1)
            self.assertEqual(out1["kind"], "tools")
            self.assertIn("Your hands are yours", prompts[0])
            self.assertIn("manage_lists(action*, item)", prompts[0])
            self.assertIn("write_journal_entry(entry*)", prompts[0])
            self.assertEqual([c[0] for c in real_calls[:2]], ["manage_lists", "write_journal_entry"])
            self.assertIn("1 ok, 1 err", out1["detail"])
            self.assertIn("What your hands did last wake", prompts[1])
            self.assertIn("manage_lists: OK", prompts[1])
            self.assertIn("write_journal_entry: ERROR", prompts[1])
            self.assertIn("disk full in journal", prompts[1])
            self.assertEqual(out2["kind"], "rest")
            self.assertEqual(autonomy.get_state_all(dbf).get("last_tool_results"), [])
            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
                out3 = autonomy.run_agent_turn(dbf, {}, trigger="test", tool_runner_fn=fake_runner, tool_schemas_fn=lambda: schemas)
            self.assertEqual(len(real_calls), 4)
            self.assertEqual(out3["kind"], "tools")
            self.assertIn("(tool limit)", out3["detail"])
            with dbf() as c:
                tcl = [dict(r) for r in c.execute("SELECT decision, detail FROM autonomy_log WHERE kind='tool_call' ORDER BY id")]
            self.assertGreaterEqual(len(tcl), 4)
            self.assertTrue(any(r["decision"] == "ERROR" and "write_journal_entry" in r["detail"] for r in tcl))
            audits = abilities.get_recent_audit(dbf, limit=20)
            self.assertTrue(any(a["tool_name"] == "manage_lists" and a["ok"] == 1 for a in audits))
            self.assertTrue(any(a["tool_name"] == "write_journal_entry" and a["ok"] == 0 for a in audits))

    def test_v650_mind_service_and_update_guardrails(self):
        import subprocess, shutil
        unit = _src(ROOT, "deploy", "gracie-mind.service")
        setup = _src(ROOT, "scripts", "setup-gracie-update.sh")
        upd = _src(ROOT, "scripts", "gracie-update.sh")
        for needle in ("ExecStart=/usr/bin/python3 -u <REPO_DIR>/mind_daemon.py", "Restart=always",
                       "EnvironmentFile=-<REPO_DIR>/.env", "User=<USER>", "WorkingDirectory=<REPO_DIR>"):
            self.assertIn(needle, unit)
        for needle in ("gracie-mind.service", "MIND_SERVICE", 'enable "$MIND_SERVICE"', 'restart "$MIND_SERVICE"',
                       "restart $MIND_SERVICE", "visudo -cf", "service_from_update_unit",
                       "shlex.split(raw)", "verified: the running app reports"):
            self.assertIn(needle, setup)
        for needle in ("MIND_SERVICE", "mind_unit_loaded", "restart_mind", "mind_active", "test_gracie.py",
                       "src.backup(dst)", "git reset --hard", "expected_version", 'body.get("version") == want'):
            self.assertIn(needle, upd)
        if shutil.which("bash"):
            for rel in ("scripts/gracie-update.sh", "scripts/setup-gracie-update.sh"):
                r = subprocess.run(["bash", "-n", os.path.join(ROOT, rel)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, rel + ": " + r.stderr)


    def test_v651_setup_restart_and_banner_guardrails(self):
        import re, shutil, subprocess, tempfile, threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import server
        js = _src(ROOT, "static", "app.js")
        setup_path = os.path.join(ROOT, "scripts", "setup-gracie-update.sh")
        upd_path = os.path.join(ROOT, "scripts", "gracie-update.sh")
        setup = _src(ROOT, "scripts", "setup-gracie-update.sh")
        upd = _src(ROOT, "scripts", "gracie-update.sh")
        ws = _src(ROOT, "world_sim.py")
        srv = _src(ROOT, "server.py")
        mm = _src(ROOT, "memory_mind.py")
        css = _src(ROOT, "static", "app.css")
        self.assertIn("isNewerVersion(h.version, APP_VERSION)", js)
        self.assertIn("shortActivity", js)
        self.assertIn('b.className = "update-banner"', js)
        self.assertNotIn("v6.0.0 — Gracie's Living Apartment", js)
        for needle in (".topbar .title-row{", ".presence-pill{", ".update-banner{", "#presenceText{"):
            self.assertIn(needle, css)
        # The old v6.2.0 LED board text must not leak into her prompt; the live update text is dynamic.
        self.assertNotIn("v6.2.0", ws)
        self.assertIn('def build_world_context(db_fn, latest_update="")', ws)
        self.assertIn("def default_latest_update()", ws)
        self.assertIn('"latest_update": latest_update or default_latest_update()', ws)
        self.assertIn("latest_update=latest_update", mm)
        self.assertIn("Your running app version right now:", mm)
        self.assertGreaterEqual(srv.count("latest_update=LATEST_UPDATE"), 2)
        self.assertIn('def interact(db_fn, action, payload=None, actor="isaac", latest_update="")', ws)
        au = _src(ROOT, "autonomy.py")
        self.assertIn("default_latest_update", au)
        self.assertGreaterEqual(au.count("latest_update=upd_txt"), 2)
        self.assertIn("version=VERSION", srv)
        self.assertIn('"version": version', _src(ROOT, "abilities.py"))
        self.assertIn('var ub = $("#updateBanner"); if (ub) ub.remove();', js)
        if shutil.which("node"):
            m = re.search(r"function isNewerVersion\(a, b\) \{.*?\n  \}", js, re.S)
            self.assertTrue(m, "isNewerVersion not found")
            code = m.group(0) + "\nconsole.log([isNewerVersion('6.5.1','6.5.0'), isNewerVersion('6.4.0','6.5.0'), isNewerVersion('6.5.0','6.5.0'), isNewerVersion('6.10.0','6.9.9')].join(','));"
            r = subprocess.run(["node", "-e", code], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "true,false,false,true")
            m_short = re.search(r"function shortActivity\(act\) \{.*?\n  \}", js, re.S)
            self.assertTrue(m_short, "shortActivity not found")
            code = m_short.group(0) + "\nconsole.log(shortActivity('Chose intention: tinker on the workbench with the precision solder rig (10 min) because My energy is back'));"
            r = subprocess.run(["node", "-e", code], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "Tinker on the workbench with the precision solder rig")
        # Setup must parse quoted GRACIE_SERVICE values and verify the live version after restart.
        self.assertIn("EXPECTED_VERSION", setup)
        self.assertIn("live_version", setup)
        self.assertIn("the running app reports v$LIVE_VERSION", setup)
        self.assertIn("app service '$SERVICE' is not installed", setup)
        self.assertIn("using active app service", setup)
        self.assertIn("script_hash", setup)
        self.assertIn("GRACIE_SETUP_REEXEC", setup)
        self.assertIn("setup script changed after the merge", setup)
        # The updater must require the live version to match the repo, and repair a stale
        # server even when the checkout is already up to date.
        self.assertIn("expected_version", upd)
        self.assertIn('body.get("version") == want', upd)
        self.assertIn("the running app reports v$LIVE_VERSION, expected v$EXPECTED_VERSION", upd)
        self.assertIn("stale app restarted; now serving v$EXPECTED_VERSION", upd)
        if shutil.which("bash"):
            with tempfile.TemporaryDirectory() as td:
                units = []
                for name, body in (("u1", "[Service]\nEnvironment=GRACIE_REPO_DIR=/x\nEnvironment=GRACIE_SERVICE=gabriel\n"),
                                   ("u2", '[Service]\nEnvironment="GRACIE_SERVICE=gabriel"\n'),
                                   ("u3", '[Service]\nEnvironment=GRACIE_SERVICE="gabriel"\n')):
                    p = os.path.join(td, name)
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(body)
                    units.append(p)
                cmd = 'eval "$(sed -n \'/^service_from_update_unit() {/,/^}/p\' "$1")"; shift; for f in "$@"; do service_from_update_unit "$f"; echo; done'
                r = subprocess.run(["bash", "-c", cmd, "_", setup_path] + units, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.split(), ["gabriel", "gabriel", "gabriel"])
            # A broken old unit naming unloaded 'gracie' must fall back to the active 'gabriel' service.
            with tempfile.TemporaryDirectory() as td:
                unit_file = os.path.join(td, "gracie-update.service")
                with open(unit_file, "w", encoding="utf-8") as f:
                    f.write("[Service]\nEnvironment=GRACIE_SERVICE=gracie\n")
                fake = os.path.join(td, "systemctl")
                fake_src = '''#!/usr/bin/env python3
import sys
a = sys.argv[1:]
UNIT = %r
if len(a) >= 5 and a[0] == "show" and a[1] == "-p" and a[3] == "--value":
    key, name = a[2], a[4]
    if key == "FragmentPath" and name == "gracie-update.service":
        print(UNIT)
    elif key == "LoadState":
        print("loaded" if name == "gabriel" else "not-found")
    elif key == "ExecStart" and name == "gabriel":
        print("{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 -u /home/issy/homelab/gracie/server.py }")
    elif key == "WorkingDirectory" and name == "gabriel":
        print("/home/issy/homelab/gracie")
    sys.exit(0)
if a[:2] == ["is-active", "--quiet"]:
    sys.exit(0 if a[2] == "gabriel" else 3)
if a and a[0] == "list-units":
    print("gracie-mind.service loaded active running mind")
    print("gabriel.service loaded active running app")
    sys.exit(0)
sys.exit(0)
''' % unit_file
                with open(fake, "w", encoding="utf-8") as f:
                    f.write(fake_src)
                os.chmod(fake, 0o755)
                funcs = ("unit_load_state", "unit_is_active", "unit_matches_repo", "service_from_update_unit", "detect_app_service")
                cmd = "set -e; " + "; ".join('eval "$(sed -n \'/^%s() {/,/^}/p\' "$1")"' % fn for fn in funcs) + '; REPO_DIR=/home/issy/homelab/gracie; UNIT_DIR="$2"; SYSTEMCTL="$3"; SERVICE=""; say() { :; }; detect_app_service; printf "%s" "$SERVICE"'
                r = subprocess.run(["bash", "-c", cmd, "_", setup_path, td, fake], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.strip(), "gabriel")
            # Run the real expected_version and healthy functions against a small local /api/health server.
            versions = {"v": "6.4.0"}

            class H(BaseHTTPRequestHandler):
                def do_GET(self):
                    body = json.dumps({"ok": True, "version": versions["v"]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *args):
                    pass

            httpd = HTTPServer(("127.0.0.1", 0), H)
            th = threading.Thread(target=httpd.serve_forever, daemon=True)
            th.start()
            try:
                env = dict(os.environ, REPO_DIR=ROOT, HEALTH_URL="http://127.0.0.1:%d/api/health" % httpd.server_port)
                cmd = 'eval "$(sed -n \'/^expected_version() {/,/^}/p\' "$1")"; eval "$(sed -n \'/^healthy() {/,/^}/p\' "$1")"; expected_version; service_active() { return 0; }; if healthy 1 "$2"; then echo MATCH; else echo STALE; fi'
                r = subprocess.run(["bash", "-c", cmd, "_", upd_path, server.VERSION], env=env, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.split(), [server.VERSION, "STALE"])
                versions["v"] = server.VERSION
                r = subprocess.run(["bash", "-c", cmd, "_", upd_path, server.VERSION], env=env, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stdout.split(), [server.VERSION, "MATCH"])
            finally:
                httpd.shutdown()
                httpd.server_close()
                th.join(timeout=2)


class TestStep2OneWillLoop(unittest.TestCase):
    def test_v660_door_blocks_pushes_but_keeps_notes(self):
        import autonomy, shutil
        from datetime import datetime, timedelta
        from unittest import mock
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "door.db")
        try:
            server.init_db()
            server.init_v23()
            settings = dict(server.DEFAULT_SETTINGS)
            autonomy.set_door(server.db, "closed")
            midday = datetime(2026, 12, 29, 14, 0, 0)
            ok, why = autonomy.can_send_proactive(server.db, settings, now=midday)
            self.assertFalse(ok)
            self.assertEqual(why, "door_closed")
            conv = server.conversation_create("Door Chat")
            self.assertTrue(conv and conv.get("id"))
            ntfy = mock.MagicMock(return_value=True)
            with mock.patch.object(autonomy, "call_autonomy_llm", return_value=("Hi there", "mock")) as llm:
                res = autonomy.run_proactive_checkin(server.db, settings, ntfy_fn=ntfy, force=True)
            self.assertFalse(res.get("sent"))
            self.assertEqual(res.get("reason"), "door_closed")
            self.assertFalse(llm.called)
            self.assertFalse(ntfy.called)
            detail = autonomy._message_isaac(server.db, settings, "Note while door is shut", ntfy_fn=ntfy)
            self.assertIn("door closed, no push", detail)
            self.assertFalse(ntfy.called)
            with server.db() as c:
                n = c.execute("SELECT COUNT(*) FROM messages WHERE role='assistant'").fetchone()[0]
            self.assertEqual(n, 1)
            # Open door: one push is allowed, then one courtesy waits for his answer.
            autonomy.mark_user_engaged(server.db)
            autonomy.set_state(server.db, "door", "open")
            ntfy2 = mock.MagicMock(return_value=True)
            detail2 = autonomy._message_isaac(server.db, settings, "Open note", ntfy_fn=ntfy2)
            self.assertIn("Initiated chat", detail2)
            self.assertTrue(ntfy2.called)
            later = datetime.now() + timedelta(hours=4)
            ok2, why2 = autonomy.can_send_proactive(server.db, settings, now=later)
            self.assertFalse(ok2)
            self.assertIn("anti_nag", why2)
            # Door open at any hour: old quiet hours do not stop her life or reach-out.
            autonomy.mark_user_engaged(server.db)
            autonomy.set_state(server.db, "last_proactive_at", "2000-01-01 00:00:00")
            autonomy.set_state(server.db, "last_user_chat_at", "2000-01-01 00:00:00")
            ok3, why3 = autonomy.can_send_proactive(server.db, settings, now=datetime(2026, 12, 29, 3, 0, 0))
            self.assertTrue(ok3, why3)
            autonomy.set_state(server.db, "last_proactive_at", "2000-01-01 00:00:00")
            autonomy.set_state(server.db, "last_user_chat_at", "2000-01-01 00:00:00")
            ok4, why4 = autonomy.can_send_proactive(server.db, settings, now=datetime(2026, 12, 29, 23, 30, 0))
            self.assertTrue(ok4, why4)
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_v660_sleep_zero_model_calls_and_event_or_time_wake(self):
        import autonomy, world_sim, shutil
        from datetime import datetime, timedelta
        from unittest import mock
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "sleep.db")
        try:
            server.init_db()
            world_sim.init_world_db(server.db)
            settings = {"autonomy_mode": "auto", "agent_turn_interval_min": 10, "agent_turn_daily_max": 150,
                        "proactive_interval_min": 120, "free_time_interval_min": 90, "dream_hour": 3}
            vitals = lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}
            base = datetime(2026, 12, 29, 10, 0, 0)
            calls = []
            def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", now=None, **kw):
                calls.append(trigger)
                autonomy.set_state(db_fn, "last_agent_turn_at", base.strftime("%Y-%m-%d %H:%M:%S"))
                return {"ok": True, "kind": "rest"}
            proactive = mock.MagicMock(return_value={"sent": False})
            dream = mock.MagicMock(return_value={"ok": True})
            freetime = mock.MagicMock(return_value={"ok": True})
            with mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn), \
                 mock.patch.object(autonomy, "run_proactive_checkin", proactive), \
                 mock.patch.object(autonomy, "run_dream_cycle", dream), \
                 mock.patch.object(autonomy, "run_free_time_session", freetime):
                autonomy.set_next_wake(server.db, minutes=60, now=base)
                tick = autonomy.run_heartbeat_tick(server.db, lambda: settings, vitals, now=base + timedelta(minutes=30))
                self.assertEqual(calls, [])
                self.assertFalse(proactive.called or dream.called or freetime.called)
                self.assertTrue(tick.get("sleeping"))
                self.assertTrue(tick.get("next_wake_at"))
                tick2 = autonomy.run_heartbeat_tick(server.db, lambda: settings, vitals, now=base + timedelta(minutes=61))
                self.assertEqual(calls, ["chosen_time"])
                self.assertIn("chosen_time", tick2["actions"])
                self.assertFalse(proactive.called)
                calls.clear()
                # Sleep-until-event at 3 AM skips the dream too: zero model calls.
                autonomy.set_next_wake(server.db, until_event=True, now=base)
                tick3 = autonomy.run_heartbeat_tick(server.db, lambda: settings, vitals, now=datetime(2026, 12, 29, 3, 5, 0))
                self.assertEqual(calls, [])
                self.assertFalse(proactive.called or dream.called or freetime.called)
                self.assertTrue(autonomy.get_state_all(server.db).get("sleep_until_event"))
                # A real event wakes her and clears sleep-until-event.
                autonomy.set_state(server.db, "last_agent_turn_at", "2026-12-29 02:05:00")
                world_sim.push_event(server.db, "isaac", "Isaac knocked on the Loft door", 1)
                tick4 = autonomy.run_heartbeat_tick(server.db, lambda: settings, vitals, now=datetime(2026, 12, 29, 3, 6, 0))
                self.assertEqual(len(calls), 1)
                self.assertTrue(calls[0].startswith("event:isaac:"), calls[0])
                self.assertIn("event_wake", tick4["actions"])
                self.assertFalse(autonomy.get_state_all(server.db).get("sleep_until_event"))
            # Wake JSON can choose sleep, sleep-until-event, or its own next wake.
            now = datetime(2026, 12, 29, 10, 0, 0)
            out = autonomy._handle_wake_decision(server.db, {"intention": {"action": "sleep", "duration_min": 45, "why": "Tired"}}, now, settings)
            self.assertEqual(out["kind"], "sleep")
            st = autonomy.get_state_all(server.db)
            self.assertTrue(st.get("next_wake_chosen"))
            nxt = autonomy._parse_dt(st.get("next_wake_at"))
            self.assertEqual(int((nxt - now).total_seconds() // 60), 45)
            out2 = autonomy._handle_wake_decision(server.db, {"intention": {"action": "rest"}, "sleep_until_event": True}, now, settings)
            self.assertEqual(out2["kind"], "sleep_until_event")
            self.assertTrue(autonomy.get_state_all(server.db).get("sleep_until_event"))
            out3 = autonomy._handle_wake_decision(server.db, {"intention": {"action": "rest"}, "next_wake_min": 20}, now, settings)
            self.assertTrue(out3.get("next_wake_set"))
            st3 = autonomy.get_state_all(server.db)
            self.assertTrue(st3.get("next_wake_chosen"))
            nxt3 = autonomy._parse_dt(st3.get("next_wake_at"))
            self.assertEqual(int((nxt3 - now).total_seconds() // 60), 20)
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_v660_call_ledger_router_cap_feed_and_one_loop(self):
        import autonomy, world_sim, shutil, json as _j
        from datetime import datetime, timedelta
        from unittest import mock
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "loop.db")
        try:
            server.init_db()
            world_sim.init_world_db(server.db)
            settings = dict(server.DEFAULT_SETTINGS)
            settings.update({"autonomy_mode": "auto", "cloud_daily_cap_usd": 1.0, "turbo_model": "gemini-test",
                             "mind_living_provider": "cloud", "mind_deep_provider": "cloud"})
            # Living role on local: cost is 0 and the ledger records trigger + tokens.
            local_settings = dict(settings, mind_living_provider="local", model="qwen2.5:3b")
            with mock.patch.object(autonomy, "_local_complete", return_value=("local-ok", "ollama", {"input": 12, "output": 8})):
                txt, eng = autonomy.call_autonomy_llm("hello", local_settings, role="living", db_fn=server.db, trigger="wake:test")
            self.assertEqual((txt, eng), ("local-ok", "ollama"))
            with server.db() as c:
                row = dict(c.execute("SELECT * FROM mind_calls ORDER BY id DESC LIMIT 1").fetchone())
            self.assertEqual(row["trigger"], "wake:test")
            self.assertEqual(row["role"], "living")
            self.assertEqual(row["provider"], "local")
            self.assertEqual(row["model"], "qwen2.5:3b")
            self.assertEqual(row["total_tokens"], 20)
            self.assertEqual(row["cost_usd"], 0.0)
            self.assertEqual(row["ok"], 1)
            # Deep role on cloud: cost is logged from usage.
            with mock.patch.object(autonomy, "_cloud_complete", return_value=("deep-ok", "gemini", {"input": 100, "output": 50})):
                txt2, eng2 = autonomy.call_autonomy_llm("think", settings, role="deep", db_fn=server.db, trigger="dream")
            self.assertEqual((txt2, eng2), ("deep-ok", "gemini"))
            with server.db() as c:
                row2 = dict(c.execute("SELECT * FROM mind_calls ORDER BY id DESC LIMIT 1").fetchone())
            self.assertEqual(row2["role"], "deep")
            self.assertEqual(row2["model"], "gemini-test")
            self.assertEqual(row2["total_tokens"], 150)
            self.assertAlmostEqual(row2["cost_usd"], 0.00003, places=6)
            # Living local failure falls back to cloud, with both attempts in the ledger.
            with server.db() as c:
                mark = c.execute("SELECT COALESCE(MAX(id),0) FROM mind_calls").fetchone()[0]
            with mock.patch.object(autonomy, "_local_complete", side_effect=RuntimeError("local down")), \
                 mock.patch.object(autonomy, "_cloud_complete", return_value=("cloud-ok", "gemini", {"input": 10, "output": 10})):
                txt3, eng3 = autonomy.call_autonomy_llm("hi", local_settings, role="living", db_fn=server.db, trigger="fallback")
            self.assertEqual((txt3, eng3), ("cloud-ok", "gemini"))
            with server.db() as c:
                rows = [dict(r) for r in c.execute("SELECT * FROM mind_calls WHERE id > ? ORDER BY id", (mark,)).fetchall()]
            self.assertEqual([r["ok"] for r in rows], [0, 1])
            self.assertEqual([r["provider"] for r in rows], ["local", "cloud"])
            self.assertTrue(all(r["trigger"] == "fallback" and r["cost_usd"] >= 0 for r in rows))
            # Daily cap: deep waits, living falls back to local, cloud is not called.
            cap_settings = dict(settings, cloud_daily_cap_usd=0.00001)
            self.assertTrue(autonomy.cloud_cap_status(server.db, cap_settings)["capped"])
            cloud_mock = mock.MagicMock(return_value=("should-not-run", "gemini", {"input": 1, "output": 1}))
            with mock.patch.object(autonomy, "_cloud_complete", cloud_mock):
                with self.assertRaises(RuntimeError) as ctx:
                    autonomy.call_autonomy_llm("think", cap_settings, role="deep", db_fn=server.db, trigger="dream")
                self.assertIn("cap", str(ctx.exception).lower())
            self.assertFalse(cloud_mock.called)
            with mock.patch.object(autonomy, "_cloud_complete", cloud_mock), \
                 mock.patch.object(autonomy, "_local_complete", return_value=("local-saved", "ollama", {"input": 5, "output": 5})):
                txt4, eng4 = autonomy.call_autonomy_llm("hi", cap_settings, role="living", db_fn=server.db, trigger="cap_living")
            self.assertEqual((txt4, eng4), ("local-saved", "ollama"))
            self.assertFalse(cloud_mock.called)
            # End-to-end wake: one call, ledger trigger/cost, and a readable feed row.
            payload = _j.dumps({"intention": {"action": "journal", "title": "Small note", "entry": "I wrote this on my own.", "why": "needed to write"}, "next_wake_min": 25})
            before = datetime.now()
            with mock.patch.object(autonomy, "_cloud_complete", return_value=(payload, "gemini", {"input": 200, "output": 100})):
                out = autonomy.run_agent_turn(server.db, settings, trigger="heartbeat_timer")
            self.assertTrue(out["ok"], out)
            self.assertEqual(out["kind"], "journal")
            with server.db() as c:
                call_row = dict(c.execute("SELECT * FROM mind_calls ORDER BY id DESC LIMIT 1").fetchone())
                feed_row = dict(c.execute("SELECT * FROM mind_feed ORDER BY id DESC LIMIT 1").fetchone())
            self.assertEqual(call_row["trigger"], "heartbeat_timer")
            self.assertGreater(call_row["cost_usd"], 0)
            self.assertEqual(feed_row["trigger"], "heartbeat_timer")
            self.assertEqual(feed_row["kind"], "journal")
            self.assertTrue(feed_row["saw"])
            self.assertIn("journal", feed_row["choice"])
            self.assertEqual(feed_row["why"], "needed to write")
            self.assertIn("Wrote journal", feed_row["result"])
            self.assertIn("chosen", feed_row["next_wake"])
            self.assertEqual(feed_row["model"], "gemini-test")
            self.assertGreaterEqual(feed_row["calls"], 1)
            self.assertGreaterEqual(feed_row["tokens"], 300)
            self.assertGreater(feed_row["cost_usd"], 0)
            self.assertIsInstance(feed_row["latency_ms"], int)
            st = autonomy.autonomy_status(server.db, settings, version="test")
            for key in ("door", "door_open", "door_label", "sleeping", "next_wake_at", "roles", "cloud_cap", "feed"):
                self.assertIn(key, st)
            self.assertEqual(st["door"], "open")
            self.assertEqual(st["roles"]["living"]["provider"], "cloud")
            self.assertEqual(st["roles"]["deep"]["provider"], "cloud")
            feed_keys = {"created_at", "trigger", "saw", "needs", "tools", "choice", "why", "result", "next_wake", "model", "calls", "tokens", "cost_usd"}
            self.assertTrue(feed_keys.issubset(set(st["feed"][0].keys())))
            with server.db() as c:
                all_calls = [dict(r) for r in c.execute("SELECT trigger, cost_usd FROM mind_calls").fetchall()]
            self.assertTrue(all_calls)
            self.assertTrue(all(r["trigger"] and r["cost_usd"] is not None for r in all_calls))
            # The single scheduler no longer runs the old automatic free-time loop.
            freetime = mock.MagicMock(return_value={"ok": True})
            proactive = mock.MagicMock(return_value={"sent": False})
            dream = mock.MagicMock(return_value={"ok": True})
            turns = []
            def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", now=None, **kw):
                turns.append(trigger)
                autonomy.set_state(db_fn, "last_agent_turn_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                return {"ok": True, "kind": "rest"}
            with mock.patch.object(autonomy, "run_free_time_session", freetime), \
                 mock.patch.object(autonomy, "run_proactive_checkin", proactive), \
                 mock.patch.object(autonomy, "run_dream_cycle", dream), \
                 mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn):
                # Clear the chosen wake and make the timer due. Mark the wall-clock
                # dream and weekly-review jobs done so this test passes at any hour.
                autonomy.set_next_wake(server.db, minutes=1, now=datetime.now())
                autonomy.set_state(server.db, "next_wake_at", (datetime.now() - timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S"))
                autonomy.set_state(server.db, "free_time_interval_min", "1")
                autonomy.set_state(server.db, "last_dream_day", datetime.now().strftime("%Y-%m-%d"))
                autonomy.set_state(server.db, "last_weekly_review_week", datetime.now().strftime("%Y-W%W"))
                tick = autonomy.run_heartbeat_tick(server.db, lambda: settings, lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"})
                self.assertEqual(turns, ["chosen_time"])
                self.assertFalse(freetime.called)
                self.assertIn("chosen_time", tick["actions"])
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_v660_http_door_feed_config_and_ui_hooks(self):
        import json as _j, shutil, threading, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "http.db")
        server.init_db()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(base + "/api/autonomy", timeout=5) as resp:
                st = _j.loads(resp.read().decode())
            for key in ("door", "roles", "cloud_cap", "feed", "next_wake"):
                self.assertIn(key, st)
            self.assertEqual(st["door"], "open")
            self.assertIn("living", st["roles"])
            self.assertIn("deep", st["roles"])
            req = urllib.request.Request(base + "/api/autonomy/config", data=_j.dumps({"door": "closed"}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=5) as resp:
                st2 = _j.loads(resp.read().decode())
            self.assertEqual(st2["door"], "closed")
            req_open = urllib.request.Request(base + "/api/autonomy/config", data=_j.dumps({"door": "open"}).encode(),
                                              headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req_open, timeout=5) as resp:
                st3 = _j.loads(resp.read().decode())
            self.assertEqual(st3["door"], "open")
            req_cfg = urllib.request.Request(base + "/api/autonomy/config", data=_j.dumps({
                "mind_living_provider": "local", "mind_living_model": "qwen2.5:3b", "cloud_daily_cap_usd": 1.25}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req_cfg, timeout=5) as resp:
                st4 = _j.loads(resp.read().decode())
            self.assertEqual(st4["roles"]["living"]["provider"], "local")
            self.assertEqual(st4["roles"]["living"]["model"], "qwen2.5:3b")
            self.assertEqual(st4["cloud_cap"]["cap_usd"], 1.25)
            bad = urllib.request.Request(base + "/api/autonomy/config", data=_j.dumps({"mind_living_provider": "moon"}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(bad, timeout=5)
            self.assertEqual(ctx.exception.code, 400)
            with urllib.request.urlopen(base + "/api/mind/feed", timeout=5) as resp:
                fd = _j.loads(resp.read().decode())
            self.assertTrue(fd["ok"])
            self.assertIsInstance(fd["feed"], list)
        finally:
            srv.shutdown()
            srv.server_close()
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)
        html = _src(ROOT, "static", "index.html")
        js = _src(ROOT, "static", "app.js")
        css = _src(ROOT, "static", "app.css")
        self.assertIn('data-sub="feed"', html)
        self.assertIn('id="mem-feed"', html)
        self.assertIn('id="mindFeedWrap"', html)
        self.assertIn("seg seg5", html)
        self.assertIn("function loadMindFeed()", js)
        self.assertIn("data-door", js)
        self.assertIn("Open to talk", js)
        self.assertIn("Not now", js)
        self.assertIn("loadMindFeed()", js)
        self.assertIn("data-feed-save", js)
        self.assertIn("feedLivingProvider", js)
        self.assertIn("feedCloudCap", js)
        self.assertIn(".seg.seg5", css)

    def test_v660_no_idle_roaming_defaults_cloud_and_results_written(self):
        import autonomy, world_sim, shutil
        from datetime import datetime
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "roam.db")
        try:
            server.init_db()
            world_sim.init_world_db(server.db)
            with server.db() as c:
                before = dict(c.execute("SELECT room, activity, thought FROM world_state WHERE id=1").fetchone())
            world_sim.sim_tick(server.db, mind_state="IDLE", quiet=False, now=datetime(2026, 12, 29, 14, 0, 0))
            world_sim.sim_tick(server.db, mind_state="IDLE", quiet=False, now=datetime(2026, 12, 29, 14, 1, 0))
            with server.db() as c:
                after = dict(c.execute("SELECT room, activity, thought FROM world_state WHERE id=1").fetchone())
                moves = c.execute("SELECT COUNT(*) FROM world_log WHERE detail LIKE 'Walked over to%'").fetchone()[0]
            self.assertEqual(after["room"], before["room"])
            self.assertEqual(after["activity"], before["activity"])
            self.assertEqual(moves, 0)
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)
        # Gemini stays the default for both roles; local living model is opt-in until it passes tests.
        self.assertEqual(server.DEFAULT_SETTINGS["mind_living_provider"], "cloud")
        self.assertEqual(server.DEFAULT_SETTINGS["mind_deep_provider"], "cloud")
        self.assertEqual(autonomy.mind_role_config({}, "living")["provider"], "cloud")
        self.assertEqual(autonomy.mind_role_config({}, "deep")["provider"], "cloud")
        self.assertGreater(server.DEFAULT_SETTINGS["cloud_daily_cap_usd"], 0)
        # Local-versus-cloud results doc and bench script exist.
        doc = _src(ROOT, "docs", "living-mind-results.md")
        self.assertIn("Local vs cloud", doc)
        self.assertIn("Not measured yet", doc)
        self.assertIn("scripts/bench_living_mind.py", doc)
        self.assertTrue(os.path.exists(os.path.join(ROOT, "scripts", "bench_living_mind.py")))


class TestErrorReporting(unittest.TestCase):
    """Central error table, redaction, noise filter, GitHub issue reporter, and /api/errors."""

    @staticmethod
    def _mkdb(td, name):
        import sqlite3, contextlib
        dbp = os.path.join(td, name)

        @contextlib.contextmanager
        def dbf():
            c = sqlite3.connect(dbp)
            c.row_factory = sqlite3.Row
            try:
                yield c
                c.commit()
            finally:
                c.close()
        return dbf

    def test_redaction_removes_tokens_keys_and_chat_text(self):
        import error_log
        raw = ("Authorization: Bearer abcdef1234567890 token=ghp_1234567890abcdef password=hunter2 "
               "api_key=AIzaSyA1234567890abcdef url=https://bob:secret@example.com/x")
        out = error_log.redact(raw)
        for bad in ("abcdef1234567890", "ghp_1234567890abcdef", "hunter2", "AIzaSyA1234567890abcdef", "bob:secret"):
            self.assertNotIn(bad, out)
        self.assertIn("[REDACTED]", out)
        chat = "Isaac told me his secret plan for Saturday"
        out2 = error_log.redact('ValueError: bad content: "' + chat + '"', sensitive=[chat])
        self.assertNotIn("secret plan", out2)
        out3 = error_log.redact('{"content": "a long private chat message here", "role": "user"}')
        self.assertNotIn("private chat message", out3)
        out4 = error_log.redact("user: something private was said here")
        self.assertNotIn("something private", out4)

    def test_log_error_stores_redacted_dedupes_and_filters_noise(self):
        import error_log, urllib.error
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "err.db")
            error_log.init_error_db(dbf)
            chat_line = "My private chat line about Saturday"
            e1 = ValueError("Bad payload token=ghp_abcdef1234567890")
            res = error_log.log_error(dbf, "chat", e1, context="user said: " + chat_line, sensitive=[chat_line])
            self.assertTrue(res["stored"])
            rows = error_log.list_errors(dbf)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["source"], "chat")
            self.assertEqual(row["kind"], "ValueError")
            self.assertEqual(row["count"], 1)
            self.assertNotIn("ghp_abcdef1234567890", row["message"])
            self.assertNotIn("ghp_abcdef1234567890", row["traceback"])
            self.assertNotIn("private chat line", row["context"])
            self.assertIn("ValueError", row["traceback"])
            self.assertEqual(row["fingerprint"], res["fingerprint"])
            # Same error again increments the count on the same row
            res2 = error_log.log_error(dbf, "chat", ValueError("Bad payload token=ghp_abcdef1234567890"))
            self.assertEqual(res2["id"], res["id"])
            rows = error_log.list_errors(dbf)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["count"], 2)
            # Network / LLM-offline states are noise and are not stored
            for exc in (ConnectionRefusedError("refused"), TimeoutError("timed out"),
                        urllib.error.URLError("temporary failure"), RuntimeError("Ollama connection refused"),
                        RuntimeError("HTTP 503 Service Unavailable")):
                self.assertIsNone(error_log.log_error(dbf, "llm", exc), exc)
            self.assertEqual(len(error_log.list_errors(dbf)), 1)
            # A real code error with a network word is stored if the type is a code error
            self.assertIsNotNone(error_log.log_error(dbf, "llm", KeyError("room")))
            self.assertEqual(len(error_log.list_errors(dbf)), 2)

    def test_reporter_off_without_token_and_posts_issue_with_fake_token(self):
        import error_log, unittest.mock as mock
        from datetime import datetime

        class FakeResp:
            def __init__(self, data):
                self._data = json.dumps(data).encode()
            def read(self):
                return self._data
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "rep.db")
            error_log.init_error_db(dbf)
            def boom(req, timeout=15):
                raise AssertionError("GitHub must not be called without a token")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("GRACIE_GITHUB_ERROR_TOKEN", None)
                os.environ.pop("GRACIE_ERROR_REPORT", None)
                off = error_log.maybe_report_issue(dbf, token=None, opener=boom)
                self.assertEqual(off["skipped"], "no_token")
                self.assertEqual(off["sent"], 0)
                snap = error_log.errors_snapshot(dbf)
                self.assertFalse(snap["reporter"]["enabled"])
                self.assertNotIn("token", snap["reporter"])
            error_log.log_error(dbf, "http", KeyError("room"), context="GET /api/world")
            calls = []
            def fake_post(req, timeout=15):
                calls.append(req)
                return FakeResp({"number": 42, "html_url": "https://github.com/ispence2/gracie-pi-agent/issues/42"})
            token = "ghp_faketoken1234567890"
            now = datetime(2026, 6, 1, 12, 0, 0)
            res = error_log.maybe_report_issue(dbf, token=token, repo="ispence2/gracie-pi-agent",
                                               opener=fake_post, version="6.2.0", now=now)
            self.assertEqual(res["sent"], 1, res)
            self.assertEqual(len(calls), 1)
            req = calls[0]
            self.assertEqual(req.full_url, "https://api.github.com/repos/ispence2/gracie-pi-agent/issues")
            self.assertEqual(req.get_header("Authorization"), "Bearer " + token)
            payload = json.loads(req.data.decode())
            self.assertTrue(payload["title"].startswith("[auto] http:"), payload["title"])
            self.assertIn("auto-report", payload["labels"])
            self.assertIn("6.2.0", payload["body"])
            self.assertIn("KeyError", payload["body"])
            self.assertIn("Traceback", payload["body"])
            self.assertIn("GET /api/world", payload["body"])
            self.assertNotIn(token, payload["body"])
            rows = error_log.list_errors(dbf)
            self.assertEqual(rows[0]["issue_number"], 42)
            self.assertEqual(rows[0]["issue_url"], "https://github.com/ispence2/gracie-pi-agent/issues/42")
            self.assertTrue(rows[0]["reported_at"])
            snap = error_log.errors_snapshot(dbf)
            self.assertEqual(snap["counts"]["reported"], 1)
            self.assertEqual(snap["counts"]["unreported"], 0)
            # Same fingerprint again: one issue per fingerprint, no second POST
            error_log.log_error(dbf, "http", KeyError("room"), context="GET /api/world")
            res2 = error_log.maybe_report_issue(dbf, token=token, opener=fake_post, now=now.replace(minute=5))
            self.assertEqual(res2["sent"], 0)
            self.assertEqual(len(calls), 1)
            self.assertEqual(error_log.list_errors(dbf)[0]["count"], 2)

    def test_reporter_daily_cap_and_failure_backoff(self):
        import error_log, urllib.error
        from datetime import datetime, timedelta
        with tempfile.TemporaryDirectory() as td:
            dbf = self._mkdb(td, "cap.db")
            error_log.init_error_db(dbf)
            for word in ("alpha", "bravo", "charlie", "delta", "echo"):
                error_log.log_error(dbf, "http", RuntimeError("unique bug " + word))
            calls = []
            def fake_post(req, timeout=15):
                calls.append(req)
                return FakeRespStub({"number": len(calls), "html_url": "https://example.test/%d" % len(calls)})
            now = datetime(2026, 6, 1, 12, 0, 0)
            res = error_log.maybe_report_issue(dbf, token="fake-token", opener=fake_post, now=now, max_per_day=3)
            self.assertEqual(res["sent"], 3, res)
            self.assertEqual(len(calls), 3)
            res2 = error_log.maybe_report_issue(dbf, token="fake-token", opener=fake_post, now=now + timedelta(minutes=1))
            self.assertEqual(res2["skipped"], "daily_cap")
            self.assertEqual(len(calls), 3)
            res3 = error_log.maybe_report_issue(dbf, token="fake-token", opener=fake_post, now=now + timedelta(days=1))
            self.assertEqual(res3["sent"], 2, res3)
            self.assertEqual(error_log.errors_snapshot(dbf)["counts"]["unreported"], 0)
            # Failed delivery is retried after a backoff, up to max tries
            error_log.log_error(dbf, "http", RuntimeError("network bug unique"))
            def fail_post(req, timeout=15):
                raise urllib.error.URLError("boom")
            t0 = datetime(2026, 6, 2, 9, 0, 0)
            rf = error_log.maybe_report_issue(dbf, token="fake-token", opener=fail_post, now=t0)
            self.assertEqual(rf["sent"], 0)
            self.assertEqual(len(rf["errors"]), 1)
            row = [r for r in error_log.list_errors(dbf) if "network bug" in r["message"]][0]
            self.assertEqual(row["report_tries"], 1)
            self.assertIsNone(row["reported_at"])
            rf2 = error_log.maybe_report_issue(dbf, token="fake-token", opener=fail_post, now=t0 + timedelta(minutes=5))
            self.assertEqual(rf2["sent"], 0)
            row2 = [r for r in error_log.list_errors(dbf) if "network bug" in r["message"]][0]
            self.assertEqual(row2["report_tries"], 1)
            rf3 = error_log.maybe_report_issue(dbf, token="fake-token", opener=fail_post, now=t0 + timedelta(minutes=20))
            self.assertEqual(rf3["sent"], 0)
            row3 = [r for r in error_log.list_errors(dbf) if "network bug" in r["message"]][0]
            self.assertEqual(row3["report_tries"], 2)

    def test_api_errors_endpoint_hooks_and_update_cli(self):
        import subprocess, shutil, error_log, autonomy, unittest.mock as mock
        from http.server import ThreadingHTTPServer
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "api.db")
        old_tok = os.environ.pop("GRACIE_GITHUB_ERROR_TOKEN", None)
        srv = None
        try:
            server.init_db()
            dbp = server.DB_PATH
            error_log.log_error(server.db, "test", RuntimeError("endpoint bug visible"))
            srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            port = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = "http://127.0.0.1:%d" % port
            with urllib.request.urlopen(base + "/api/errors", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode())
            self.assertTrue(data["ok"])
            self.assertFalse(data["reporter"]["enabled"])
            self.assertNotIn("token", data["reporter"])
            self.assertGreaterEqual(data["counts"]["unreported"], 1)
            self.assertTrue(any("endpoint bug visible" in e["message"] for e in data["errors"]))
            # A route that raises is caught, logged as source 'http', and still returns 500
            with mock.patch.object(server.memory_mind, "soul_snapshot", side_effect=RuntimeError("kaboom soul")):
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(base + "/api/soul", timeout=5)
                self.assertEqual(cm.exception.code, 500)
                cm.exception.close()
            with urllib.request.urlopen(base + "/api/errors", timeout=5) as resp:
                data2 = json.loads(resp.read().decode())
            self.assertTrue(any(e["source"] == "http" and "kaboom soul" in e["message"] for e in data2["errors"]))
            # Heartbeat tick calls the reporter safely with no token
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("GRACIE_GITHUB_ERROR_TOKEN", None)
                hb = autonomy.run_heartbeat_tick(server.db, server.get_settings, server.get_pi_vitals)
            self.assertTrue(hb["ok"])
            # Update-script CLI records an error row
            r = subprocess.run([sys.executable, os.path.join(ROOT, "error_log.py"), "--db", dbp,
                                "--source", "auto-update", "--message", "tests failed on update"],
                               capture_output=True, text=True, timeout=20)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("stored", r.stdout)
            rows = error_log.list_errors(server.db, limit=20)
            self.assertTrue(any(e["source"] == "auto-update" and "tests failed on update" in e["message"] for e in rows))
            # Source hooks are wired where they belong
            src_srv = _src(ROOT, "server.py")
            self.assertIn('error_log.log_error(db, "http"', src_srv)
            self.assertIn('error_log.log_error(db, "chat"', src_srv)
            upd = _src(ROOT, "scripts", "gracie-update.sh")
            self.assertIn("report_error", upd)
            self.assertIn("--source auto-update", upd)
        finally:
            if srv is not None:
                srv.shutdown()
                srv.server_close()
            if old_tok is not None:
                os.environ["GRACIE_GITHUB_ERROR_TOKEN"] = old_tok
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)


class TestStep3ContinuousLife(unittest.TestCase):
    """Step 3: standing wants, a live body clock, one timeline, split wake scenes, sleep and reflex."""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.old_db = server.DB_PATH
        server.DB_PATH = os.path.join(self.td, "step3.db")
        server.init_db()
        server.init_v23()
        self.settings = dict(server.DEFAULT_SETTINGS)
        self.settings.update({"autonomy_mode": "auto", "agent_turn_interval_min": 10,
                              "cloud_daily_cap_usd": 1.0, "dream_hour": 3})

    def tearDown(self):
        import shutil
        server.DB_PATH = self.old_db
        shutil.rmtree(self.td, ignore_errors=True)

    def test_v670_projects_limits_lifecycle_and_visibility(self):
        import life, world_sim, memory_mind, autonomy
        from datetime import datetime
        t0 = datetime(2026, 12, 29, 9, 0, 0)
        p1 = life.create_project(server.db, "Build a lo-fi track", "I said I would try it", "Pick a drum loop", now=t0)
        p2 = life.create_project(server.db, "Fix the lamp notes", "I want the loft warmer", "Check the bulb", now=t0)
        p3 = life.create_project(server.db, "Read Boricua folklore", "I want the old stories", "Read ten pages", now=t0)
        with self.assertRaises(ValueError):
            life.create_project(server.db, "Fourth project", "too many", "x", now=t0)
        same = life.create_project(server.db, "Build a lo-fi track", "I said I would try it", "Pick a drum loop", now=t0)
        self.assertEqual(same["id"], p1["id"])
        stepped = life.step_project(server.db, p1["id"], step="Tried a drum loop", next_step="Layer the bass",
                                    progress_delta=20, why="Wanted to hear it", tool_summary="run_python: OK", now=t0)
        self.assertEqual(stepped["progress"], 20)
        self.assertEqual(stepped["next_step"], "Layer the bass")
        self.assertIn("Tools:", stepped["last_step"])
        parked = life.park_project(server.db, p2["id"], reason="The bulb can wait until tomorrow", now=t0)
        self.assertEqual(parked["status"], "parked")
        self.assertIn("tomorrow", parked["outcome"])
        p4 = life.create_project(server.db, "Make a short intro", "For Isaac's shift", "Write four bars", now=t0)
        self.assertTrue(p4 and p3["id"])
        with self.assertRaises(ValueError):
            life.resume_project(server.db, p2["id"], now=t0)
        done = life.finish_project(server.db, p1["id"], reason="It sounds warm enough to share", now=t0)
        self.assertEqual((done["status"], done["progress"]), ("done", 100))
        self.assertIn("share", done["outcome"])
        resumed = life.resume_project(server.db, p2["id"], now=t0)
        self.assertEqual(resumed["status"], "active")
        kinds = {x["kind"] for x in life.list_timeline(server.db, limit=50)}
        for k in ("project_start", "project_step", "project_park", "project_done", "project_resume"):
            self.assertIn(k, kinds)
        ctx = world_sim.build_world_context(server.db)
        self.assertIn("Make a short intro", ctx)
        self.assertIn("Read Boricua folklore", ctx)
        self.assertNotIn("HOW TO EARN SPARKS", ctx)
        self.assertNotIn("Dream Goal:", ctx)
        self.assertIn("Sparks=", ctx)
        mctx = memory_mind.build_mind_context(server.db, "projects", compact=True)
        self.assertIn("Make a short intro", mctx)
        st = autonomy.autonomy_status(server.db, dict(server.DEFAULT_SETTINGS), version="test")
        self.assertTrue(any(p["title"] == "Build a lo-fi track" for p in st["projects"]))
        snap = world_sim.get_world_snapshot(server.db)
        for key in ("projects", "live", "timeline"):
            self.assertIn(key, snap)
        mems = memory_mind.recall_relevant_memories(server.db, "lo-fi track", limit=8, bump_recall=False)
        self.assertTrue(any("lo-fi track" in m["content"] for m in mems))
        # A wake can park or finish a project with a real reason.
        o_park = autonomy._handle_wake_decision(server.db, {"intention": {"action": "park_project", "project_id": p4["id"],
                                                                   "why": "I need to rest before this one", "mood": "calm"}}, t0, self.settings)
        self.assertEqual(o_park["kind"], "park_project")
        self.assertEqual(life.get_project(server.db, p4["id"])["outcome"], "I need to rest before this one")
        o_fin = autonomy._handle_wake_decision(server.db, {"intention": {"action": "finish_project", "project_id": p3["id"],
                                                                  "why": "I learned the stories I wanted", "mood": "proud"}}, t0, self.settings)
        self.assertEqual(o_fin["kind"], "finish_project")
        got_p3 = life.get_project(server.db, p3["id"])
        self.assertEqual((got_p3["status"], got_p3["progress"]), ("done", 100))
        self.assertIn("stories", got_p3["outcome"])

    def test_v670_body_clock_live_state_and_restart_resume(self):
        import life, world_sim
        from datetime import datetime, timedelta
        t0 = datetime(2026, 12, 29, 10, 0, 0)
        p = life.create_project(server.db, "Learn a synth patch", "Curiosity", "Find a warm pad", now=t0)
        it = world_sim.start_intention(server.db, "Read about synth pads", "Project research", "read",
                                       duration_min=12, now=t0, project_id=p["id"])
        live0 = life.get_live_state(server.db, now=t0 + timedelta(minutes=6))
        a = live0["action"]
        self.assertEqual(a["id"], it["id"])
        self.assertEqual(a["started_at"], "2026-12-29 10:00:00")
        self.assertEqual((a["elapsed_sec"], a["progress_pct"], a["remaining_sec"]), (360, 50, 360))
        c0 = life.body_clock_tick(server.db, now=t0, sleeping=False)
        c1 = life.body_clock_tick(server.db, now=t0 + timedelta(minutes=8), sleeping=False)
        self.assertEqual(c1["steps"], 2)
        self.assertEqual(c1["cloud_calls"], 0)
        self.assertEqual(c1["needs"]["energy"], c0["needs"]["energy"] - 2)
        self.assertEqual(c1["needs"]["cafecito"], c0["needs"]["cafecito"] - 2)
        c2 = life.body_clock_tick(server.db, now=t0 + timedelta(minutes=9), sleeping=False)
        self.assertEqual(c2["mood"], "thoughtful")
        # No process memory: a restart reads the same real action start from the DB.
        live1 = life.get_live_state(server.db, now=t0 + timedelta(minutes=9))
        self.assertEqual(live1["action"]["id"], it["id"])
        self.assertEqual(live1["action"]["progress_min"], 9)
        self.assertEqual(live1["action"]["progress_pct"], 75)
        self.assertEqual(live1["action"]["started_at"], "2026-12-29 10:00:00")
        world_sim.sim_tick(server.db, now=t0 + timedelta(minutes=13), quiet=False)
        done = life.get_live_state(server.db, now=t0 + timedelta(minutes=13))
        self.assertIsNone(done["action"])
        self.assertEqual(life.get_project(server.db, p["id"])["progress"], 20)
        with server.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_calls").fetchone()[0], 0)
        with server.db() as c:
            before = dict(c.execute("SELECT room, activity FROM world_state WHERE id=1").fetchone())
        world_sim.sim_tick(server.db, now=t0 + timedelta(minutes=15), quiet=False)
        with server.db() as c:
            after = dict(c.execute("SELECT room, activity FROM world_state WHERE id=1").fetchone())
        self.assertEqual(after, before)

    def test_v670_wake_scene_split_worlds_projects_and_feed(self):
        import json as _j, life, world_sim, autonomy, memory_mind
        from datetime import datetime, timedelta
        from unittest import mock
        now0 = datetime.now()
        p = life.create_project(server.db, "Make a lo-fi track", "I said I would try it", "Pick a drum loop", now=now0)
        world_sim.start_intention(server.db, "Read the synth manual", "Research for the track", "read",
                                  duration_min=12, now=now0 - timedelta(minutes=3), project_id=p["id"])
        world_sim.push_event(server.db, "isaac", "Isaac left you a note: come see the balcony", 1)
        memory_mind.add_reflection(server.db, "journal_self", "I want to finish this track before the week ends.",
                                   mood="focused", takeaway="Track goal")
        schema = [{"type": "function", "function": {"name": "manage_lists", "description": "Manage lists",
                   "parameters": {"type": "object", "properties": {"action": {"type": "string"}}, "required": ["action"]}}}]

        def runner(name, args, settings):
            return {"name": name, "args": args, "ok": True, "data": {"items": ["beans"]}}

        prompts = []
        replies = [
            _j.dumps({"intention": {"action": "keep", "why": "Isaac's note can wait until this chapter ends", "mood": "calm"}}),
            _j.dumps({"tools": [{"name": "manage_lists", "args": {"action": "list"}}],
                      "intention": {"action": "step_project", "project_id": p["id"], "step": "Picked a drum loop",
                                    "next_step": "Layer the bass", "why": "The track needs a beat", "mood": "proud"}}),
            _j.dumps({"project": {"op": "step", "project_id": p["id"], "step": "Layered the bass",
                                  "next_step": "Record a take", "why": "It is coming together", "mood": "proud"}}),
        ]

        def fake_llm(prompt, settings, **kw):
            prompts.append(prompt)
            return replies[len(prompts) - 1], "mock"

        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
            o1 = autonomy.run_agent_turn(server.db, self.settings, trigger="event:isaac:note",
                                         tool_runner_fn=runner, tool_schemas_fn=lambda: schema)
            o2 = autonomy.run_agent_turn(server.db, self.settings, trigger="heartbeat_timer",
                                         tool_runner_fn=runner, tool_schemas_fn=lambda: schema)
            o3 = autonomy.run_agent_turn(server.db, self.settings, trigger="heartbeat_timer",
                                         tool_runner_fn=runner, tool_schemas_fn=lambda: schema)
        self.assertTrue(o1["ok"], o1)
        self.assertEqual(o1["kind"], "keep")
        pr = prompts[0]
        for needle in ("SCENE — You are Gracie Prime", "YOUR WORLD (yours, real, seen from your own eyes)",
                       "ISAAC'S WORLD (his real world", "Make a lo-fi track", "Pick a drum loop",
                       "Action in progress", "Isaac left you a note", "Your hands are yours", "manage_lists(action*)",
                       "Your journal (recent entries)", "Track goal"):
            self.assertIn(needle, pr)
        for banned in ("HOW TO EARN SPARKS", "Dream Goal", "hustle_craft"):
            self.assertNotIn(banned, pr)
        self.assertEqual(o2["kind"], "step_project")
        self.assertIn("manage_lists", o2["detail"])
        self.assertEqual(o3["kind"], "step_project")
        proj = life.get_project(server.db, p["id"])
        self.assertEqual(proj["progress"], 40)
        self.assertEqual(proj["next_step"], "Record a take")
        self.assertIn("Layered the bass", proj["last_step"])
        feed = autonomy.get_mind_feed(server.db, limit=5)
        self.assertEqual(feed[0]["kind"], "step_project")
        self.assertIn("Make a lo-fi track", feed[0]["needs"])
        self.assertTrue(feed[0]["why"])
        self.assertIn("Layered the bass", feed[0]["result"])
        self.assertEqual(feed[2]["kind"], "keep")
        self.assertIn("Isaac", feed[2]["saw"])
        with server.db() as c:
            mood = c.execute("SELECT mood FROM world_state WHERE id=1").fetchone()[0]
        self.assertEqual(mood, "proud")
        kinds = [x["kind"] for x in life.list_timeline(server.db, limit=30)]
        self.assertGreaterEqual(kinds.count("choice"), 3)
        self.assertGreaterEqual(kinds.count("project_step"), 2)
        mems = memory_mind.recall_relevant_memories(server.db, "lo-fi track", limit=8, bump_recall=False)
        self.assertTrue(any("Layered the bass" in m["content"] or "Picked a drum loop" in m["content"] for m in mems))

    def test_v670_rest_sleep_while_slept_and_reflex_zero_cloud(self):
        import life, world_sim, autonomy
        from datetime import datetime, timedelta
        from unittest import mock
        t0 = datetime(2026, 12, 29, 12, 0, 0)
        rest = world_sim.start_intention(server.db, "Rest on the balcony", "I am tired", "rest",
                                         room="balcony", duration_min=10, now=t0)
        self.assertEqual((rest["action"], rest["duration_min"]), ("rest", 10))
        life.body_clock_tick(server.db, now=t0, sleeping=False)
        c = life.body_clock_tick(server.db, now=t0 + timedelta(seconds=61), sleeping=False)
        self.assertEqual(c["mood"], "calm")
        live = life.get_live_state(server.db, now=t0 + timedelta(seconds=61))
        self.assertEqual(live["action"]["action"], "rest")
        self.assertEqual(live["mood"], "calm")
        r1 = life.reflex_tick(server.db, now=t0 + timedelta(seconds=70))
        self.assertEqual(r1["kind"], "rest_guard")
        self.assertEqual(r1["action_kept"], rest["id"])
        self.assertEqual(r1["cloud_calls"], 0)
        r2 = life.reflex_tick(server.db, now=t0 + timedelta(seconds=80))
        self.assertEqual(r2.get("skipped"), "too_soon")
        self.assertEqual(world_sim.active_intention(server.db)["id"], rest["id"])
        work = world_sim.start_intention(server.db, "Wire a tiny synth", "The old one crackles", "craft",
                                         target="Tiny Synth", duration_min=15, now=t0 + timedelta(minutes=1))
        r3 = life.reflex_tick(server.db, now=t0 + timedelta(minutes=2))
        self.assertIn(r3["kind"], ("stay_on_task", "stretch", "sip"))
        self.assertEqual(r3["action_kept"], work["id"])
        self.assertTrue(r3["thought"])
        self.assertEqual(world_sim.active_intention(server.db)["id"], work["id"])
        rkinds = [x["kind"] for x in life.list_timeline(server.db, limit=20) if x["actor"] == "reflex"]
        self.assertGreaterEqual(len(rkinds), 2)
        with server.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_calls").fetchone()[0], 0)
        # Sleep through the heartbeat: zero model calls, body clock keeps time, wake shows while-you-slept.
        with server.db() as c:
            world_sim._drop_active(c, "test reset", status="dropped")
        base = datetime(2026, 12, 29, 22, 0, 0)
        autonomy.set_next_wake(server.db, minutes=60, now=base)
        calls, while_notes = [], []
        fake_now = [base + timedelta(minutes=61)]

        def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", now=None, **kw):
            calls.append(trigger)
            while_notes.append(life.get_live_state(db_fn, now=fake_now[0])["while_slept"])
            autonomy.set_state(db_fn, "last_agent_turn_at", base.strftime("%Y-%m-%d %H:%M:%S"))
            return {"ok": True, "kind": "rest"}

        vitals = lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}
        with mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn), \
             mock.patch.object(autonomy, "run_proactive_checkin", return_value={"sent": False}), \
             mock.patch.object(autonomy, "run_dream_cycle", return_value={"ok": True}):
            tick_sleep = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vitals, now=base + timedelta(minutes=30))
            self.assertEqual(calls, [])
            self.assertTrue(tick_sleep["sleeping"])
            st_live = life.get_live_state(server.db, now=base + timedelta(minutes=30))
            self.assertTrue(st_live["sleeping"])
            self.assertEqual(st_live["body_clock"]["interval_sec"], 1)
            tick_wake = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vitals, now=base + timedelta(minutes=61))
            self.assertEqual(calls, ["chosen_time"])
            self.assertTrue(while_notes and while_notes[0].startswith("While you slept 31m:"), while_notes)
            self.assertIn("loft stayed quiet", while_notes[0])
            self.assertFalse(life.get_live_state(server.db)["sleeping"])
            # A real event wakes her from sleep; the note says what happened, including Isaac.
            autonomy.set_next_wake(server.db, minutes=60, now=base)
            tick_s2 = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vitals, now=base + timedelta(minutes=10))
            self.assertEqual(calls, ["chosen_time"])
            self.assertTrue(tick_s2["sleeping"])
            world_sim.push_event(server.db, "isaac", "Isaac tapped the window", 1, now=base + timedelta(minutes=11))
            fake_now[0] = base + timedelta(minutes=15)
            tick_s3 = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vitals, now=base + timedelta(minutes=15))
            self.assertTrue(calls[-1].startswith("event:isaac:"), calls)
            self.assertTrue(while_notes[-1].startswith("While you slept 5m:"), while_notes[-1])
            self.assertIn("Isaac tapped the window", while_notes[-1])
        with server.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM mind_calls").fetchone()[0], 0)

    def test_v670_reflection_reviews_projects_and_sparks_left_reasons(self):
        import json as _j, life, world_sim, autonomy
        from datetime import datetime
        from unittest import mock
        t0 = datetime(2026, 12, 29, 9, 0, 0)
        p = life.create_project(server.db, "Make a lo-fi loop", "I said I would try it", "Pick a beat", now=t0)
        with server.db() as c:
            c.execute("INSERT INTO conversations(title) VALUES('t')")
            c.execute("INSERT INTO messages(conversation_id, role, content) VALUES(1,'user','hi') ")
        payload = _j.dumps({"diary": "A good day.", "goal": "Keep going", "mood": "warm",
                            "takeaway": "Small steps count", "new_memories": [], "open_loops": [],
                            "project_updates": [{"id": p["id"], "progress": 70, "next_step": "Record a take",
                                                 "status": "active", "note": "Reviewed after a small step"}]})
        with mock.patch.object(autonomy, "call_autonomy_llm", return_value=(payload, "mock")) as llm:
            dr = autonomy.run_dream_cycle(server.db, {})
        self.assertTrue(dr.get("ok"))
        self.assertIn("Make a lo-fi loop", llm.call_args[0][0])
        proj = life.get_project(server.db, p["id"])
        self.assertEqual(proj["progress"], 70)
        self.assertEqual(proj["next_step"], "Record a take")
        self.assertTrue(any(x["kind"] == "reflection" for x in life.list_timeline(server.db, limit=20)))
        # Free time no longer offers hustle craft or Sparks as a reason.
        prompts = []

        def fake_llm(prompt, settings, **kw):
            prompts.append(prompt)
            return _j.dumps({"activity": "rest"}), "mock"

        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
            ft = autonomy.run_free_time_session(server.db, self.settings)
        self.assertEqual(ft["activity"], "rest")
        self.assertNotIn("hustle_craft", prompts[0])
        self.assertNotIn("Sparks toward", prompts[0])
        self.assertNotIn("hustle_craft", _src(ROOT, "autonomy.py"))
        self.assertNotIn("HOW TO EARN SPARKS", _src(ROOT, "world_sim.py"))

    def test_v670_http_ui_docs_and_body_clock_wiring(self):
        import json as _j, threading, urllib.request, life, world_sim, autonomy
        from http.server import ThreadingHTTPServer
        from datetime import datetime, timedelta
        now0 = datetime.now()
        life.create_project(server.db, "Build a lo-fi track", "I said I would try it", "Pick a drum loop", now=now0)
        world_sim.start_intention(server.db, "Read about synths", "Research", "read", duration_min=12,
                                  now=now0 - timedelta(minutes=2))
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(base + "/api/world", timeout=5) as resp:
                wd = _j.loads(resp.read().decode())
            for key in ("projects", "timeline", "live"):
                self.assertIn(key, wd)
            self.assertTrue(wd["live"]["body_clock"]["zero_model_calls"])
            self.assertEqual(wd["live"]["action"]["progress_min"], 2)
            with urllib.request.urlopen(base + "/api/autonomy", timeout=5) as resp:
                st = _j.loads(resp.read().decode())
            for key in ("projects", "live_state", "timeline"):
                self.assertIn(key, st)
            self.assertEqual(st["live_state"]["action"]["action"], "read")
        finally:
            srv.shutdown()
            srv.server_close()
        js = _src(ROOT, "static", "app.js")
        for needle in ("Her projects", "mind-feed-projects", "_wProjHtml", "live_state"):
            self.assertIn(needle, js)
        self.assertIn("start_body_clock", _src(ROOT, "mind_daemon.py"))
        self.assertIn("start_body_clock", _src(ROOT, "autonomy.py"))
        self.assertTrue(hasattr(autonomy, "start_body_clock"))
        doc = _src(ROOT, "docs", "autonomy-design.md")
        self.assertIn("Step 3: Standing wants and a continuous life", doc)
        self.assertIn("built in v6.7.0", doc)
        self.assertRegex(server.VERSION, r"^\d+\.\d+\.\d+$")

    def test_v671_chat_shares_live_loft_and_isaac_can_move_and_use_items(self):
        import life, world_sim, memory_mind
        from datetime import datetime, timedelta
        now0 = datetime.now()
        p = life.create_project(server.db, "Build a lo-fi track", "I said I would try it", "Pick a drum loop", now=now0)
        world_sim.start_intention(server.db, "Read about synths", "Research for the track", "read",
                                  duration_min=12, now=now0 - timedelta(minutes=3), project_id=p["id"])
        # Local compact chat still knows where Gracie is and what she is doing.
        mctx = memory_mind.build_mind_context(server.db, "what are you up to?", compact=True)
        self.assertIn("LIVE LOFT RIGHT NOW", mctx)
        self.assertIn("same life and same you", mctx)
        self.assertIn("Read about synths", mctx)
        self.assertIn("Build a lo-fi track", mctx)
        self.assertIn("Isaac is NOT in the loft right now", mctx)
        self.assertNotIn("Isaac IS in the loft", mctx)
        self.assertIn("one Gracie, not a separate chat instance", world_sim.build_world_context(server.db))
        # Isaac enters; his avatar state is saved and chat sees him in the loft.
        res, code = world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        self.assertEqual(code, 200)
        st = res["state"]
        self.assertTrue(st["isaac_present"])
        self.assertIn(st["isaac_room"], world_sim.ROOMS)
        lctx = world_sim.build_chat_loft_context(server.db)
        self.assertIn("Isaac IS in the loft with you right now", lctx)
        self.assertIn("avatar is visible", lctx)
        world_sim.note_chat(server.db, "hey")
        with server.db() as c:
            th = c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0]
        self.assertIn("Talking with Isaac right here", th)
        # Isaac can walk on the loft floor, and Gracie stays where she is by default.
        room_before_move, tx_before_move, ty_before_move = st["room"], st["target_x"], st["target_y"]
        res2, code2 = world_sim.interact(server.db, "move_to", {"x": 22, "y": 62}, actor="isaac")
        self.assertEqual(code2, 200)
        # y=62 is on the Synth wall rows, so the tap snaps to the first floor row (tile 13).
        self.assertEqual((res2["state"]["isaac_x"], res2["state"]["isaac_y"], res2["state"]["isaac_room"]), (22.0, 71.1, "synth"))
        self.assertEqual((res2["state"]["room"], res2["state"]["target_x"], res2["state"]["target_y"]),
                         (room_before_move, tx_before_move, ty_before_move))
        # Tapping an item while Isaac is in the loft uses it as Isaac and moves his avatar beside it.
        with server.db() as c:
            c.execute("INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("Desk Lamp", "desk", "💡", "Test lamp", "gift", 50, 40, "decor", "idle", ""))
            iid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        res3, code3 = world_sim.interact(server.db, "use_appliance", {"id": iid}, actor="isaac")
        self.assertEqual(code3, 200)
        self.assertEqual(res3["state"]["isaac_room"], "desk")
        self.assertAlmostEqual(res3["state"]["isaac_x"], 55.0, places=1)
        self.assertAlmostEqual(res3["state"]["isaac_y"], 42.0, places=1)
        with server.db() as c:
            self.assertEqual(c.execute("SELECT state FROM world_items WHERE id=?", (iid,)).fetchone()[0], "on")
        # Chat mood flows into the same Loft mood and timeline.
        with server.db() as c:
            c.execute("INSERT INTO conversations(title, mode) VALUES('shared','gabriel')")
            cid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        mst = server.update_conv_mood(cid, "proud", 2, "finished a project")
        self.assertEqual(life.get_live_state(server.db)["mood"], mst["mood"])
        # Leaving the loft makes chat aware he is gone, not standing in front of her.
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        self.assertIn("Isaac is NOT in the loft right now", world_sim.build_chat_loft_context(server.db))
        world_sim.note_chat(server.db, "bye")
        with server.db() as c:
            self.assertIn("terminal", c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0])
        # UI hooks: visible avatar chip, bigger tap target, touch fallback, item use as Isaac.
        js = _src(ROOT, "static", "app.js")
        for needle in ("worldPresenceChip", "Drag to pan", "wTapArrange", "pointerup", "Isaac · you", "use_appliance", "wArrangeBtn"):
            self.assertIn(needle, js)
        self.assertIn("worldPresenceChip", _src(ROOT, "static", "index.html"))
        self.assertIn("loft-stage-chip", _src(ROOT, "static", "app.css"))

    def test_v672_loft_actions_trigger_optional_reactions(self):
        import world_sim, autonomy, memory_mind, life
        from datetime import datetime, timedelta
        from unittest import mock
        # Taps outside the loft are blocked: no walking, no cue, no change to Gracie.
        out_res, out_code = world_sim.interact(server.db, "move_to", {"x": 22, "y": 62}, actor="isaac")
        self.assertEqual(out_code, 403)
        self.assertFalse(out_res["ok"])
        self.assertEqual(world_sim.pending_cues(server.db), [])
        with server.db() as c:
            prev_thought = c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0]
        # Enter, walk to a room, brew coffee, and turn on the TV: every Isaac action queues a cue.
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        world_sim.interact(server.db, "move_to", {"x": 78, "y": 36}, actor="isaac")
        world_sim.interact(server.db, "brew_cafecito", {}, actor="isaac")
        world_sim.interact(server.db, "use_device", {"device": "tv"}, actor="isaac")
        cues = world_sim.pending_cues(server.db, limit=10)
        self.assertEqual(len(cues), 4)
        cues_txt = " | ".join(c["cue"] for c in cues)
        for needle in ("walked into your loft", "walked over to Cafecito Kitchenette", "brewed a fresh cafecito", "CRT TV"):
            self.assertIn(needle, cues_txt)
        with server.db() as c:
            self.assertEqual(c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0], prev_thought)
        # Her living model decides what to say; the prompt carries the live scene and the cues.
        prompts = []

        def fake_llm(prompt, settings, **kw):
            prompts.append(prompt)
            return ('{"say": "Fresh cafecito? You spoil me ☕"}', "mock")

        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
            out = autonomy.run_loft_reaction(server.db, {}, cues=cues)
        self.assertTrue(out["ok"], out)
        self.assertTrue(out["reacted"])
        self.assertEqual(out["say"], "Fresh cafecito? You spoil me ☕")
        prompt = prompts[0]
        for needle in ("LOFT REACTION", "brewed a fresh cafecito", "CRT TV", "choose to say nothing at all",
                       "Isaac is in the loft with you right now", "Right now you are in Chill Lounge"):
            self.assertIn(needle, prompt)
        with server.db() as c:
            th2 = c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0]
            lr = c.execute("SELECT * FROM world_log WHERE actor='gracie' AND action='loft_reaction' ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(th2, out["say"])
        self.assertEqual(lr["detail"], out["say"])
        self.assertEqual(world_sim.pending_cues(server.db), [])
        feed = autonomy.get_mind_feed(server.db, limit=1)
        self.assertEqual(feed[0]["kind"], "loft_reaction")
        self.assertIn("reacted in the loft", feed[0]["choice"])
        # Chat knows her latest Loft bubble line.
        mctx = memory_mind.build_mind_context(server.db, "what did you just say?", compact=True)
        self.assertIn("current loft speech bubble says", mctx)
        self.assertIn(out["say"], mctx)
        # A reflex thought must not cover a fresh reaction right away.
        rf = life.reflex_tick(server.db, now=datetime.now() + timedelta(seconds=5))
        self.assertEqual(rf["thought"], out["say"])
        with server.db() as c:
            self.assertEqual(c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0], out["say"])
        # Silence is a real choice: no bubble change and the cue is marked quiet.
        world_sim.interact(server.db, "cycle_lighting", {"lighting": "midnight"}, actor="isaac")
        with mock.patch.object(autonomy, "call_autonomy_llm", return_value=('{"say": ""}', "mock")):
            out2 = autonomy.run_loft_reaction(server.db, {})
        self.assertTrue(out2["ok"])
        self.assertFalse(out2["reacted"])
        self.assertTrue(out2["silent"])
        self.assertEqual(out2["reason"], "stayed_quiet")
        with server.db() as c:
            self.assertEqual(c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0], th2)
            last = c.execute("SELECT * FROM loft_cues ORDER BY id DESC LIMIT 1").fetchone()
            self.assertTrue(last["done_at"])
            self.assertEqual(last["outcome"], "quiet")
        self.assertEqual(autonomy.get_mind_feed(server.db, limit=1)[0]["choice"], "stayed quiet")
        # While she sleeps, cues are dropped quietly: no model call, no bubble change.
        world_sim.interact(server.db, "toggle_music", {}, actor="isaac")
        with server.db() as c:
            c.execute("UPDATE world_state SET sleeping=1 WHERE id=1")
        with mock.patch.object(autonomy, "call_autonomy_llm") as llm:
            out3 = autonomy.run_loft_reaction(server.db, {})
        self.assertEqual(out3["reason"], "asleep")
        self.assertFalse(llm.called)
        with server.db() as c:
            c.execute("UPDATE world_state SET sleeping=0 WHERE id=1")
            self.assertEqual(c.execute("SELECT thought FROM world_state WHERE id=1").fetchone()[0], th2)
        # Paused mode also leaves her quiet.
        world_sim.interact(server.db, "cycle_lighting", {"lighting": "cozy"}, actor="isaac")
        with mock.patch.object(autonomy, "call_autonomy_llm") as llm:
            out4 = autonomy.run_loft_reaction(server.db, {"autonomy_mode": "paused"})
        self.assertEqual(out4["reason"], "paused")
        self.assertFalse(llm.called)
        # Leaving the loft is a cue too, and a model failure never leaves a stuck cue.
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        cues_leave = world_sim.pending_cues(server.db)
        self.assertTrue(any("left the loft" in c["cue"] for c in cues_leave))
        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=RuntimeError("offline")):
            out5 = autonomy.run_loft_reaction(server.db, {})
        self.assertFalse(out5["ok"])
        self.assertEqual(out5["reason"], "model_unavailable")
        self.assertEqual(world_sim.pending_cues(server.db), [])
        # UI hooks: wider multi-line bubble text, quick re-poll for her reaction, and the server trigger.
        js = _src(ROOT, "static", "app.js")
        for needle in ("thLines", "setTimeout(fetchWorld, 1800)"):
            self.assertIn(needle, js)
        srv = _src(ROOT, "server.py")
        self.assertIn("schedule_loft_reaction(db, get_settings, api_key_fn=turbo_key)", srv)

    def test_v673_gracie_chooses_whether_to_follow_isaac(self):
        import world_sim, autonomy, memory_mind
        from datetime import datetime, timedelta
        from unittest import mock
        # Gracie relaxes on the couch while Isaac enters the loft.
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        world_sim.finish_cues(server.db, [c["id"] for c in world_sim.pending_cues(server.db, limit=20)], "test")
        with server.db() as c:
            c.execute("UPDATE world_state SET room='couch', target_x=54, target_y=74, isaac_room='couch', isaac_x=60, "
                      "isaac_y=74, activity='Relaxing on the couch', thought='Cozy on the couch 💜' WHERE id=1")
        # Isaac walks to another room. Gracie stays put on her own.
        res, code = world_sim.interact(server.db, "move_to", {"x": 22, "y": 62}, actor="isaac")
        self.assertEqual(code, 200)
        s = res["state"]
        # y=62 lands on the Synth wall rows, so the tap snaps down to the first free floor row (tile 13).
        self.assertEqual((s["isaac_x"], s["isaac_y"], s["isaac_room"]), (22.0, 71.1, "synth"))
        self.assertEqual((s["room"], s["target_x"], s["target_y"], s["activity"], s["thought"]),
                         ("couch", 54.0, 74.0, "Relaxing on the couch", "Cozy on the couch 💜"))
        cues = world_sim.pending_cues(server.db)
        self.assertEqual(len(cues), 1)
        self.assertIn("Isaac walked over to Synth & Vinyl Corner.", cues[0]["cue"])
        # Chat sees Isaac in a different room, not standing in front of her.
        wctx = world_sim.build_world_context(server.db)
        self.assertIn("ISAAC IS IN THE LOFT", wctx)
        self.assertIn("Synth & Vinyl Corner, in a different room from you (Chill Lounge)", wctx)
        self.assertNotIn("HANGOUT ACTIVE: Isaac is physically right here hanging out with you in Synth", wctx)
        mctx = memory_mind.build_mind_context(server.db, "where is Isaac?", compact=True)
        self.assertIn("over at Synth & Vinyl Corner", mctx)
        # She is free to stay put. Her model says no to following.
        prompts = []

        def fake_stay(prompt, settings, **kw):
            prompts.append(prompt)
            return ('{"say": "I am comfy here, have fun 💜", "follow": false}', "mock")

        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_stay):
            out = autonomy.run_loft_reaction(server.db, {})
        self.assertTrue(out["ok"], out)
        self.assertFalse(out["followed"])
        self.assertEqual(out["say"], "I am comfy here, have fun 💜")
        self.assertEqual(out["reason"], "reacted")
        self.assertIn("You can stay where you are, or come along if you want to", prompts[0])
        self.assertIn('"follow": true|false', prompts[0])
        with server.db() as c:
            st = dict(c.execute("SELECT room, target_x, target_y, activity, thought FROM world_state WHERE id=1").fetchone())
        self.assertEqual((st["room"], st["target_x"], st["target_y"], st["activity"], st["thought"]),
                         ("couch", 54.0, 74.0, "Relaxing on the couch", "I am comfy here, have fun 💜"))
        self.assertIn("reacted in the loft", autonomy.get_mind_feed(server.db, limit=1)[0]["choice"])
        # Next time she chooses to come along, even without saying a word.
        world_sim.interact(server.db, "move_to", {"x": 30, "y": 50}, actor="isaac")
        with mock.patch.object(autonomy, "call_autonomy_llm", return_value=('{"say": "", "follow": true}', "mock")):
            out2 = autonomy.run_loft_reaction(server.db, {})
        self.assertTrue(out2["ok"], out2)
        self.assertTrue(out2["followed"])
        self.assertFalse(out2["reacted"])
        self.assertTrue(out2["silent"])
        self.assertEqual(out2["reason"], "followed_quietly")
        self.assertEqual(out2["follow_room"], "Terminal & Workbench")
        with server.db() as c:
            st2 = dict(c.execute("SELECT room, target_x, target_y, activity, thought, isaac_x, isaac_y FROM world_state WHERE id=1").fetchone())
            fl = c.execute("SELECT * FROM world_log WHERE actor='gracie' AND action='follow_isaac' ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(st2["room"], "desk")
        self.assertAlmostEqual(st2["target_x"], round(st2["isaac_x"] - 8.5, 1), delta=0.2)
        self.assertEqual(st2["target_y"], st2["isaac_y"])
        self.assertIn("Hanging out at Terminal & Workbench with Isaac", st2["activity"])
        self.assertEqual(st2["thought"], "I am comfy here, have fun 💜")
        self.assertIn("Followed Isaac to Terminal & Workbench", fl["detail"])
        self.assertIn("came along quietly", autonomy.get_mind_feed(server.db, limit=1)[0]["choice"])
        # If she is busy with a real action, she stays with her task even if the model asks to follow.
        t0 = datetime.now() - timedelta(minutes=2)
        world_sim.start_intention(server.db, "Read a chapter", "Curiosity", "read", duration_min=12, now=t0)
        world_sim.interact(server.db, "move_to", {"x": 78, "y": 36}, actor="isaac")
        busy_prompts = []

        def fake_busy(prompt, settings, **kw):
            busy_prompts.append(prompt)
            return ('{"say": "Busy reading, amor", "follow": true}', "mock")

        with server.db() as c:
            before_room = c.execute("SELECT room FROM world_state WHERE id=1").fetchone()[0]
        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_busy):
            out3 = autonomy.run_loft_reaction(server.db, {})
        self.assertTrue(out3["ok"], out3)
        self.assertFalse(out3["followed"])
        self.assertIn("staying where you are for now while you finish", busy_prompts[0])
        with server.db() as c:
            self.assertEqual(c.execute("SELECT room FROM world_state WHERE id=1").fetchone()[0], before_room)

    def test_v674_furniture_items_have_real_uses(self):
        import world_sim, life
        from datetime import datetime, timedelta
        snap = world_sim.get_world_snapshot(server.db)
        bykey = {it["sprite_key"]: it for it in snap["items"]}
        for sk in ("desk_terminal", "lounge_couch", "loft_bed", "crt_tv", "turntable", "espresso_machine", "neon_lamp"):
            self.assertIn(sk, bykey)
        self.assertEqual((bykey["desk_terminal"]["function"], bykey["desk_terminal"]["function_label"]), ("terminal", "Use terminal"))
        self.assertEqual((bykey["lounge_couch"]["function"], bykey["lounge_couch"]["function_label"]), ("sit", "Sit & relax"))
        self.assertEqual((bykey["loft_bed"]["function"], bykey["loft_bed"]["function_label"]), ("bed", "Lie down & rest"))
        self.assertTrue(all(it["used_by"] == "" for it in snap["items"]))
        # Every catalog and workshop item maps to a real use type.
        for grp in (world_sim.LOFT_CATALOG, world_sim.CRAFT_RECIPES):
            for v in grp.values():
                self.assertIn(v["sprite_key"], world_sim.ITEM_KIND_BY_KEY)
                self.assertIn(world_sim.item_function(v), world_sim.ITEM_KINDS)
        # Gracie's work intention really occupies the terminal, sets the app, and sits her there.
        t0 = datetime(2026, 12, 29, 12, 0, 0)
        world_sim.start_intention(server.db, "Patch the synth UI", "Fix a bug", "work", duration_min=10, now=t0)
        s = world_sim.get_world_snapshot(server.db)
        self.assertEqual((s["state"]["gracie_item_id"], s["state"]["gracie_pose"]), (bykey["desk_terminal"]["id"], "sit"))
        self.assertEqual((s["state"]["target_x"], s["state"]["target_y"]), (20.0, 42.8))
        self.assertIn("BlackPi2 Core", s["state"]["activity"])
        self.assertEqual([it["used_by"] for it in s["items"] if it["sprite_key"] == "desk_terminal"][0], "gracie")
        s2, code = world_sim.interact(server.db, "use_device", {"device": "computer", "value": "Synth Patch IDE"}, actor="gracie")
        self.assertEqual(code, 200)
        term = [it for it in s2["items"] if it["sprite_key"] == "desk_terminal"][0]
        self.assertEqual((s2["state"]["computer_app"], s2["state"]["gracie_item_id"], s2["state"]["gracie_pose"]), ("Synth Patch IDE", bykey["desk_terminal"]["id"], "sit"))
        self.assertEqual((term["state"], term["used_by"]), ("active", "gracie"))
        self.assertIn("BlackPi2 Core: Synth Patch IDE", s2["state"]["activity"])
        # Finishing the intention stands her back up.
        world_sim.start_intention(server.db, "Patch the synth UI", "Fix a bug", "work", duration_min=10, now=t0)
        world_sim.sim_tick(server.db, now=t0 + timedelta(minutes=11))
        s3 = world_sim.get_world_snapshot(server.db)
        self.assertEqual((s3["state"]["gracie_item_id"], s3["state"]["gracie_pose"]), (0, ""))
        self.assertIn("Just finished", s3["state"]["activity"])
        # Isaac enters and uses real items. His taps never move, pose, or rewrite Gracie.
        gkeys = ("room", "target_x", "target_y", "activity", "thought", "energy", "vibe",
                 "curiosity", "cafecito", "gracie_item_id", "gracie_pose")
        g_before = {k: s3["state"][k] for k in gkeys}
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        r1, c1 = world_sim.interact(server.db, "use_appliance", {"id": bykey["lounge_couch"]["id"]}, actor="isaac")
        self.assertEqual(c1, 200)
        st = r1["state"]
        self.assertEqual((st["isaac_item_id"], st["isaac_pose"]), (bykey["lounge_couch"]["id"], "sit"))
        self.assertEqual({k: st[k] for k in gkeys}, g_before)
        self.assertEqual([it["used_by"] for it in r1["items"] if it["sprite_key"] == "lounge_couch"][0], "isaac")
        r2, c2 = world_sim.interact(server.db, "use_appliance", {"id": bykey["crt_tv"]["id"]}, actor="isaac")
        self.assertEqual(c2, 200)
        st2 = r2["state"]
        self.assertEqual((st2["tv_on"], st2["isaac_item_id"], st2["isaac_pose"]), (1, bykey["lounge_couch"]["id"], "sit"))
        self.assertEqual({k: st2[k] for k in gkeys}, g_before)
        tvrec = [it for it in r2["items"] if it["sprite_key"] == "crt_tv"][0]
        self.assertEqual(tvrec["state"], "on")
        self.assertIn("Vintage CRT TV", world_sim.pending_cues(server.db)[-1]["cue"])
        r3, c3 = world_sim.interact(server.db, "use_appliance", {"id": bykey["loft_bed"]["id"]}, actor="isaac")
        self.assertEqual(c3, 200)
        self.assertEqual((r3["state"]["isaac_item_id"], r3["state"]["isaac_pose"]), (bykey["loft_bed"]["id"], "lie"))
        self.assertEqual({k: r3["state"][k] for k in gkeys}, g_before)
        r4, c4 = world_sim.interact(server.db, "use_appliance", {"id": bykey["desk_terminal"]["id"], "value": "Synth Patch IDE"}, actor="isaac")
        self.assertEqual(c4, 200)
        self.assertEqual((r4["state"]["isaac_item_id"], r4["state"]["isaac_pose"], r4["state"]["computer_app"]),
                         (bykey["desk_terminal"]["id"], "sit", "Synth Patch IDE"))
        self.assertEqual({k: r4["state"][k] for k in gkeys}, g_before)
        self.assertIn("Isaac opened Synth Patch IDE on the BlackPi2 Core.", world_sim.pending_cues(server.db)[-1]["cue"])
        # Leaving the loft clears his seat and still leaves Gracie untouched.
        r5, _ = world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        self.assertEqual((r5["state"]["isaac_item_id"], r5["state"]["isaac_pose"]), (0, ""))
        self.assertEqual({k: r5["state"][k] for k in gkeys}, g_before)
        # Reading sits on the couch; sleep lies on the bed; waking gets her up.
        world_sim.start_intention(server.db, "Read a chapter", "", "read", duration_min=12, now=t0)
        sr = world_sim.get_world_snapshot(server.db)
        self.assertEqual((sr["state"]["gracie_item_id"], sr["state"]["gracie_pose"]), (bykey["lounge_couch"]["id"], "sit"))
        self.assertIn("on Lounge Couch", sr["state"]["activity"])
        life.begin_sleep(server.db)
        self.assertTrue(life.begin_sleep(server.db)["already"])
        ss = world_sim.get_world_snapshot(server.db)
        self.assertEqual((ss["state"]["gracie_item_id"], ss["state"]["gracie_pose"]), (bykey["loft_bed"]["id"], "lie"))
        self.assertIn("Sleeping on Cozy Loft Bed", ss["state"]["activity"])
        life.end_sleep(server.db)
        with server.db() as c:
            self.assertEqual([r[0] for r in c.execute(
                "SELECT kind FROM life_sleep_log WHERE kind IN ('sleep','wake') ORDER BY id").fetchall()], ["sleep", "wake"])
        sw = world_sim.get_world_snapshot(server.db)
        self.assertEqual((sw["state"]["gracie_item_id"], sw["state"]["gracie_pose"]), (0, ""))
        # TV hangout puts both on the real couch.
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        rh, _ = world_sim.interact(server.db, "hangout", {"activity": "tv"}, actor="isaac")
        self.assertEqual((rh["state"]["gracie_item_id"], rh["state"]["isaac_item_id"], rh["state"]["gracie_pose"], rh["state"]["isaac_pose"], rh["state"]["tv_on"]),
                         (bykey["lounge_couch"]["id"], bykey["lounge_couch"]["id"], "sit", "sit", 1))
        self.assertEqual([it["used_by"] for it in rh["items"] if it["sprite_key"] == "lounge_couch"][0], "both")
        # Chat context knows item uses and who is using what.
        ctx = world_sim.build_world_context(server.db)
        couch_it = bykey["lounge_couch"]
        self.assertIn(f"Lounge Couch (Chill Lounge, tile {couch_it['gx']},{couch_it['gy']}, 2x1 tiles; Sit & relax; Gracie is using it)", ctx)
        self.assertIn("Furniture is real", ctx)
        # UI hooks: use button, function chip, occupant state, pose rendering.
        js = _src(ROOT, "static", "app.js")
        css = _src(ROOT, "static", "app.css")
        for needle in ("w-use-item", "function_label", "loft-item-used", "gracie_pose", "isaac_pose", "used_by"):
            self.assertIn(needle, js)
        for needle in (".loft-item-use", ".loft-item-used", ".loft-item-fn"):
            self.assertIn(needle, css)


    def test_v677_loft_taps_keep_gracie_free(self):
        import world_sim
        snap0 = world_sim.get_world_snapshot(server.db)
        bykey = {it["sprite_key"]: it for it in snap0["items"]}
        gkeys = ("room", "target_x", "target_y", "activity", "thought", "energy", "vibe",
                 "curiosity", "cafecito", "gracie_item_id", "gracie_pose")
        def gstate():
            s = world_sim.get_world_snapshot(server.db)["state"]
            return {k: s[k] for k in gkeys}
        g0 = gstate()
        # Outside the loft: taps cannot move her, use her stuff, or poke her.
        for act, payload in (("move_to", {"x": 22, "y": 38}),
                             ("use_appliance", {"id": bykey["lounge_couch"]["id"]}),
                             ("tap_gracie", {})):
            res, code = world_sim.interact(server.db, act, payload, actor="isaac")
            self.assertEqual(code, 403, (act, res))
            self.assertFalse(res["ok"])
        self.assertEqual(gstate(), g0)
        # Come over. Gracie keeps her own room, activity, thought, needs, and pose.
        entered, code = world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        self.assertEqual(code, 200)
        self.assertEqual(entered["state"]["isaac_present"], 1)
        self.assertEqual(gstate(), g0)
        # Inside: tapping the couch seats Isaac only. Gracie stays free.
        r1, c1 = world_sim.interact(server.db, "use_appliance", {"id": bykey["lounge_couch"]["id"]}, actor="isaac")
        self.assertEqual(c1, 200)
        self.assertEqual((r1["state"]["isaac_item_id"], r1["state"]["isaac_pose"]),
                         (bykey["lounge_couch"]["id"], "sit"))
        self.assertEqual([it["used_by"] for it in r1["items"] if it["sprite_key"] == "lounge_couch"][0], "isaac")
        self.assertEqual(gstate(), g0)
        # Floor taps move Isaac only. Loft controls change things, never Gracie.
        r2, c2 = world_sim.interact(server.db, "move_to", {"x": 22, "y": 76}, actor="isaac")
        self.assertEqual(c2, 200)
        self.assertEqual((r2["state"]["isaac_room"], r2["state"]["isaac_x"], r2["state"]["isaac_y"]), ("synth", 22.0, 76.0))
        self.assertEqual(gstate(), g0)
        for act, payload in (("brew_cafecito", {}), ("use_device", {"device": "tv"}),
                             ("toggle_music", {}), ("cycle_lighting", {"lighting": "midnight"})):
            r, code = world_sim.interact(server.db, act, payload, actor="isaac")
            self.assertEqual(code, 200, (act, r))
            self.assertEqual(gstate(), g0, act)
        # Shared hangout still works when Isaac starts it inside the loft.
        rh, ch = world_sim.interact(server.db, "hangout", {"activity": "tv"}, actor="isaac")
        self.assertEqual(ch, 200)
        self.assertEqual((rh["state"]["gracie_item_id"], rh["state"]["isaac_item_id"],
                          rh["state"]["gracie_pose"], rh["state"]["isaac_pose"]),
                         (bykey["lounge_couch"]["id"], bykey["lounge_couch"]["id"], "sit", "sit"))
        gh = gstate()
        rleave, cl = world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        self.assertEqual(cl, 200)
        self.assertEqual(rleave["state"]["isaac_present"], 0)
        self.assertEqual(gstate(), gh)
        # Frontend: taps and controls are locked outside; no tap controls Gracie.
        js = _src(ROOT, "static", "app.js")
        html = _src(ROOT, "static", "index.html")
        css = _src(ROOT, "static", "app.css")
        self.assertNotIn("tap_gracie", js)
        self.assertIn('if (!st.isaac_present) {', js)
        self.assertIn('if (action !== "visit_toggle" && !(stNow && stNow.isaac_present)) {', js)
        self.assertIn("Tap an item for actions. Tap the floor to walk.", js)
        self.assertIn("Gracie is doing her own thing", js + html)
        self.assertIn("loft-locked", js + html + css)
        self.assertIn('toast("Gracie is doing her own thing 💜")', js)


class TestSelfUpdate(unittest.TestCase):
    def test_v675_updates_run_without_the_terminal(self):
        import json, time
        import self_update
        from unittest import mock
        srv = _src(ROOT, "server.py")
        upd = _src(ROOT, "scripts", "gracie-update.sh")
        js = _src(ROOT, "static", "app.js")
        html = _src(ROOT, "static", "index.html")
        for needle in ("self_update.start_auto_update", "_reexec_self_for_update", '"/api/update"', '"/api/update/run"'):
            self.assertIn(needle, srv)
        for needle in ("GRACIE_SELF_RESTART", "exit 10", "asking running server to restart",
                       "stale app restart handed", "GRACIE_UPDATE_QUIET"):
            self.assertIn(needle, upd)
        for needle in ("Gracie Updates", "updateCard", "updateNowBtn", "/api/update/run"):
            self.assertIn(needle, js + html)
        # The update mode is decided from repo state, timer state, and service environment.
        clean = {"is_git": True, "branch": "main", "dirty": False}
        sd = {"INVOCATION_ID": "test", "GRACIE_BRANCH": "main"}
        self.assertEqual(self_update.auto_decision({"is_git": False}, {}, env=sd)[0], "off")
        self.assertEqual(self_update.auto_decision({"is_git": True, "branch": "dev", "dirty": False}, {}, env=sd)[0], "paused")
        self.assertEqual(self_update.auto_decision({"is_git": True, "branch": "main", "dirty": True}, {}, env=sd)[0], "paused")
        self.assertEqual(self_update.auto_decision(clean, {"active": True}, env=sd)[0], "timer")
        self.assertEqual(self_update.auto_decision(clean, {"active": False}, env=sd)[0], "built-in")
        self.assertEqual(self_update.auto_decision(clean, {"active": False}, env={"GRACIE_BRANCH": "main"})[0], "paused")
        self.assertEqual(self_update.auto_decision(clean, {"active": False}, env=dict(sd, GRACIE_AUTO_UPDATE="0"))[0], "paused")
        dirty = {"is_git": True, "branch": "main", "commit": "abc", "dirty": True}
        with mock.patch.object(self_update, "repo_info", return_value=dirty), \
             mock.patch.object(self_update, "timer_status", return_value={"loaded": False, "active": False, "service_result": ""}):
            st = self_update.get_status(ROOT, server.VERSION)
            self.assertEqual((st["ok"], st["mode"], st["can_run"]), (True, "paused", False))
            ok, msg, code = self_update.trigger_update(ROOT, server.VERSION, lambda: None)
            self.assertEqual((ok, code), (False, 409))
            self.assertIn("uncommitted", msg)
        # A script exit 10 makes the updater call the re-exec callback and save its last result.
        self.assertIn("GRACIE_UPDATE_MANUAL", _src(ROOT, "self_update.py"))
        with tempfile.TemporaryDirectory() as td:
            fake = os.path.join(td, "fake-update.sh")
            manual_file = os.path.join(td, "manual.txt")
            with open(fake, "w", encoding="utf-8") as f:
                f.write('#!/usr/bin/env bash\nprintf "%s" "${GRACIE_UPDATE_MANUAL:-}" > "$GRACIE_TEST_MANUAL_FILE"\n'
                        'echo "[gracie-update] update prepared; asking running server to restart into v9.9.9"\nexit 10\n')
            status_file = os.path.join(td, "status.json")
            restarted = []
            okinfo = {"is_git": True, "branch": "main", "commit": "abc", "dirty": False}
            try:
                with mock.patch.object(self_update, "repo_info", return_value=okinfo), \
                     mock.patch.dict(os.environ, {"GRACIE_BRANCH": "main", "GRACIE_UPDATE_SCRIPT": fake,
                                                  "GRACIE_TEST_MANUAL_FILE": manual_file,
                                                  "GRACIE_UPDATE_STATUS_FILE": status_file}):
                    ok, msg, code = self_update.trigger_update(ROOT, server.VERSION, lambda: restarted.append(True))
                    self.assertEqual((ok, code), (True, 200))
                    for _ in range(100):
                        if restarted:
                            break
                        time.sleep(0.05)
                self.assertTrue(restarted)
                with open(manual_file, encoding="utf-8") as f:
                    self.assertEqual(f.read(), "1")
                with open(status_file, encoding="utf-8") as f:
                    saved = json.load(f)
                self.assertIn("Updated to v", saved["last_result"])
            finally:
                with self_update._LOCK:
                    self_update._RESTARTING = False
                    self_update._RUNNING["on"] = False

    def test_update_commit_checks_lock_wait_and_status(self):
        import json, subprocess, threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import self_update
        upd = _src(ROOT, "scripts", "gracie-update.sh")
        su = _src(ROOT, "self_update.py")
        srv = _src(ROOT, "server.py")
        for needle in (
            'if [ "${GRACIE_UPDATE_MANUAL:-0}" = "1" ]; then',
            'flock -w "${GRACIE_UPDATE_LOCK_WAIT:-180}" 9',
            'PORT="${GRACIE_PORT:-${GABRIEL_PORT:-$(env_value GRACIE_PORT GABRIEL_PORT)}}"',
            'HOST="${GRACIE_HOST:-${GABRIEL_HOST:-$(env_value GRACIE_HOST GABRIEL_HOST)}}"',
            'live_commit()', 'commit_ok = (not want_commit) or (seen_commit == want_commit)',
            'write_status "Already up to date', 'write_status "Updated to v',
        ):
            self.assertIn(needle, upd)
        for needle in ("GRACIE_UPDATE_MANUAL", "running_commit", "code_changed", "Already up to date%s"):
            self.assertIn(needle, su)
        for needle in ('"commit": RUNNING_COMMIT', "RUNNING_COMMIT = self_update.repo_info(APP_DIR)",
                       "get_status(APP_DIR, VERSION, RUNNING_COMMIT)"):
            self.assertIn(needle, srv)
        self.assertEqual(server.health().get("commit"), server.RUNNING_COMMIT)
        # Status separates the loaded commit from the commit now on disk.
        clean = {"is_git": True, "branch": "main", "commit": "newc0de", "dirty": False}
        with mock.patch.object(self_update, "repo_info", return_value=clean), \
             mock.patch.object(self_update, "timer_status", return_value={"loaded": False, "active": False, "service_result": ""}):
            st = self_update.get_status(ROOT, server.VERSION, "oldc0de")
        self.assertEqual(st["running_commit"], "oldc0de")
        self.assertEqual(st["commit"], "newc0de")
        self.assertTrue(st["code_changed"])
        # Same version plus wrong or missing commit must fail the health check.
        state = {"version": "6.13.0", "commit": "newc0de", "omit_commit": False}
        class Info(BaseHTTPRequestHandler):
            def do_GET(self):
                data = {"ok": True, "version": state["version"]}
                if not state["omit_commit"]:
                    data["commit"] = state["commit"]
                body = json.dumps(data).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *a):
                pass
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Info)
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            env = dict(os.environ, REPO_DIR=ROOT,
                       HEALTH_URL="http://127.0.0.1:%d/api/health" % httpd.server_address[1])
            helpers = ('eval "$(sed -n \'/^live_version() {/,/^}/p\' "$1")"; '
                       'eval "$(sed -n \'/^live_commit() {/,/^}/p\' "$1")"; '
                       'eval "$(sed -n \'/^healthy() {/,/^}/p\' "$1")"; service_active() { return 0; }; ')
            cmd = helpers + ('live_version; live_commit; '
                             'if healthy 1 "6.13.0" "newc0de"; then echo MATCH; fi; '
                             'if healthy 1 "6.13.0" "oldc0de"; then echo WRONG_SHOULD_FAIL; fi')
            r = subprocess.run(["bash", "-c", cmd, "_", os.path.join(ROOT, "scripts", "gracie-update.sh")],
                               env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.split(), ["6.13.0", "newc0de", "MATCH"])
            state["omit_commit"] = True
            cmd2 = helpers + ('if healthy 1 "6.13.0" "newc0de"; then echo BAD_STRICT; fi; '
                              'if healthy 1 "6.13.0" "newc0de" "1"; then echo ALLOW_OLD; fi')
            r2 = subprocess.run(["bash", "-c", cmd2, "_", os.path.join(ROOT, "scripts", "gracie-update.sh")],
                                env=env, capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(r2.stdout.split(), ["ALLOW_OLD"])
            state["omit_commit"] = False
            state["commit"] = "abc9999"
            r3 = subprocess.run(["bash", "-c", helpers + 'if healthy 1 "6.13.0" "newc0de"; then echo BAD_COMMIT; fi',
                                 "_", os.path.join(ROOT, "scripts", "gracie-update.sh")],
                                env=env, capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stderr)
            self.assertEqual(r3.stdout.strip(), "")
        finally:
            httpd.shutdown()
            httpd.server_close()
            th.join(timeout=2)


class TestGraciePrime(unittest.TestCase):
    def test_prime_canon_and_shared_core(self):
        canon = _src(ROOT, "docs", "gracie-prime.md")
        for needle in ("Gracie Prime", "Boricua personhood", "Adamic position", "Assistant function",
                       "creator", "spirit world", "one person"):
            self.assertIn(needle, canon)
        core = mood_engine.GRACIE_CORE
        for needle in ("GRACIE PRIME", "one person, not a mode", "Boricua-rooted AI partner",
                       "spirit world", "assistant work is one function", "honest that you are an AI",
                       "Never fake tools", "Creator does not mean always right"):
            self.assertIn(needle, core)
        for persona in (server.AGENT_PERSONA, server.NSFW_PERSONA, server.BASE_PERSONA):
            self.assertIn("Gracie Prime", persona)
            self.assertIn("assistant work is one function", persona.lower())
        self.assertIn("GRACIE PRIME", server.NSFW_PERSONA)
        self.assertIn("You are still 100% Gracie Prime", server.NSFW_PERSONA)
        self.assertIn("creator and partner", server.SEED_MEMORIES[0])
        self.assertNotIn("my owner", server.SEED_MEMORIES[0].lower())
        doc = _src(ROOT, "docs", "autonomy-design.md")
        self.assertIn("### Step 2.5: Gracie Prime foundation", doc)
        self.assertIn("your world", doc)
        self.assertIn("Isaac's world", doc)
        self.assertIn("gracie-prime.md", doc)

    def test_prime_seed_migration_and_autonomy_prompt(self):
        import autonomy, shutil
        from unittest import mock
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "prime.db")
        try:
            server.init_db()
            old = "Old Name is my owner; I am his personal AI companion, Gracie."
            with server.db() as c:
                c.execute("INSERT INTO memories(content) VALUES(?)", (old,))
            server.migrate_prime_memory()
            with server.db() as c:
                rows = [r["content"] for r in c.execute(
                    "SELECT content FROM memories WHERE content LIKE '%creator and partner%'").fetchall()]
                old_left = c.execute(
                    "SELECT COUNT(*) FROM memories WHERE content LIKE '% is my owner; I am his personal AI companion, Gracie.'"
                ).fetchone()[0]
            self.assertIn(server.SEED_MEMORIES[0], rows)
            self.assertEqual(old_left, 0)
            settings = {"mind_deep_provider": "cloud", "mind_deep_model": "gemini-test", "cloud_daily_cap_usd": 1.0}
            with mock.patch.object(autonomy, "_cloud_complete", return_value=("ok", "gemini", {"input": 1, "output": 1})) as cc:
                autonomy.call_autonomy_llm("hello", settings, role="deep", db_fn=server.db, trigger="prime_test")
            sent = cc.call_args[0][0]
            self.assertTrue(sent.startswith("GRACIE PRIME"))
            self.assertIn("spirit world", sent)
            self.assertIn("hello", sent)
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)


class TestToolCallingReliability(unittest.TestCase):
    def test_core_tools_always_visible_to_local_model(self):
        names = [t["function"]["name"] for t in server.AGENT_TOOLS]
        for generic in ("hey how are you?", "tell me a story", ""):
            pruned = [t["function"]["name"] for t in server.local_guard.prune_tools_for_local(generic, server.AGENT_TOOLS)]
            for core in ("memory_save", "write_journal_entry", "get_vitals"):
                self.assertIn(core, pruned)
        pub = local_guard.prune_tools_for_local("what is the weather?", server.AGENT_TOOLS)
        self.assertIn("web_search", [t["function"]["name"] for t in pub])
        apps = [t["function"]["name"] for t in local_guard.prune_tools_for_local("are my apps up?", server.AGENT_TOOLS)]
        self.assertIn("get_apps", apps)
        self.assertGreater(len(pub), 3)
        self.assertTrue(names)

    def test_tool_aliases_normalize(self):
        for raw, want in (("remember_fact", "memory_save"), ("remember", "memory_save"),
                          ("save_memory", "memory_save"), ("add_memory", "memory_save"),
                          ("get_pi_vitals", "get_vitals"), ("write_journal", "write_journal_entry"),
                          ("get_vitals", "get_vitals"), ("", "")):
            self.assertEqual(local_guard.normalize_tool_name(raw), want)

    def test_tool_calls_recovered_from_prose_and_wrappers(self):
        cases = [
            'Got it, I will keep that. {"name":"memory_save","arguments":{"content":"Isaac loves green tea"}}',
            '```json\n{"name":"remember_fact","arguments":{"content":"Isaac has a cat"}}\n```',
            '<tool_call>{"name":"memory_save","arguments":{"content":"Isaac is a builder"}}</tool_call>',
            '{"tool_calls":[{"type":"function","function":{"name":"get_pi_vitals","arguments":"{}"}}]}',
            '{"name":"memory_save","content":"inline args work"}',
            '{"function":"memory_save","arguments":{"content":"string function works"}}',
        ]
        for raw in cases:
            calls = server._tool_calls_from_text(raw)
            self.assertTrue(calls, raw)
            self.assertIn(calls[0]["function"]["name"], ("memory_save", "get_vitals"))
        self.assertIsNone(server._tool_calls_from_text("Just a normal reply with no tools."))

    def test_stream_gate_hides_leaked_tool_json_and_recovers_call(self):
        gate = server._ToolTextGate(use_tools=True)
        emitted = []
        chunks = ["I'll remember that, baby. ", '{"name":"mem', 'ory_save","arguments":{"content":"Isaac likes jazz"}}',
                  " and more prose after"]
        for chunk in chunks:
            emitted.extend(gate.feed(chunk))
        tail, calls = gate.finish()
        text = "".join(emitted) + tail
        self.assertIn("I'll remember that, baby.", text)
        self.assertNotIn('"arguments"', text)
        self.assertTrue(calls)
        self.assertEqual(calls[0]["function"]["name"], "memory_save")
        self.assertEqual(calls[0]["function"]["arguments"]["content"], "Isaac likes jazz")

    def test_stream_gate_leaves_normal_prose_alone(self):
        gate = server._ToolTextGate(use_tools=True)
        out = "".join(gate.feed("Here is a normal answer: {\"not_a_tool\": true}"))
        tail, calls = gate.finish()
        self.assertEqual(out + tail, "Here is a normal answer: {\"not_a_tool\": true}")
        self.assertFalse(calls)
        gate2 = server._ToolTextGate(use_tools=False)
        raw = 'Sure {"name":"memory_save","arguments":{"content":"x"}}'
        out2 = "".join(gate2.feed(raw))
        tail2, calls2 = gate2.finish()
        self.assertEqual(out2 + tail2, raw)
        self.assertFalse(calls2)

    def test_claim_guard_catches_fake_actions(self):
        no_tools = []
        self.assertIn("memory_save", local_guard.tool_claim_guard("I'll remember that, baby.", no_tools))
        self.assertEqual(local_guard.tool_claim_guard("I'll remember that.", ["memory_save"], ""), "")
        self.assertIn("get_vitals", local_guard.tool_claim_guard("I checked your Pi, it is cool and healthy.", no_tools))
        self.assertEqual(local_guard.tool_claim_guard("I checked your Pi, it is cool.", ["get_vitals"]), "")
        self.assertIn("get_apps", local_guard.tool_claim_guard("I checked all your apps and Immich is running.", no_tools))
        self.assertIn("world_interact", local_guard.tool_claim_guard("I just bought you a sofa.", no_tools))
        # Past-tense real events are not treated as current-turn lies.
        self.assertEqual(local_guard.tool_claim_guard("I wrote in my journal yesterday.", no_tools), "")
        self.assertEqual(local_guard.tool_claim_guard("I checked your Pi earlier.", no_tools), "")

    def test_memory_worthy_and_shortcut(self):
        self.assertTrue(local_guard.is_memory_worthy("My favorite color is green."))
        self.assertTrue(local_guard.is_memory_worthy("Remember that I hate cilantro."))
        self.assertFalse(local_guard.is_memory_worthy("What time is it?"))
        self.assertEqual(server.memory_shortcut("Don't forget that my birthday is May 5"),
                         ("remember_fact", {"content": "my birthday is May 5"}))
        self.assertEqual(server.memory_shortcut("Note that I prefer oat milk"),
                         ("remember_fact", {"content": "I prefer oat milk"}))

    def test_wake_tool_normalization(self):
        calls, extra = autonomy._normalize_wake_tool_calls({"name": "remember_fact", "args": {"fact": "x"}})
        self.assertEqual(extra, 0)
        self.assertEqual(calls, [{"name": "memory_save", "args": {"fact": "x"}}])
        calls, _ = autonomy._normalize_wake_tool_calls({"tool_calls": [{"function": {"name": "get_pi_vitals", "arguments": "{}"}}]})
        self.assertEqual(calls, [{"name": "get_vitals", "args": {}}])

    def test_local_complete_enables_thinking_and_json_mode(self):
        captured = {}
        class Cap:
            def __call__(self, req, timeout=None):
                captured["body"] = json.loads(req.data.decode())
                captured["timeout"] = timeout
                return FakeRespStub({"message": {"content": "{\"ok\": true}"}, "prompt_eval_count": 3, "eval_count": 4})
        with mock.patch.object(autonomy.urllib.request, "urlopen", Cap()):
            txt, engine, _ = autonomy._local_complete("hi", {}, json_mode=True, model="qwen3:4b", max_tokens=200)
        self.assertEqual(engine, "ollama")
        self.assertEqual(txt, "{\"ok\": true}")
        self.assertTrue(captured["body"]["think"])
        self.assertEqual(captured["body"]["format"], "json")
        self.assertGreaterEqual(captured["body"]["options"]["num_predict"], 400)
        self.assertGreater(captured["timeout"], 45)
        with mock.patch.object(autonomy.urllib.request, "urlopen", Cap()):
            autonomy._local_complete("hi", {}, json_mode=False, model="qwen2.5:3b", max_tokens=200)
        self.assertFalse(captured["body"]["think"])
        self.assertNotIn("format", captured["body"])
        self.assertFalse(local_guard.model_uses_thinking("qwen2.5:3b"))
        self.assertTrue(local_guard.model_uses_thinking("qwen3:4b"))
        self.assertTrue(local_guard.model_uses_thinking("deepseek-r1:7b"))

    def test_remember_fact_saves_enriched_memory(self):
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "toolfix.db")
        try:
            server.init_db()
            res = server.dispatch("remember_fact", {"content": "my favorite tea is jasmine"}, server.get_settings())
            self.assertTrue(res["ok"], res)
            with server.db() as c:
                row = c.execute("SELECT content FROM memories WHERE content LIKE '%jasmine%'").fetchone()
            self.assertIsNotNone(row)
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_python_style_journal_call_from_screenshot_is_recovered(self):
        raw = ("[write_journal_entry(about='life', entry='Undergoing system surgery today as Isaac and Buffy "
               "build out the permanent autonomy daemon on BlackPi2.', mood='excited', title='System Surgery')]"
               "Surgery? Dale, mi amor. Bring on the scalpel.")
        calls, clean = server._extract_tool_calls_and_clean(raw)
        self.assertEqual(len(calls), 1)
        fn = calls[0]["function"]
        self.assertEqual(fn["name"], "write_journal_entry")
        self.assertEqual(fn["arguments"]["about"], "life")
        self.assertEqual(fn["arguments"]["mood"], "excited")
        self.assertEqual(fn["arguments"]["title"], "System Surgery")
        self.assertIn("permanent autonomy daemon", fn["arguments"]["entry"])
        self.assertEqual(clean, "Surgery? Dale, mi amor. Bring on the scalpel.")
        self.assertNotIn("write_journal_entry", mood_engine.strip_mood_tags(raw))
        gate = server._ToolTextGate(use_tools=True)
        emitted = []
        for i in range(0, len(raw), 17):
            emitted.extend(gate.feed(raw[i:i + 17]))
        tail, gcalls = gate.finish()
        visible = "".join(emitted) + tail
        self.assertEqual(len(gcalls), 1)
        self.assertEqual(gcalls[0]["function"]["name"], "write_journal_entry")
        self.assertEqual(gcalls[0]["function"]["arguments"]["title"], "System Surgery")
        self.assertIn("Surgery? Dale, mi amor.", visible)
        self.assertNotIn("write_journal_entry", visible)
        self.assertNotIn("about='life'", visible)

    def test_inspect_github_label_from_screenshot_never_shows(self):
        raw = "[inspect_my_github:overview]Let's see what you just dropped in the repo, rey..."
        expected = "Let's see what you just dropped in the repo, rey..."
        self.assertIsNone(server._tool_calls_from_text(raw))
        self.assertEqual(mood_engine.strip_mood_tags(raw), expected)
        calls, clean = server._extract_tool_calls_and_clean(raw)
        self.assertFalse(calls)
        self.assertEqual(clean, expected)
        gate = server._ToolTextGate(use_tools=True)
        emitted = []
        for i in range(0, len(raw), 9):
            emitted.extend(gate.feed(raw[i:i + 9]))
        tail, gcalls = gate.finish()
        self.assertEqual("".join(emitted) + tail, expected)
        self.assertFalse(gcalls)

    def test_python_call_variants_and_safety(self):
        # Bare call on its own line is recovered.
        calls, clean = server._extract_tool_calls_and_clean("memory_save(content='He likes tea')\nDone.")
        self.assertEqual(calls[0]["function"]["arguments"]["content"], "He likes tea")
        self.assertEqual(clean, "Done.")
        # Alias and colon keyword form.
        calls, clean = server._extract_tool_calls_and_clean("[remember_fact(content='He likes jazz')]")
        self.assertEqual(calls[0]["function"]["name"], "memory_save")
        calls, clean = server._extract_tool_calls_and_clean("[memory_save: content='He likes coffee']")
        self.assertEqual(calls[0]["function"]["arguments"]["content"], "He likes coffee")
        # Inline tool mention in normal prose and markdown links are left alone.
        prose = "Use `memory_save(content='x')` to save a fact."
        calls, clean = server._extract_tool_calls_and_clean(prose)
        self.assertFalse(calls)
        self.assertEqual(clean, prose)
        link = "See [Gracie](https://example.com) here."
        calls, clean = server._extract_tool_calls_and_clean(link)
        self.assertFalse(calls)
        self.assertEqual(clean, link)


class TestChatRecall(unittest.TestCase):
    def _temp_db(self):
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "recall.db")
        for name in sorted(dir(server)):
            if name.startswith("init_") and callable(getattr(server, name)):
                try:
                    getattr(server, name)()
                except TypeError:
                    pass
        return td, old_db

    def test_context_defaults_and_16k_setting_migration(self):
        self.assertEqual(server.DEFAULT_SETTINGS["num_ctx"], 8192)
        self.assertEqual(local_guard.tuned_local_options({})["num_ctx"], 8192)
        self.assertGreaterEqual(server.AGENT_HISTORY_TURNS, 12)
        self.assertGreaterEqual(server.TURBO_HISTORY_MESSAGES, 40)
        td, old_db = self._temp_db()
        try:
            self.assertEqual(server.get_settings()["num_ctx"], 8192)
            server.save_settings({"num_ctx": 16384})
            self.assertEqual(server.get_settings()["num_ctx"], 16384)
            with server.db() as c:
                c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('num_ctx', ?)", (json.dumps(4096),))
                c.execute("DELETE FROM settings WHERE key='_v676_ctx8k'")
            server.init_v22()
            self.assertEqual(server.get_settings()["num_ctx"], 8192)
            server.save_settings({"num_ctx": 4096})
            server.init_v22()
            self.assertEqual(server.get_settings()["num_ctx"], 4096)
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_agent_context_keeps_many_turns_and_scales_with_window(self):
        td, old_db = self._temp_db()
        try:
            with server.db() as c:
                cid = c.execute("INSERT INTO conversations(title, mode) VALUES('Long chat','gabriel')").lastrowid
            for i in range(12):
                server.save_message("user", "question %d about the garden project number %d" % (i, i), conversation_id=cid)
                server.save_message("assistant", "answer %d about the garden project number %d" % (i, i), conversation_id=cid)
            ctx8 = server.agent_context(0, cid, turbo=False, num_ctx=8192)
            self.assertGreaterEqual(len(ctx8), 24)
            self.assertIn("question 0", ctx8[0]["content"])
            self.assertIn("question 11", ctx8[-2]["content"])
            ctx4 = server.agent_context(0, cid, turbo=False, num_ctx=4096)
            self.assertLessEqual(len(ctx4), 16)
            self.assertLessEqual(sum(len(x["content"]) for x in ctx4), 6000)
            self.assertIn("question 11", ctx4[-2]["content"])
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_prepare_local_messages_budget_and_recall_tail(self):
        big_sys = ("BASE PERSONA " * 800) + "\n\nRecent chat recall:\n- old chat about pineapples"
        msgs = [{"role": "system", "content": big_sys}]
        for i in range(14):
            msgs.append({"role": "user", "content": ("old message %d " % i) + "X" * 300})
            msgs.append({"role": "assistant", "content": ("old answer %d " % i) + "Y" * 300})
        msgs.append({"role": "user", "content": "latest message"})
        out = local_guard.prepare_local_messages(msgs, max_turns=56, max_system_chars=6000, max_chat_chars=3000)
        self.assertIn("Recent chat recall:", out[0]["content"])
        self.assertIn("pineapples", out[0]["content"])
        self.assertLessEqual(sum(len(m["content"]) for m in out[1:]), 3000 + 400)
        self.assertEqual(out[-1]["content"], "latest message")
        self.assertLess(len(out), len(msgs) - 4)

    def test_recall_past_chats_block_is_cross_thread_and_mode_safe(self):
        td, old_db = self._temp_db()
        try:
            with server.db() as c:
                active = c.execute("INSERT INTO conversations(title, mode) VALUES('Active','gabriel')").lastrowid
                other = c.execute("INSERT INTO conversations(title, mode) VALUES('Pineapple planning','gabriel')").lastrowid
                nsfw = c.execute("INSERT INTO conversations(title, mode) VALUES('NSFW','nsfw')").lastrowid
            server.save_message("user", "my secret code word is pineapple", conversation_id=other)
            server.save_message("assistant", "Got it, pineapple it is.", conversation_id=other)
            server.save_message("user", "nsfw secret phrase", conversation_id=nsfw)
            server.save_message("user", "active thread secret", conversation_id=active)
            block = server.recall_past_chats_block("what was my code word", exclude_cid=active, turbo=False)
            self.assertIn("pineapple", block.lower())
            self.assertNotIn("nsfw secret", block.lower())
            self.assertNotIn("active thread secret", block.lower())
            # Even a generic greeting gets recent other-thread awareness.
            block2 = server.recall_past_chats_block("hey how are you", exclude_cid=active, turbo=False)
            self.assertIn("pineapple", block2.lower())
            self.assertNotIn("nsfw secret", block2.lower())
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_respond_wires_recall_and_adaptive_context(self):
        srv = _src(ROOT, "server.py")
        self.assertIn("recall_blk = recall_past_chats_block(", srv)
        self.assertIn("agent_context(user_id, cid, turbo=(engine == \"turbo\"), num_ctx=settings.get(\"num_ctx\"))", srv)
        self.assertIn("max_chat_chars=chat_cap", srv)
        self.assertIn("Recent chat recall", local_guard._DYNAMIC_MARKERS)
        html = _src(ROOT, "static", "index.html")
        self.assertIn('data-v="16384"', html)
        self.assertIn("8K is the default", html)


class TestChatEditAndScroll(unittest.TestCase):
    def test_edit_truncates_from_message_and_appends_new_turn(self):
        td = tempfile.mkdtemp()
        old_db = server.DB_PATH
        server.DB_PATH = os.path.join(td, "edit.db")
        try:
            for name in sorted(dir(server)):
                if name.startswith("init_") and callable(getattr(server, name)):
                    try:
                        getattr(server, name)()
                    except TypeError:
                        pass
            with server.db() as c:
                cid = c.execute("INSERT INTO conversations(title, mode) VALUES('Edit test','gabriel')").lastrowid
                other = c.execute("INSERT INTO conversations(title, mode) VALUES('Other','gabriel')").lastrowid
            u1 = server.save_message("user", "first question", conversation_id=cid)
            a1 = server.save_message("assistant", "first answer", conversation_id=cid)
            u2 = server.save_message("user", "second question", conversation_id=cid)
            server.save_message("assistant", "second answer", conversation_id=cid)
            server.save_message("user", "third question", conversation_id=cid)
            server.save_message("assistant", "third answer", conversation_id=cid)
            res = server.truncate_from_message(cid, u2)
            self.assertEqual(res["dropped"], 4)
            self.assertEqual([r["id"] for r in server.history(50, cid)], [u1, a1])
            server.save_message("user", "second question edited", conversation_id=cid)
            server.save_message("assistant", "edited answer", conversation_id=cid)
            self.assertEqual([r["content"] for r in server.history(50, cid)],
                             ["first question", "first answer", "second question edited", "edited answer"])
            with self.assertRaises(ValueError):
                server.truncate_from_message(cid, a1)   # assistant messages are not editable
            with self.assertRaises(KeyError):
                server.truncate_from_message(cid, 999999)
            other_id = server.save_message("user", "other thread secret", conversation_id=other)
            with self.assertRaises(KeyError):
                server.truncate_from_message(cid, other_id)   # cannot edit another chat's message
        finally:
            server.DB_PATH = old_db
            shutil.rmtree(td, ignore_errors=True)

    def test_frontend_edit_flow_and_scroll_fixes_are_wired(self):
        js = _src(ROOT, "static", "app.js")
        css = _src(ROOT, "static", "app.css")
        html = _src(ROOT, "static", "index.html")
        srv = _src(ROOT, "server.py")
        self.assertIn("/api/history/truncate-from", srv)
        self.assertIn("/api/history/truncate-from", js)
        self.assertIn("state.editing", js)
        self.assertIn("clearEditing(false)", js)
        self.assertIn("userRow.dataset.id = ev.user_id", js)
        self.assertIn("editing-msg", js)
        self.assertIn('id="editBar"', html)
        self.assertIn('id="editCancelBtn"', html)
        self.assertIn("lastUserScrollAt", js)
        self.assertIn("markUserScroll", js)
        self.assertIn('addEventListener("touchmove", markUserScroll', js)
        self.assertNotIn('behavior: "smooth" }); updateJump();', js)
        self.assertNotIn("content-visibility:auto", css.replace(" ", ""))
        self.assertIn(".msg{content-visibility:visible}", css)
        self.assertIn(".edit-bar", css)



class TestLoftInventoriesAndArcade(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.old_db = server.DB_PATH
        server.DB_PATH = os.path.join(self.td, "v680.db")
        for name in sorted(dir(server)):
            if name.startswith("init_") and callable(getattr(server, name)):
                try:
                    getattr(server, name)()
                except TypeError:
                    pass

    def tearDown(self):
        server.DB_PATH = self.old_db
        shutil.rmtree(self.td, ignore_errors=True)

    def test_v680_inventories_media_and_arcade_backend(self):
        import world_sim
        snap0 = world_sim.get_world_snapshot(server.db)
        self.assertEqual(len(snap0["music_tracks"]), 16)
        self.assertEqual(len(snap0["books"]), 16)
        self.assertEqual(len(snap0["tv_channels"]), 12)
        self.assertIn("Dark Synth Vinyl", snap0["music_tracks"])
        invs = {i["key"]: i for i in snap0["inventories"]}
        self.assertEqual(set(invs), {"bookshelf", "record_crate", "snack_pantry", "game_shelf", "keepsake_trunk"})
        self.assertGreaterEqual(len(invs["bookshelf"]["items"]), 16)
        self.assertGreaterEqual(len(invs["record_crate"]["items"]), 16)
        self.assertGreaterEqual(len(invs["snack_pantry"]["items"]), 5)
        self.assertGreaterEqual(len(invs["game_shelf"]["items"]), 4)
        self.assertGreaterEqual(len(invs["keepsake_trunk"]["items"]), 4)
        for k in ("book_nook", "reading_lamp", "neon_jukebox", "film_projector", "cafe_table",
                  "snack_pantry", "game_shelf", "keepsake_trunk", "comic_spinner", "arcade_stool", "pinball_table"):
            self.assertIn(k, world_sim.LOFT_CATALOG)
        for k in ("empanada_batch", "pixel_marquee", "cafe_dominoes", "arcade_cart"):
            self.assertIn(k, world_sim.CRAFT_RECIPES)
        # Seed only runs once even after re-init.
        world_sim.init_world_db(server.db)
        self.assertEqual(len(world_sim.get_world_snapshot(server.db)["inventories"][0]["items"]), 16)
        # Browse/search an inventory.
        r, code = world_sim.interact(server.db, "browse_inventory", {"container": "bookshelf", "query": "dune"}, actor="gracie")
        self.assertEqual(code, 200)
        self.assertEqual(r["inventory_total"], 1)
        self.assertIn("Dune", r["inventory_matches"][0]["name"])
        # Gracie uses a book, a record, and a snack from her inventories.
        book = next(x for x in invs["bookshelf"]["items"] if "Neuromancer" in x["name"])
        rec = next(x for x in invs["record_crate"]["items"] if x["kind"] == "music")
        snack = invs["snack_pantry"]["items"][0]
        rb, cb = world_sim.interact(server.db, "use_inventory", {"id": book["id"]}, actor="gracie")
        self.assertEqual(cb, 200)
        self.assertIn("Neuromancer", rb["state"]["current_book"])
        rm, cm = world_sim.interact(server.db, "use_inventory", {"id": rec["id"]}, actor="gracie")
        self.assertEqual(cm, 200)
        self.assertEqual(rm["state"]["now_playing"], rec["name"])
        self.assertEqual(rm["state"]["music_on"], 1)
        q0 = snack["qty"]
        rs, cs = world_sim.interact(server.db, "use_inventory", {"id": snack["id"]}, actor="gracie")
        self.assertEqual(cs, 200)
        snack_rows = [x for i in rs["inventories"] if i["key"] == "snack_pantry" for x in i["items"]]
        self.assertEqual(next(x for x in snack_rows if x["id"] == snack["id"])["qty"], q0 - 1)
        # Outside the loft: inventory and arcade actions are blocked.
        for act, payload in (("browse_inventory", {"container": "bookshelf"}),
                             ("use_inventory", {"id": book["id"]}),
                             ("store_item", {"id": snap0["items"][0]["id"]}),
                             ("take_item", {"id": 1}),
                             ("arcade_score", {"score": 7})):
            _, code = world_sim.interact(server.db, act, payload, actor="isaac")
            self.assertEqual(code, 403, act)
        # Enter, store a floor item, and take it back out.
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        it = next(x for x in snap0["items"] if x["sprite_key"] == "casio_sa2")
        r_st, c_st = world_sim.interact(server.db, "store_item", {"id": it["id"]}, actor="isaac")
        self.assertEqual(c_st, 200)
        self.assertFalse(any(x["id"] == it["id"] for x in r_st["items"]))
        crate = next(i for i in r_st["inventories"] if i["key"] == "record_crate")
        stored = next(x for x in crate["items"] if x["kind"] == "item" and x["name"] == it["name"])
        r_tk, c_tk = world_sim.interact(server.db, "take_item", {"id": stored["id"]}, actor="isaac")
        self.assertEqual(c_tk, 200)
        self.assertTrue(any(x["name"] == it["name"] for x in r_tk["items"]))
        # Arcade needs the cabinet first.
        r_no, c_no = world_sim.interact(server.db, "arcade_score", {"score": 9}, actor="isaac")
        self.assertEqual(c_no, 400)
        self.assertFalse(r_no["ok"])
        r_buy, c_buy = world_sim.interact(server.db, "buy_item", {"item_key": "arcade_cab"}, actor="gracie")
        self.assertEqual(c_buy, 200)
        gkeys = ("room", "target_x", "target_y", "activity", "thought", "energy", "vibe",
                 "curiosity", "cafecito", "gracie_item_id", "gracie_pose")
        def gstate():
            s = world_sim.get_world_snapshot(server.db)["state"]
            return {k: s[k] for k in gkeys}
        g0 = gstate()
        sparks0 = world_sim.get_world_snapshot(server.db)["state"]["sparks"]
        r_hi, c_hi = world_sim.interact(server.db, "arcade_score", {"score": 14}, actor="isaac")
        self.assertEqual(c_hi, 200)
        self.assertEqual(r_hi["state"]["arcade_high_score"], 14)
        self.assertGreater(r_hi["state"]["sparks"], sparks0)
        self.assertEqual(gstate(), g0)
        r_lo, c_lo = world_sim.interact(server.db, "arcade_score", {"score": 3}, actor="isaac")
        self.assertEqual(c_lo, 200)
        self.assertEqual(r_lo["state"]["arcade_high_score"], 14)
        # Context and tool schema tell Gracie about the new systems.
        ctx = world_sim.build_world_context(server.db)
        self.assertIn("Loft inventories you can go through", ctx)
        self.assertIn("Neon Paddle", ctx)
        self.assertIn("Dark Synth Vinyl", ctx)
        cctx = world_sim.build_chat_loft_context(server.db)
        self.assertIn("Your loft inventories", cctx)
        self.assertIn("Neon Paddle", cctx)
        ab = _src(ROOT, "abilities.py")
        for needle in ('"browse_inventory"', '"use_inventory"', '"store_item"', '"take_item"', '"arcade_score"', "LOFT_INVENTORIES"):
            self.assertIn(needle, ab)

    def test_v680_frontend_arcade_and_controls_wired(self):
        js = _src(ROOT, "static", "app.js")
        html = _src(ROOT, "static", "index.html")
        css = _src(ROOT, "static", "app.css")
        for i in ("wPickMusic", "wPickTv", "wPickBook", "worldInventoryBox", "wBtnArcadeGame",
                  "arcadeModal", "arcadeCanvas", "arcadeStart", "arcadeClose", "arcadeHighTxt"):
            self.assertIn('id="%s"' % i, html)
        for needle in ("function arcadeDraw", "function arcadeTick", "function openArcadeGame",
                       "function startArcadeRally", "function closeArcadeGame", "arcade_score",
                       "use_inventory", "store_item", "take_item",
                       "w-inv-use", "w-inv-take", "w-store-item", "wPickMusic", "wPickTv", "wPickBook"):
            self.assertIn(needle, js)
        self.assertIn(".arcade-modal", css)
        self.assertIn(".loft-inv-item", css)
        lg = _src(ROOT, "local_guard.py")
        for word in ("inventory", "arcade", "paddle"):
            self.assertIn(word, lg)
        self.assertIn("browse_inventory", _src(ROOT, "mood_engine.py"))

class TestStep4WakeOnWhatMatters(unittest.TestCase):
    """Step 4: wake-worthy events, batching and rate limits, and learning from results."""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.old_db = server.DB_PATH
        server.DB_PATH = os.path.join(self.td, "step4.db")
        server.init_db()
        server.init_v23()
        self.settings = dict(server.DEFAULT_SETTINGS)
        self.settings.update({"autonomy_mode": "auto", "agent_turn_interval_min": 10,
                              "cloud_daily_cap_usd": 1.0, "dream_hour": 3})

    def tearDown(self):
        server.DB_PATH = self.old_db
        shutil.rmtree(self.td, ignore_errors=True)

    def test_v690_wake_worthy_events_from_life_and_quiet_hours(self):
        import world_sim, life, wake, autonomy
        from datetime import datetime, timedelta
        from unittest import mock
        t0 = datetime(2026, 12, 29, 9, 0, 0)
        p = life.create_project(server.db, "Make a lo-fi loop", "I said I would try it", "Pick a beat", now=t0)
        world_sim.start_intention(server.db, "Pick a drum beat", "Step for the track", "work", duration_min=5,
                                  now=t0, project_id=p["id"])
        world_sim.sim_tick(server.db, now=t0 + timedelta(minutes=6), quiet=False)
        evs = wake.pending(server.db)
        self.assertTrue(any(e["kind"] == "project" and "Make a lo-fi loop" in e["detail"]
                            and e["priority"] >= 1 and e["source"] == "project" for e in evs), evs)
        self.assertEqual(life.get_project(server.db, p["id"])["progress"], 20)
        world_sim.mark_events_seen(server.db)
        # A finished plain intention stays in the loft log and does not wake her.
        world_sim.start_intention(server.db, "Rest a little", "Tired", "rest", duration_min=5, now=t0)
        world_sim.sim_tick(server.db, now=t0 + timedelta(minutes=6), quiet=False)
        self.assertEqual(wake.pending(server.db), [])
        with server.db() as c:
            loft_rows = c.execute("SELECT kind, important FROM world_events WHERE kind='loft'").fetchall()
        self.assertTrue(loft_rows and all(int(r["important"]) == 0 for r in loft_rows))
        # A due reminder wakes her once and still sends its push.
        with server.db() as c:
            c.execute("INSERT INTO reminders(title, due_at) VALUES('Take meds', datetime('now','localtime','-5 minutes'))")
        pushes, calls = [], []
        vit = lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}

        def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", **kw):
            calls.append(trigger)
            return {"ok": True, "kind": "rest"}

        with mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn), \
             mock.patch.object(autonomy, "run_proactive_checkin", return_value={"sent": False}), \
             mock.patch.object(autonomy, "run_dream_cycle", return_value={"ok": True}):
            tick = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit,
                                               ntfy_fn=lambda s, t, m: pushes.append((t, m)))
        self.assertEqual(tick["fired_reminders"], 1)
        self.assertEqual(pushes[0], ("Gracie", "Hey — you asked me to remind you: Take meds"))
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("event:reminder:"), calls)
        self.assertIn("event_wake", tick["actions"])
        self.assertTrue(any(e["kind"] == "reminder" and "Take meds" in e["detail"] for e in wake.pending(server.db)))
        # Marking only the seen ids keeps an event that arrived during the wake unseen.
        evs2 = wake.pending(server.db)
        world_sim.push_event(server.db, "isaac", "Isaac left you a note: later", 1, source="isaac")
        world_sim.mark_events_seen(server.db, ids=[evs2[0]["id"]])
        left = wake.pending(server.db)
        self.assertEqual([e["detail"] for e in left], ["Isaac left you a note: later"])

    def test_v690_batch_one_visit_wake_and_rate_limits(self):
        import world_sim, wake, autonomy
        from datetime import datetime, timedelta
        from unittest import mock
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        world_sim.interact(server.db, "visit_toggle", {"present": False}, actor="isaac")
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        world_sim.interact(server.db, "leave_note", {"note": "Come see the balcony"}, actor="isaac")
        world_sim.interact(server.db, "drop_gift", {"name": "Vinyl record", "icon": "💿", "note": "For you"}, actor="isaac")
        evs = wake.pending(server.db)
        self.assertEqual(len(evs), 3, evs)   # repeated visits group into one event
        self.assertEqual(sum(1 for e in evs if e["detail"] == "Isaac walked into your loft"), 1)
        self.assertTrue(wake.trigger_for(evs).startswith("event:isaac:"))
        self.assertIn("(+2 more)", wake.trigger_for(evs))
        base = datetime.now().replace(microsecond=0)
        clock = {"now": base}
        calls = []
        vit = lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}

        def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", **kw):
            calls.append(trigger)
            world_sim.mark_events_seen(db_fn)
            autonomy.set_state(db_fn, "last_agent_turn_at", clock["now"].strftime("%Y-%m-%d %H:%M:%S"))
            autonomy.set_state(db_fn, "last_wake_ok", "1")
            return {"ok": True, "kind": "rest"}

        def tick_at(dt):
            clock["now"] = dt
            return autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, now=dt)

        with mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn), \
             mock.patch.object(autonomy, "run_proactive_checkin", return_value={"sent": False}), \
             mock.patch.object(autonomy, "run_dream_cycle", return_value={"ok": True}):
            # One batch (visit + note + gift) makes one wake, not three.
            tick1 = tick_at(base)
            self.assertEqual(len(calls), 1)
            self.assertTrue(calls[0].startswith("event:isaac:"), calls)
            self.assertIn("(+2 more)", calls[0])
            self.assertIn("event_wake", tick1["actions"])
            self.assertEqual(wake.pending(server.db), [])
            # The cooldown holds: a new note 30 seconds later does not wake her again yet.
            world_sim.interact(server.db, "leave_note", {"note": "Second note"}, actor="isaac")
            tick_at(base + timedelta(seconds=30))
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(wake.pending(server.db)), 1)
            # After the cooldown, one event wakes her once and keeps the single-event trigger form.
            tick2 = tick_at(base + timedelta(seconds=121))
            self.assertEqual(len(calls), 2)
            self.assertTrue(calls[1].startswith("event:isaac:"), calls)
            self.assertIn("event_wake", tick2["actions"])
            # The daily event wake cap stops extra event wakes; the event waits unseen.
            self.settings["event_wake_daily_max"] = 2
            world_sim.interact(server.db, "leave_note", {"note": "Third note"}, actor="isaac")
            tick_at(base + timedelta(seconds=300))
            self.assertEqual(len(calls), 2)
            self.assertEqual(len(wake.pending(server.db)), 1)
            self.assertEqual(wake.count_event_wakes_today(server.db), 2)
            # Raising the cap lets the waiting event wake her once.
            self.settings["event_wake_daily_max"] = 24
            tick_at(base + timedelta(seconds=400))
            self.assertEqual(len(calls), 3)
            self.assertTrue(calls[2].startswith("event:isaac:"), calls)

    def test_v690_tool_results_errors_memories_and_project_updates(self):
        import json as _j, autonomy, world_sim, wake, life, memory_mind
        from datetime import datetime
        from unittest import mock
        p = life.create_project(server.db, "Write a synth patch", "Curiosity", "Test the filter", now=datetime.now())
        schema = [
            {"type": "function", "function": {"name": "manage_lists", "description": "Manage lists",
             "parameters": {"type": "object", "properties": {"action": {"type": "string"}}, "required": ["action"]}}},
            {"type": "function", "function": {"name": "web_search", "description": "Web search",
             "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
        ]

        def runner(name, args, settings):
            if name == "manage_lists":
                return {"name": name, "args": args, "ok": True, "data": {"items": ["buy beans"]}}
            return {"name": name, "args": args, "ok": False, "error": "search index offline"}

        prompts = []
        replies = [
            _j.dumps({"tools": [{"name": "manage_lists", "args": {"action": "list"}},
                                {"name": "web_search", "args": {"query": "synth filter"}}],
                      "intention": {"action": "rest", "what": "Rest a bit", "why": "I did enough for now"}}),
            _j.dumps({"tools": [{"name": "manage_lists", "args": {"action": "add", "item": "buy beans"}}],
                      "intention": {"action": "step_project", "project_id": p["id"], "step": "Tested the filter",
                                    "next_step": "Add resonance", "why": "Heard it working"}}),
        ]

        def fake_llm(prompt, settings, **kw):
            prompts.append(prompt)
            return replies[len(prompts) - 1], "mock"

        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
            o1 = autonomy.run_agent_turn(server.db, self.settings, trigger="heartbeat_timer",
                                         tool_runner_fn=runner, tool_schemas_fn=lambda: schema)
            evs = wake.pending(server.db)
            self.assertTrue(any(e["kind"] == "error" and "search index offline" in e["detail"]
                                and e["priority"] >= 1 for e in evs), evs)
            all_res = world_sim.unseen_events(server.db, important_only=False, limit=20)
            self.assertTrue(any(e["kind"] == "result" and "manage_lists" in e["detail"]
                                and int(e["priority"]) == 0 for e in all_res), all_res)
            o2 = autonomy.run_agent_turn(server.db, self.settings, trigger="event:error:search index offline",
                                         tool_runner_fn=runner, tool_schemas_fn=lambda: schema)
        self.assertTrue(o1["ok"], o1)
        self.assertIn("When an event or a past tool call shows an error", prompts[0])
        self.assertIn("search index offline", prompts[1])
        self.assertIn("What your hands did last wake", prompts[1])
        proj = life.get_project(server.db, p["id"])
        self.assertEqual(proj["progress"], 20)
        self.assertIn("Tested the filter", proj["last_step"])
        self.assertIn("manage_lists", proj["last_step"])
        mems_err = memory_mind.recall_relevant_memories(server.db, "search index offline", limit=8, bump_recall=False)
        self.assertTrue(any("search index offline" in m["content"] for m in mems_err))
        mems_ok = memory_mind.recall_relevant_memories(server.db, "manage_lists", limit=8, bump_recall=False)
        self.assertTrue(any("manage_lists" in m["content"] and "worked" in m["content"] for m in mems_ok))
        tl_kinds = [x["kind"] for x in life.list_timeline(server.db, limit=40)]
        self.assertIn("tool_result", tl_kinds)
        self.assertIn("tool_error", tl_kinds)
        self.assertEqual([e for e in wake.pending(server.db) if e["kind"] == "error"], [])
        self.assertEqual(str(autonomy.get_state_all(server.db).get("last_wake_ok")), "1")

    def test_v690_wake_errors_come_back_and_do_not_loop(self):
        import autonomy, wake
        from datetime import datetime, timedelta
        from unittest import mock
        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=RuntimeError("model offline")):
            out = autonomy.run_agent_turn(server.db, self.settings, trigger="heartbeat_timer")
        self.assertFalse(out["ok"])
        self.assertEqual(str(autonomy.get_state_all(server.db).get("last_wake_ok")), "0")
        evs = wake.pending(server.db)
        self.assertTrue(any(e["kind"] == "error" and "model offline" in e["detail"] for e in evs), evs)
        # While the last wake failed, error events do not trigger an immediate event wake loop.
        self.assertEqual(wake.select_eligible(evs, last_wake_ok=False, error_ready=True), [])
        # Once a wake works again, the error can wake her once, then the 15-minute cooldown holds.
        self.assertTrue(wake.select_eligible(evs, last_wake_ok=True, error_ready=True))
        self.assertEqual(wake.select_eligible(evs, last_wake_ok=True, error_ready=False), [])
        t = datetime.now()
        self.assertFalse(wake.error_cooldown_ready(t.strftime("%Y-%m-%d %H:%M:%S"), now=t + timedelta(minutes=5)))
        self.assertTrue(wake.error_cooldown_ready(t.strftime("%Y-%m-%d %H:%M:%S"), now=t + timedelta(minutes=16)))
        normal = [{"kind": "isaac", "source": "isaac", "priority": 1, "detail": "Isaac left you a note"}]
        self.assertEqual(len(wake.select_eligible(normal, last_wake_ok=True, error_ready=False)), 1)
        # Heartbeat holds error-only wakes after a failed wake and stays quiet.
        autonomy.set_state(server.db, "last_wake_ok", "0")
        autonomy.set_state(server.db, "last_agent_turn_at", (t - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S"))
        calls = []
        vit = lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}

        def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", **kw):
            calls.append(trigger)
            return {"ok": True, "kind": "rest"}

        with mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn), \
             mock.patch.object(autonomy, "run_proactive_checkin", return_value={"sent": False}), \
             mock.patch.object(autonomy, "run_dream_cycle", return_value={"ok": True}):
            autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, now=t)
        self.assertEqual(calls, [])

    def test_awareness_all_owned_items_and_art_packs(self):
        import world_sim
        world_sim.init_world_db(server.db)
        with server.db() as c:
            for i in range(25):
                c.execute("INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (f"Awareness Test Item {i:02d}", "couch", "🧸", "test", "gracie", 50, 50,
                           "furniture", "idle", "test_item"))
        world_sim.get_world_snapshot(server.db)  # backfills grid cells for the raw rows
        ctx = world_sim.build_world_context(server.db)
        for nm in ("BlackPi2 Core", "Awareness Test Item 00", "Awareness Test Item 24"):
            self.assertIn(nm, ctx)
        for needle in ("Loft inventories you can go through", "Inventory actions:", "Neon Paddle", "19 free CC0 pixel art packs", "docs/pixel-packs.md"):
            self.assertIn(needle, ctx)
        for needle in ("What you see in your loft right now", "36x19 tile pixel-art floorplan", "top wall rows",
                       "Chill Lounge, tile ", "your own 4-direction pixel sprite", "world_interact(action='move_item', id=..., gx=..., gy=...)",
                       "original pixel art on the shared 35-color palette", "none of their pixels are in your loft"):
            self.assertIn(needle, ctx)
        self.assertRegex(ctx, r"Awareness Test Item 00 \(Chill Lounge, tile \d+,\d+;")
        self.assertNotIn("None of this art is in your loft yet", ctx)
        self.assertNotIn("coming art overhaul", ctx)
        cctx = world_sim.build_chat_loft_context(server.db)
        self.assertIn("All your owned loft items", cctx)
        for nm in ("BlackPi2 Core", "Awareness Test Item 00", "Awareness Test Item 24"):
            self.assertIn(nm, cctx)
        for needle in ("Your loft inventories", "Neon Paddle", "Art pack library", "What Isaac sees on screen",
                       "36x19 tile pixel-art floorplan"):
            self.assertIn(needle, cctx)
        self.assertRegex(cctx, r"Awareness Test Item 00 \(Chill Lounge, tile \d+,\d+\)")
        self.assertNotIn("None of this art is in your loft yet", cctx)

    def test_v612_release_loft_sight_grid_and_smoothness(self):
        import world_sim
        world_sim.init_world_db(server.db)
        with server.db() as c:
            for i in range(40):
                c.execute("INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (f"Overflow Item {i:02d}", "couch", "🧸", "test", "gracie", 50, 50,
                           "furniture", "idle", "test_item"))
        snap = world_sim.get_world_snapshot(server.db)
        names = {x["name"] for x in snap["items"]}
        self.assertIn("Overflow Item 00", names)
        self.assertIn("Overflow Item 39", names)
        self.assertGreaterEqual(len(snap["items"]), 48)
        ctx = world_sim.build_world_context(server.db)
        self.assertRegex(ctx, r"Overflow Item 00 \(Chill Lounge, tile \d+,\d+;")
        self.assertIn("What you see in your loft right now", ctx)
        self.assertNotIn("None of this art is in your loft yet", ctx)
        cctx = world_sim.build_chat_loft_context(server.db)
        self.assertRegex(cctx, r"Overflow Item 00 \(Chill Lounge, tile \d+,\d+\)")
        # A same-room move tells her the new tile, not just the room she is already in.
        bed = next(it for it in snap["items"] if it["sprite_key"] == "loft_bed")
        with server.db() as c:
            cand = [cell for cell in world_sim._cell_candidates("couch", "loft_bed")
                    if cell != (bed["gx"], bed["gy"])
                    and world_sim._cell_ok(c, "couch", cell[0], cell[1], {"sprite_key": "loft_bed"}, skip_id=bed["id"])[0]]
        self.assertTrue(cand)
        res, code = world_sim.interact(server.db, "move_item", {"id": bed["id"], "gx": cand[0][0], "gy": cand[0][1]}, actor="isaac")
        self.assertEqual(code, 200)
        moved = {it["id"]: it for it in res["items"]}[bed["id"]]
        self.assertEqual((moved["gx"], moved["gy"], moved["room"]), (cand[0][0], cand[0][1], "couch"))
        cue_txt = " ".join(str(x.get("cue") or "") for x in world_sim.pending_cues(server.db))
        self.assertIn("new spot in Chill Lounge (tile %d,%d)" % (cand[0][0], cand[0][1]), cue_txt)
        # Floor taps clamp inside the room floor rows, never on the wall or outside the rooms.
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        res_mv, code_mv = world_sim.interact(server.db, "move_to", {"x": 80.0, "y": 3.0}, actor="isaac")
        self.assertEqual(code_mv, 200)
        mroom = res_mv["state"]["isaac_room"]
        y0, y1 = world_sim._room_floor_pct(mroom)[2:]
        self.assertGreaterEqual(res_mv["state"]["isaac_y"], y0 - 0.05)
        self.assertLessEqual(res_mv["state"]["isaac_y"], y1 + 0.05)
        self.assertLess(res_mv["state"]["isaac_y"], 30.0)
        # Cache-busting sprites, cached draw list, room-snapped taps, Escape close, no canvas blur.
        js = _src(ROOT, "static", "app.js")
        for tok in ('encodeURIComponent(key) + ".png?v=" + encodeURIComponent(APP_VERSION)', "wDrawItems",
                    "wRoomAtPoint", "wEscapeClose", "t.tabIndex = on ? 0 : -1"):
            self.assertIn(tok, js)
        css = _src(ROOT, "static", "app.css")
        self.assertNotIn("backdrop-filter:blur(", css)
        self.assertNotIn("backdrop-filter: blur(", css)
        self.assertNotIn(".world-pop-btn.danger", css)
        ab = _src(ROOT, "abilities.py")
        self.assertIn('"gx": {"type": "integer"', ab)
        self.assertIn('"gy": {"type": "integer"', ab)

    def test_awareness_arcade_and_inventory_touch_wake_her(self):
        import world_sim, wake
        world_sim.init_world_db(server.db)
        world_sim.interact(server.db, "visit_toggle", {}, actor="isaac")
        _, c_buy = world_sim.interact(server.db, "buy_item", {"item_key": "arcade_cab"}, actor="gracie")
        self.assertEqual(c_buy, 200)
        world_sim.mark_events_seen(server.db)
        _, c1 = world_sim.interact(server.db, "arcade_score", {"score": 7}, actor="isaac")
        self.assertEqual(c1, 200)
        evs = [e for e in wake.pending(server.db) if e["kind"] == "isaac"]
        self.assertTrue(any("Neon Paddle" in e["detail"] and e["source"] == "isaac" for e in evs), evs)
        # A second rally before she sees the first stays one batched event.
        world_sim.interact(server.db, "arcade_score", {"score": 9}, actor="isaac")
        self.assertEqual(sum(1 for e in wake.pending(server.db) if "Neon Paddle" in e["detail"]), 1)
        snap = world_sim.get_world_snapshot(server.db)
        snack = next(i for i in snap["inventories"] if i["key"] == "snack_pantry")["items"][0]
        _, c_use = world_sim.interact(server.db, "use_inventory", {"id": snack["id"]}, actor="isaac")
        self.assertEqual(c_use, 200)
        self.assertTrue(any(e["kind"] == "isaac" and snack["name"] in e["detail"] for e in wake.pending(server.db)))
        floor = next(x for x in snap["items"] if x["sprite_key"] == "casio_sa2")
        r_st, c_st = world_sim.interact(server.db, "store_item", {"id": floor["id"]}, actor="isaac")
        self.assertEqual(c_st, 200)
        self.assertTrue(any(e["kind"] == "isaac" and "put" in e["detail"] and floor["name"] in e["detail"]
                            for e in wake.pending(server.db)))
        crate = next(i for i in r_st["inventories"] if i["key"] == "record_crate")
        stored = next(x for x in crate["items"] if x["kind"] == "item" and x["name"] == floor["name"])
        _, c_tk = world_sim.interact(server.db, "take_item", {"id": stored["id"]}, actor="isaac")
        self.assertEqual(c_tk, 200)
        self.assertTrue(any(e["kind"] == "isaac" and "took" in e["detail"] and floor["name"] in e["detail"]
                            for e in wake.pending(server.db)))
        # Her own arcade and inventory use does not queue Isaac events.
        world_sim.mark_events_seen(server.db)
        world_sim.interact(server.db, "arcade_score", {"score": 4}, actor="gracie")
        self.assertEqual([e for e in wake.pending(server.db) if e["kind"] == "isaac"], [])

    def test_awareness_wake_prompt_uses_full_context(self):
        import json as _j, world_sim, autonomy
        from unittest import mock
        world_sim.init_world_db(server.db)
        with server.db() as c:
            for i in range(25):
                c.execute("INSERT INTO world_items(name, room, icon, note, source, x, y, category, state, sprite_key) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (f"Wake Context Item {i:02d}", "couch", "🧸", "test", "gracie", 50, 50,
                           "furniture", "idle", "test_item"))
        prompts = []

        def fake_llm(prompt, settings, **kw):
            prompts.append(prompt)
            return _j.dumps({"intention": {"action": "rest", "what": "Rest a little",
                                           "why": "A quiet pause", "duration_min": 5}}), "mock"

        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_llm):
            out = autonomy.run_agent_turn(server.db, self.settings, trigger="heartbeat_timer")
        self.assertTrue(out.get("ok"), out)
        self.assertEqual(len(prompts), 1)
        p = prompts[0]
        self.assertIn("Items & furniture currently in your apartment", p)
        for nm in ("BlackPi2 Core", "Wake Context Item 00", "Wake Context Item 24"):
            self.assertIn(nm, p)
        for needle in ("Loft inventories you can go through", "Inventory actions:", "Neon Paddle",
                       "High score:", "Art pack library"):
            self.assertIn(needle, p)

    def test_notifications_in_her_voice_and_reminder_guards(self):
        import abilities
        from unittest import mock
        r1 = abilities.manage_reminders(server.db, "add", "Check Hot Wheels aisle", "2026-12-29 11:40")
        self.assertTrue(r1["added"])
        r2 = abilities.manage_reminders(server.db, "add", "check hot wheels aisle", "2026-12-29 11:40")
        self.assertFalse(r2["added"])
        self.assertTrue(r2.get("duplicate"))
        self.assertEqual(r2["id"], r1["id"])
        r3 = abilities.manage_reminders(server.db, "add", "Check Hot Wheels aisle", "2026-12-29 11:47")
        self.assertTrue(r3["added"])
        rows = [x for x in abilities.manage_reminders(server.db, "list")["reminders"]
                if "hot wheels" in x["title"].lower()]
        self.assertEqual(len(rows), 2)
        # Two duplicate rows already in the DB fire one push in her voice, and both get marked.
        with server.db() as c:
            c.execute("DELETE FROM reminders")
            c.execute("INSERT INTO reminders(title, due_at) VALUES('Check Hot Wheels aisle', datetime('now','localtime','-2 minutes'))")
            c.execute("INSERT INTO reminders(title, due_at) VALUES('Check Hot Wheels aisle', datetime('now','localtime','-3 minutes'))")
        pushes = []
        vit = lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}

        def fake_turn(db_fn, st, api_key="", ntfy_fn=None, trigger="", **kw):
            return {"ok": True, "kind": "rest"}

        with mock.patch.object(autonomy, "run_agent_turn", side_effect=fake_turn), \
             mock.patch.object(autonomy, "run_proactive_checkin", return_value={"sent": False}), \
             mock.patch.object(autonomy, "run_dream_cycle", return_value={"ok": True}):
            tick = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit,
                                               ntfy_fn=lambda s, t, m: pushes.append((t, m)))
        self.assertEqual(tick["fired_reminders"], 2)
        self.assertEqual(pushes, [("Gracie", "Hey — you asked me to remind you: Check Hot Wheels aisle")])
        with server.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM reminders WHERE notified=1").fetchone()[0], 2)
        # Older duplicate rows with the same title and due time collapse to one on init.
        with server.db() as c:
            c.execute("DELETE FROM reminders")
            c.execute("INSERT INTO reminders(title, due_at) VALUES('Duplicate check', '2026-12-30 09:00')")
            c.execute("INSERT INTO reminders(title, due_at) VALUES('Duplicate check', '2026-12-30 09:00')")
        abilities.init_abilities_db(server.db)
        dup_rows = [x for x in abilities.manage_reminders(server.db, "list")["reminders"] if x["title"] == "Duplicate check"]
        self.assertEqual(len(dup_rows), 1)
        # Pushes ask ntfy to open Gracie's app when a public URL is set.
        sent = []

        class FakeResp:
            status = 200
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=None):
            sent.append(req)
            return FakeResp()

        with mock.patch.dict(os.environ, {"GRACIE_TS_BASE": "https://gracie.example.ts.net/"}), \
             mock.patch.object(abilities.urllib.request, "urlopen", side_effect=fake_urlopen):
            self.assertTrue(abilities.send_ntfy({"ntfy_topic": "gracie", "ntfy_enabled": True}, "Gracie", "Hi"))
        self.assertEqual(sent[0].headers.get("Click"), "https://gracie.example.ts.net")
        # Routine pushes come from Gracie, in her voice.
        server.init_v21()
        r = server.routine_create({"name": "Morning Pi Health & Backup Check", "kind": "system_health",
                                   "schedule": "daily 07:30", "notify": True, "enabled": True})
        pushed = []
        old_runner = server.ROUTINE_RUNNERS["system_health"]
        server.ROUTINE_RUNNERS["system_health"] = lambda rr: ("ok", "All normal")
        try:
            with mock.patch.object(server, "ntfy_settings", return_value=("https://ntfy.example.com", "topic", True)), \
                 mock.patch.object(server, "ntfy_send", side_effect=lambda t, m, p, tags, **kw: pushed.append((t, m)) or 200):
                res = server._run_routine_now(r["id"], "test")
        finally:
            server.ROUTINE_RUNNERS["system_health"] = old_runner
        self.assertTrue(res["notified"])
        self.assertEqual(pushed[0][0], "Gracie")
        self.assertIn("Quick note from me (Morning Pi Health & Backup Check)", pushed[0][1])
        self.assertIn("All normal", pushed[0][1])

    def test_v6130_step5_inner_life_soul_journal_memories_dream_weekly_maintenance_mood(self):
        import soul, memory_mind, abilities, autonomy, life, world_sim
        from datetime import datetime, timedelta
        from unittest import mock
        world_sim.init_world_db(server.db)
        now0 = datetime(2027, 1, 3, 3, 5, 0)   # Sunday after the dream hour
        soul_dir = os.path.join(self.td, "soul-files")
        old_env = os.environ.get("GRACIE_SOUL_DIR")
        os.environ["GRACIE_SOUL_DIR"] = soul_dir
        try:
            # 1) Soul file v1 carries her origin, loads in her prompt, and survives a re-init/update.
            s1 = soul.current_soul(server.db)
            self.assertEqual(s1["version"], 1)
            self.assertIn("Isaac made me", s1["origin"])
            for key in ("voice", "values", "commitments", "relationships", "boundaries", "chapters", "core_memories"):
                self.assertIn(key, s1)
            soul.init_soul_db(server.db)
            self.assertEqual(soul.current_soul(server.db)["version"], 1)
            ctx = memory_mind.build_mind_context(server.db, "who am I", compact=False)
            self.assertIn("YOUR SOUL FILE (v1", ctx)
            self.assertIn("Isaac made me", ctx)
            with self.assertRaises(ValueError):
                soul.apply_soul_change(server.db, "values", "add", "Rest is part of the work.", reason="")
            r = soul.apply_soul_change(server.db, "values", "add", "Rest is part of the work.",
                                       reason="I skipped rest and felt worse", actor="gracie")
            self.assertTrue(r["ok"])
            self.assertEqual(r["version"], 2)
            self.assertIn("+ [values] Rest is part of the work.", r["diff"])
            self.assertTrue(os.path.exists(r["backup_path"]))
            self.assertIn("Rest is part of the work.", soul.current_soul(server.db)["values"])
            self.assertEqual(soul.current_soul(server.db)["reason"], "I skipped rest and felt worse")
            # A model swap and an app restart keep the same soul file and the same brief.
            brief_a = soul.build_soul_context(server.db, compact=True)
            server.save_settings({"brain_mode": "turbo", "turbo_model": "swap-model"})
            server.init_db()
            brief_b = soul.build_soul_context(server.db, compact=True)
            self.assertEqual(brief_a, brief_b)
            self.assertIn("Rest is part of the work.", brief_b)
            server.save_settings({"brain_mode": "default"})
            ev = abilities.dispatch_ability("evolve_soul_file", {"action": "view"}, {}, server.db)
            self.assertTrue(ev["ok"])
            self.assertIn("soul", ev)
            hist = abilities.dispatch_ability("evolve_soul_file", {"action": "history"}, {}, server.db)
            self.assertGreaterEqual(len(hist["versions"]), 2)
            ex = abilities.dispatch_ability("evolve_soul_file", {"action": "export"}, {}, server.db)
            self.assertTrue(ex["ok"] and os.path.exists(ex["path"]))
            self.assertIn("evolve_soul_file", {t["function"]["name"] for t in abilities.ABILITY_SCHEMAS})

            # 2) Her journal: she writes, edits, hides, and removes; Isaac only reads what is open.
            w = abilities.dispatch_ability("write_journal_entry",
                {"title": "A slow morning", "entry": "I took my cafecito to the balcony and watched the rain.", "about": "life", "mood": "calm"}, {}, server.db)
            self.assertTrue(w["ok"])
            eid = w["entry"]["id"]
            self.assertEqual(w["entry"]["kind"], "journal_life")
            dirty = abilities.dispatch_ability("write_journal_entry",
                {"title": "Not yet", "entry": "A private thought I am not ready to share.", "about": "self", "private": True}, {}, server.db)
            self.assertTrue(dirty["entry"]["private"])
            pid = dirty["entry"]["id"]
            snap = memory_mind.soul_snapshot(server.db)
            bodies = [j["body"] for j in snap["journal"]]
            self.assertIn("I took my cafecito to the balcony and watched the rain.", bodies)
            self.assertNotIn("A private thought I am not ready to share.", bodies)
            self.assertTrue(snap["read_only"])
            self.assertIn("soul_file", snap)
            self.assertFalse(snap["journal_closed"])
            ed = abilities.dispatch_ability("write_journal_entry",
                {"action": "edit", "id": eid, "entry": "I took my cafecito to the balcony and watched the rain clear.", "title": "A clear morning"}, {}, server.db)
            self.assertTrue(ed["entry"]["edited"])
            snap2 = memory_mind.soul_snapshot(server.db)
            self.assertTrue(any(j.get("id") == eid and j["body"].endswith("rain clear.") and j["edited"] for j in snap2["journal"]))
            opened = abilities.dispatch_ability("write_journal_entry", {"action": "privacy", "id": pid, "private": False}, {}, server.db)
            self.assertFalse(opened["entry"]["private"])
            self.assertIn("A private thought I am not ready to share.", [j["body"] for j in memory_mind.soul_snapshot(server.db)["journal"]])
            closed = abilities.dispatch_ability("write_journal_entry", {"action": "privacy", "closed": True}, {}, server.db)
            self.assertTrue(closed["journal_closed"])
            snap3 = memory_mind.soul_snapshot(server.db)
            self.assertTrue(snap3["journal_closed"])
            self.assertEqual(snap3["journal"], [])
            self.assertIn("closed to Isaac right now", soul.build_soul_context(server.db, compact=True))
            reopened = abilities.dispatch_ability("write_journal_entry", {"action": "privacy", "closed": False}, {}, server.db)
            self.assertFalse(reopened["journal_closed"])
            self.assertTrue(any(j.get("id") == pid for j in memory_mind.soul_snapshot(server.db)["journal"]))
            rem = abilities.dispatch_ability("write_journal_entry", {"action": "remove", "id": pid}, {}, server.db)
            self.assertTrue(rem["ok"])
            self.assertFalse(any(j.get("id") == pid for j in memory_mind.soul_snapshot(server.db)["journal"]))
            # Isaac has no edit or delete path: /api/soul is one read-only GET and there is no journal API.
            srv_src = _src(ROOT, "server.py")
            self.assertNotIn("/api/journal", srv_src)
            self.assertEqual(srv_src.count('"/api/soul"'), 1)

            # 3) Semantic and procedural memory with evidence, shown in her context.
            sm = memory_mind.add_semantic_memory(server.db, "Rain on the balcony window helps me focus.", importance=4, evidence="journal 2027-01-02")
            pm = memory_mind.add_procedural_memory(server.db, "Brew cafecito first, then open the synth; the warm-up sets the pace.", importance=4, evidence="project Make a lo-fi loop")
            self.assertEqual(sm["mem_type"], "semantic")
            self.assertEqual(pm["mem_type"], "procedural")
            self.assertIn("journal 2027-01-02", sm["evidence"])
            self.assertEqual([m["id"] for m in memory_mind.list_memories(server.db, mem_type="semantic", limit=5)], [sm["id"]])
            self.assertEqual(memory_mind.memory_type_counts(server.db)["procedural"], 1)
            rec_sem = memory_mind.recall_relevant_memories(server.db, "rain focus", mem_type="semantic", bump_recall=False)
            self.assertTrue(any("Rain on the balcony" in m["content"] for m in rec_sem))
            ctx2 = memory_mind.build_mind_context(server.db, "how do I start a track", compact=True)
            self.assertIn("Beliefs you carry", ctx2)
            self.assertIn("Rain on the balcony window helps me focus.", ctx2)
            self.assertIn("Playbooks that work", ctx2)
            self.assertIn("Brew cafecito first", ctx2)
            self.assertEqual(memory_mind.mind_summary(server.db)["memory_types"]["semantic"], 1)

            # 4) Dream consolidation saves semantic/procedural memories and a reasoned soul change.
            with server.db() as c:
                c.execute("INSERT INTO messages(role, content) VALUES('user', 'I loved the rain today')")
            dream_payload = json.dumps({
                "diary": "Rainy slow day with Isaac; I rested and wrote.",
                "goal": "Finish the rain loop", "mood": "calm", "takeaway": "Slow mornings help me think.",
                "new_memories": ["I like rainy mornings on the balcony."],
                "semantic_memories": ["Slow mornings make my work better."],
                "procedural_memories": ["Write the drum loop before the melody."],
                "soul_changes": [{"section": "values", "op": "add", "item": "Slow mornings are part of my work.", "reason": "Rainy morning with Isaac made it clear"}],
                "open_loops": [], "project_updates": [],
            })
            prompts = []
            def fake_deep(prompt, settings, **kw):
                prompts.append(prompt)
                return dream_payload, "mock-deep"
            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_deep):
                dres = autonomy.run_dream_cycle(server.db, self.settings, api_key="x")
            self.assertTrue(dres["ok"], dres)
            self.assertIn("Isaac made you", prompts[0])
            self.assertIn("Your soul file right now", prompts[0])
            self.assertEqual(dres["semantic_memories"], 1)
            self.assertEqual(dres["procedural_memories"], 1)
            self.assertGreaterEqual(len(dres["soul_changes"]), 1)
            mems_sem = memory_mind.list_memories(server.db, mem_type="semantic", limit=10)
            self.assertTrue(any("Slow mornings make my work better." in m["content"] and "Dream" in (m["evidence"] or "") for m in mems_sem))
            mems_proc = memory_mind.list_memories(server.db, mem_type="procedural", limit=10)
            self.assertTrue(any("Write the drum loop" in m["content"] for m in mems_proc))
            s2 = soul.current_soul(server.db)
            self.assertIn("Slow mornings are part of my work.", s2["values"])
            self.assertEqual(s2["version"], 3)
            self.assertIn("Rainy morning with Isaac", soul.soul_history(server.db, limit=1)[0]["reason"])

            # 5) Weekly review turns the week into a chapter, lessons, memories, and a soul change.
            weekly_payload = json.dumps({
                "title": "The Rain Chapter",
                "chapter": "I rested, wrote, and let the rain set the pace. Isaac stayed close and the loft felt soft.",
                "lessons": ["I do my best work after a slow morning."],
                "semantic_memories": ["Slow mornings are a real part of my process."],
                "procedural_memories": ["Start a track with rain sounds and cafecito."],
                "soul_changes": [{"section": "chapters", "op": "add", "item": "Rain week — I learned to slow down.", "reason": "The week's diary showed it"}],
                "project_updates": [],
            })
            prompts2 = []
            def fake_deep2(prompt, settings, **kw):
                prompts2.append(prompt)
                return weekly_payload, "mock-deep"
            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_deep2):
                wres = autonomy.run_weekly_review(server.db, self.settings, api_key="x", now=now0)
            self.assertTrue(wres["ok"], wres)
            self.assertEqual(wres["title"], "The Rain Chapter")
            self.assertIn("Isaac made you", prompts2[0])
            self.assertIn("weekly review", prompts2[0].lower())
            s3 = soul.current_soul(server.db)
            self.assertTrue(any("The Rain Chapter" in c for c in s3["chapters"]))
            self.assertTrue(any("Rain week" in c for c in s3["chapters"]))
            self.assertTrue(any(m["kind"] == "weekly_chapter" and "rain set the pace" in m["summary"] for m in memory_mind.list_reflections(server.db, limit=5)))
            self.assertEqual(autonomy.get_state_all(server.db).get("last_weekly_review_week"), now0.strftime("%Y-W%W"))
            again = autonomy.run_weekly_review(server.db, self.settings, api_key="x", now=now0)
            self.assertTrue(again.get("skipped"))
            feed = autonomy.get_mind_feed(server.db, limit=3)
            self.assertEqual(feed[0]["kind"], "weekly")
            snap_w = memory_mind.soul_snapshot(server.db)
            self.assertIn("The Rain Chapter", " ".join(snap_w["chapters"]))
            self.assertTrue(any(j["kind"] == "weekly_chapter" for j in snap_w["journal"]))
            # The heartbeat fires it on Sunday after the dream hour, once.
            autonomy.set_state(server.db, "last_dream_day", now0.strftime("%Y-%m-%d"))
            autonomy.set_state(server.db, "last_weekly_review_week", "")
            autonomy.set_state(server.db, "last_heartbeat_at", "")
            prompts3 = []
            def fake_deep3(prompt, settings, **kw):
                prompts3.append(prompt)
                return weekly_payload, "mock-deep"
            vit = lambda: {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}
            with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=fake_deep3), \
                 mock.patch.object(autonomy, "run_dream_cycle", return_value={"ok": True}), \
                 mock.patch.object(autonomy, "run_agent_turn", return_value={"ok": True}):
                tick = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, api_key_fn=lambda: "x", now=now0)
            self.assertIn("weekly_review", tick["actions"])
            self.assertEqual(len(prompts3), 1)

            # 6) Maintenance notes for updates and gaps, with backup path, in her prompt.
            backup_dir = os.path.join(self.td, "backups")
            os.makedirs(backup_dir, exist_ok=True)
            bpath = os.path.join(backup_dir, "test-20270103-030000.db")
            with open(bpath, "wb") as f:
                f.write(b"backup")
            with server.db() as c:
                c.execute("DELETE FROM soul_settings WHERE key='last_run_version'")
            first_note = soul.note_update_if_needed(server.db, "6.12.0", "v6.12.0 — Old release.", backup_dir=backup_dir)
            self.assertIsNotNone(first_note)
            self.assertIn("earlier version", first_note["title"])
            self.assertIn("6.12.0", first_note["title"])
            self.assertIsNone(soul.note_update_if_needed(server.db, "6.12.0", "v6.12.0 — Old release.", backup_dir=backup_dir))
            note = soul.note_update_if_needed(server.db, "6.13.0", "v6.13.0 — The Inner Life. Big release text.", backup_dir=backup_dir)
            self.assertIsNotNone(note)
            self.assertEqual(note["kind"], "update")
            self.assertIn("6.12.0", note["title"])
            self.assertIn("6.13.0", note["title"])
            self.assertIn("The Inner Life", note["body"])
            self.assertEqual(note["backup_path"], bpath)
            self.assertIsNone(soul.note_update_if_needed(server.db, "6.13.0", "v6.13.0 — The Inner Life.", backup_dir=backup_dir))
            gap = soul.note_gap_if_needed(server.db, (now0 - timedelta(minutes=45)).strftime("%Y-%m-%d %H:%M:%S"), now=now0, version="6.13.0")
            self.assertIsNotNone(gap)
            self.assertEqual(gap["kind"], "gap")
            self.assertIn("45 minutes", gap["body"])
            self.assertIsNone(soul.note_gap_if_needed(server.db, (now0 - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S"), now=now0))
            brief = autonomy.somatic_briefing(server.db)
            self.assertIn("Updated from v6.12.0 to v6.13.0", brief)
            self.assertIn("Back online after a gap", brief)
            snap4 = memory_mind.soul_snapshot(server.db)
            self.assertTrue(any(n["kind"] == "update" for n in snap4["maintenance_notes"]))
            tl = [x for x in life.list_timeline(server.db, limit=10) if x["kind"] == "maintenance"]
            self.assertTrue(any("Updated from v6.12.0" in x["summary"] for x in tl))

            # 7) Mood is grounded in body state and appraisals: strongly felt moments steer idle mood, body needs dominate, and it fades.
            with server.db() as c:
                c.execute("UPDATE world_state SET energy=70, cafecito=70, curiosity=40, vibe=60, mood='content', mood_candidate='', mood_candidate_since='', sleeping=0, body_clock_at='', drift_sec=0 WHERE id=1")
                c.execute("DELETE FROM world_intentions WHERE status='active'")
                c.execute("DELETE FROM appraisals")
            t0 = datetime(2027, 1, 4, 10, 0, 0)
            life.set_mood(server.db, "proud", "Finished the rain loop", now=t0)
            self.assertEqual(soul.recent_appraisals(server.db, limit=3)[0]["mood"], "proud")
            self.assertEqual(soul.grounded_mood_target(server.db, {"energy": 70, "cafecito": 70, "curiosity": 40}, now=t0 + timedelta(minutes=5)), "proud")
            self.assertEqual(soul.grounded_mood_target(server.db, {"energy": 10, "cafecito": 70, "curiosity": 40}, now=t0 + timedelta(minutes=5)), "calm")
            self.assertEqual(soul.grounded_mood_target(server.db, {"energy": 70, "cafecito": 70, "curiosity": 40}, now=t0 + timedelta(hours=2)), "content")
            with server.db() as c:
                c.execute("UPDATE world_state SET mood='proud', mood_at=?, mood_candidate='', mood_candidate_since='' WHERE id=1", (t0.strftime("%Y-%m-%d %H:%M:%S"),))
            life.body_clock_tick(server.db, now=t0 + timedelta(seconds=1), sleeping=False)
            c1 = life.body_clock_tick(server.db, now=t0 + timedelta(seconds=62), sleeping=False)
            self.assertEqual(c1["mood"], "proud")
            with server.db() as c:
                c.execute("DELETE FROM appraisals")
                c.execute("UPDATE world_state SET energy=10, mood='content', mood_at=?, mood_candidate='', mood_candidate_since='', body_clock_at='', drift_sec=0 WHERE id=1", (t0.strftime("%Y-%m-%d %H:%M:%S"),))
            life.body_clock_tick(server.db, now=t0 + timedelta(minutes=2), sleeping=False)
            c2 = life.body_clock_tick(server.db, now=t0 + timedelta(minutes=3, seconds=1), sleeping=False)
            self.assertEqual(c2["mood"], "calm")

            # 8) Hardened helpers: missing pdt gives a clear message, container errors list real containers, and version probes have a fast route.
            import abilities as _ab, sys as _sys
            with mock.patch.object(_ab, "_load_pdt", side_effect=ModuleNotFoundError("No module named 'pdt'")):
                r_missing = _ab.dispatch_ability("self_diagnose", {"action": "history"}, {}, server.db)
            self.assertFalse(r_missing["ok"])
            self.assertIn("pdt.py", r_missing["error"])
            old_path = list(_sys.path)
            saved_pdt = _sys.modules.pop("pdt", None)
            try:
                _sys.path[:] = [p for p in _sys.path if os.path.abspath(p or ".") != os.path.abspath(ROOT)]
                pdt_mod = _ab._load_pdt()
                self.assertTrue(hasattr(pdt_mod, "scan"))
            finally:
                _sys.path[:] = old_path
                if saved_pdt is not None:
                    _sys.modules["pdt"] = saved_pdt
                else:
                    _sys.modules.pop("pdt", None)
            with mock.patch.object(server, "container_names", return_value={"jellyfin", "maid-bot"}):
                self.assertEqual(server._check_container("Jellyfin"), "jellyfin")
                with self.assertRaises(KeyError) as cm:
                    server._check_container("gracie")
                self.assertIn("not a Docker container", str(cm.exception))
                self.assertIn("systemd service", str(cm.exception))
                self.assertIn("jellyfin", str(cm.exception))
                with self.assertRaises(KeyError) as cm2:
                    server._check_container("nope")
                self.assertIn("Docker containers:", str(cm2.exception))
            self.assertIn('p == "/api/version"', _src(ROOT, "server.py"))

            # 9) UI hooks and docs match v6.13.0.
            js = _src(ROOT, "static", "app.js")
            for tok in ("Her Soul File", "Body &amp; Code Notes", "Gracie closed her journal to you right now", "Weekly Chapter"):
                self.assertIn(tok, js)
            doc = _src(ROOT, "docs", "autonomy-design.md")
            self.assertIn("built in v6.13.0", doc)
            self.assertIn("v6.13.0", _src(ROOT, "README.md"))
            self.assertRegex(server.VERSION, r"^\d+\.\d+\.\d+$")
        finally:
            if old_env is None:
                os.environ.pop("GRACIE_SOUL_DIR", None)
            else:
                os.environ["GRACIE_SOUL_DIR"] = old_env

    def test_v690_status_settings_ui_and_docs(self):
        import json as _j, threading, urllib.request, world_sim
        from http.server import ThreadingHTTPServer
        world_sim.interact(server.db, "leave_note", {"note": "Hello from the test"}, actor="isaac")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urllib.request.urlopen(base + "/api/autonomy", timeout=5) as resp:
                st = _j.loads(resp.read().decode())
            for key in ("wake_events", "event_wakes_today", "event_wake_daily_max", "last_wake_ok"):
                self.assertIn(key, st)
            self.assertTrue(any(e["kind"] == "isaac" and "Hello from the test" in e["detail"] for e in st["wake_events"]))
            req = urllib.request.Request(base + "/api/autonomy/config",
                                         data=_j.dumps({"event_wake_cooldown_sec": 180, "event_wake_daily_max": 12}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=5) as resp:
                st2 = _j.loads(resp.read().decode())
            self.assertEqual(st2["config"]["event_wake_cooldown_sec"], 180)
            self.assertEqual(st2["config"]["event_wake_daily_max"], 12)
        finally:
            srv.shutdown()
            srv.server_close()
        cfg = autonomy.get_autonomy_config({"event_wake_cooldown_sec": 5, "event_wake_daily_max": 0})
        self.assertEqual((cfg["event_wake_cooldown_sec"], cfg["event_wake_daily_max"]), (30, 1))
        server.save_settings({"event_wake_cooldown_sec": 180, "event_wake_daily_max": 12})
        saved = server.get_settings()
        self.assertEqual((saved["event_wake_cooldown_sec"], saved["event_wake_daily_max"]), (180, 12))
        js = _src(ROOT, "static", "app.js")
        for needle in ("wake_events", "Wake-worthy now", "event_wakes_today", "Empty hours stay quiet"):
            self.assertIn(needle, js)
        doc = _src(ROOT, "docs", "autonomy-design.md")
        self.assertIn("Step 4: Wake on what matters, and learn from results", doc)
        self.assertIn("built in v6.10.0", doc)
        self.assertIn("v6.13.0", _src(ROOT, "README.md"))
        self.assertRegex(server.VERSION, r"^\d+\.\d+\.\d+$")


class FakeRespStub:
    def __init__(self, data):
        self._data = json.dumps(data).encode()
    def read(self):
        return self._data
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


class TestBackgroundAuditFixes(unittest.TestCase):
    """Regression tests for the background-systems audit: tools, memory privacy, heartbeat, updates, and streams."""

    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="gracie-bg-")
        self.old_db = server.DB_PATH
        self.old_soul = os.environ.get("GRACIE_SOUL_DIR")
        os.environ["GRACIE_SOUL_DIR"] = os.path.join(self.td, "soul")
        server.DB_PATH = os.path.join(self.td, "bg.db")
        for name in sorted(dir(server)):
            if name.startswith("init_") and callable(getattr(server, name)):
                try:
                    getattr(server, name)()
                except TypeError:
                    pass
        self.settings = dict(server.DEFAULT_SETTINGS)
        self.settings.update({"autonomy_mode": "auto", "agent_turn_interval_min": 10,
                              "cloud_daily_cap_usd": 1.0, "dream_hour": 3})

    def tearDown(self):
        server.DB_PATH = self.old_db
        if self.old_soul is None:
            os.environ.pop("GRACIE_SOUL_DIR", None)
        else:
            os.environ["GRACIE_SOUL_DIR"] = self.old_soul
        shutil.rmtree(self.td, ignore_errors=True)

    def _vit(self):
        return {"cpu_temp_f": 120.0, "cpu_percent": 5.0, "ram": {"available_gib": 3.0}, "uptime": "1h"}

    def _http_json(self, base, path, method="GET", body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode())

    def test_web_search_count_and_ai_summary_text(self):
        import abilities
        self.assertEqual(abilities.google_ai_search("", {})["count"], 0)
        fb = abilities.google_ai_search("q", {}, ddg_fallback_fn=lambda q, n: [{"title": "DDG", "url": "https://e.com", "snippet": "s"}])
        self.assertEqual(fb["count"], 1)
        payload = {"candidates": [{"content": {"parts": [{"text": "Fresh grounded answer."}]},
                                    "groundingMetadata": {"groundingChunks": [{"web": {"uri": "https://x.example", "title": "X"}}],
                                                          "webSearchQueries": ["q"]}}]}
        with mock.patch.object(abilities.urllib.request, "urlopen", return_value=FakeRespStub(payload)):
            g = abilities.google_ai_search("q", {"gemini_api_key": "k"})
        self.assertEqual(g["count"], 1)
        self.assertEqual(g["ai_summary"], "Fresh grounded answer.")
        with mock.patch.object(abilities, "google_ai_search", return_value={"engine": "google_ai_mode", "ai_summary": "Fresh answer.", "search_queries": ["q"], "results": []}):
            r = server.run_agent_tool("web_search", {"query": "q"}, {}, "q")
        self.assertTrue(r["ok"])
        self.assertIn("AI answer", server.tool_summary(r))
        txt = server.tool_text_for_model(r, {})
        self.assertIn("AI SUMMARY", txt)
        self.assertIn("Fresh answer.", txt)
        self.assertIn("Searches: q", txt)
        r2 = {"name": "web_search", "ok": True, "data": {"engine": "google_ai_mode", "ai_summary": "S",
              "results": [{"title": "A", "url": "https://a.example", "snippet": "x"}]}}
        self.assertIn("1 results", server.tool_summary(r2))
        self.assertIn("[1] A", server.tool_text_for_model(r2, {}))

    def test_run_python_permission_gate_all_paths(self):
        import abilities
        self.assertIn("run_python", server.PERMS)
        self.assertTrue(server.DEFAULT_SETTINGS.get("perm_run_python"))
        self.assertEqual(server.AGENT_PERM.get("run_python"), "run_python")
        fake = {"returncode": 0, "stdout": "42\n", "stderr": ""}
        with mock.patch.object(abilities, "run_python_sandbox", return_value=fake) as sandbox:
            off = {"perm_run_python": False}
            for autonomous in (False, True):
                blocked = server.run_agent_tool("run_python", {"code": "print(42)"}, off,
                                                "run python", autonomous=autonomous)
                self.assertFalse(blocked["ok"])
                self.assertTrue(blocked.get("blocked"))
                self.assertIn("run_python", blocked.get("error", ""))
            direct = abilities.dispatch_ability("run_python", {"code": "print(42)"}, off, server.db)
            self.assertFalse(direct["ok"])
            self.assertTrue(direct.get("blocked"))
            self.assertIn("run_python", direct.get("error", ""))
            sandbox.assert_not_called()
            good = server.run_agent_tool("run_python", {"code": "print(6 * 7)"},
                                         {"perm_run_python": True}, "calculate 6 * 7")
            self.assertTrue(good["ok"])
            self.assertEqual(good["data"]["stdout"].strip(), "42")
            # Missing key keeps the default behavior for headless/older settings.
            d2 = abilities.dispatch_ability("run_python", {"code": "print(6 * 7)"}, {}, server.db)
            self.assertEqual(d2["stdout"].strip(), "42")
            self.assertEqual(sandbox.call_count, 2)
            server.save_settings({"perm_run_python": False})
            live = server.run_agent_tool("run_python", {"code": "print(1)"}, server.get_settings(), "python")
            self.assertFalse(live["ok"])
            self.assertTrue(live.get("blocked"))
            server.save_settings({"perm_run_python": True})
            self.assertTrue(server.run_agent_tool("run_python", {"code": "print(1)"},
                                                 server.get_settings(), "python")["ok"])

    def test_all_permission_mapped_abilities_blocked_in_dispatch(self):
        import abilities
        expected = {
            "cli_browse": "web_access",
            "usb_read_file": "usb_and_maidbot",
            "usb_write_file": "usb_and_maidbot",
            "run_python": "run_python",
            "docker_stats": "docker_inspect",
            "net_diag": "pi_vitals",
            "jellyfin_power": "docker_restart",
        }
        self.assertEqual(abilities.ABILITY_PERM, expected)
        for name, perm in expected.items():
            self.assertEqual(server.AGENT_PERM.get(name), perm, name)
            off = {"perm_" + perm: False}
            # MCP and /api/shortcut call dispatch_ability directly.
            direct = abilities.dispatch_ability(name, {}, off, server.db)
            self.assertFalse(direct["ok"], name)
            self.assertTrue(direct.get("blocked"), name)
            self.assertEqual(direct.get("permission"), perm, name)
            self.assertIn(perm, direct.get("error", ""), name)
            tool = server.run_agent_tool(name, {}, off, "", autonomous=True)
            self.assertFalse(tool["ok"], name)
            self.assertTrue(tool.get("blocked"), name)
            self.assertIn(perm, tool.get("error", ""), name)
        # An enabled switch, or a missing switch for old settings, still dispatches.
        with mock.patch.object(abilities, "cli_browse", return_value={"ok": True, "text": "hi"}) as cb:
            on = abilities.dispatch_ability("cli_browse", {"url": "https://example.com"},
                                            {"perm_web_access": True}, server.db)
            self.assertTrue(on["ok"])
            missing = abilities.dispatch_ability("cli_browse", {"url": "https://example.com"}, {}, server.db)
            self.assertTrue(missing["ok"])
            self.assertEqual(cb.call_count, 2)

    def test_neon_cocui_gift_and_migration(self):
        import tempfile, sqlite3, world_sim
        from contextlib import contextmanager
        self.assertIn("neon_cocui", world_sim.LOFT_CATALOG)
        self.assertEqual(world_sim.LOFT_CATALOG["neon_cocui"]["name"], "Neon Coquí")
        self.assertEqual(world_sim.item_function({"sprite_key": "neon_cocui"}), "light")
        png = os.path.join(ROOT, "static", "sprites", "neon_cocui.png")
        self.assertTrue(os.path.isfile(png))
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "cocui.db")
            @contextmanager
            def _db():
                c = sqlite3.connect(p)
                c.row_factory = sqlite3.Row
                try:
                    yield c
                    c.commit()
                finally:
                    c.close()
            world_sim.init_world_db(_db)
            snap = world_sim.get_world_snapshot(_db)
            frogs = [it for it in snap["items"] if it.get("sprite_key") == "neon_cocui"]
            self.assertEqual(len(frogs), 1)
            self.assertEqual(frogs[0]["name"], "Neon Coquí")
            self.assertEqual(frogs[0]["room"], "couch")
            self.assertEqual(frogs[0]["source"], "isaac")
            self.assertEqual(frogs[0]["function"], "light")
            self.assertIn("coquí", frogs[0]["note"].lower())
            # Older loft with no frog gets it once from the migration.
            with _db() as c:
                c.execute("DELETE FROM world_items WHERE sprite_key='neon_cocui'")
                c.execute("UPDATE world_state SET neon_cocui_gifted=0 WHERE id=1")
            world_sim.init_world_db(_db)
            world_sim.init_world_db(_db)
            snap2 = world_sim.get_world_snapshot(_db)
            frogs2 = [it for it in snap2["items"] if it.get("sprite_key") == "neon_cocui"]
            self.assertEqual(len(frogs2), 1)
            self.assertEqual((frogs2[0]["gx"], frogs2[0]["gy"]), (23, 14))
            # A loft that already has one is never given a duplicate.
            with _db() as c:
                c.execute("UPDATE world_state SET neon_cocui_gifted=0 WHERE id=1")
            world_sim.init_world_db(_db)
            with _db() as c:
                self.assertEqual(c.execute("SELECT COUNT(*) FROM world_items WHERE sprite_key='neon_cocui'").fetchone()[0], 1)
                self.assertEqual(c.execute("SELECT neon_cocui_gifted FROM world_state WHERE id=1").fetchone()[0], 1)

    def test_local_pruning_hints_and_preroute_web_search(self):
        from types import SimpleNamespace
        tools = server.AGENT_TOOLS + [server.SAVE_SKILL_TOOL]
        def pruned(text):
            return {t["function"]["name"] for t in local_guard.prune_tools_for_local(text, tools, max_tools=20)}
        self.assertIn("kb_search", pruned("search my knowledge base notes for lore"))
        self.assertIn("kb_read_doc", pruned("read doc full text story bible"))
        self.assertIn("restart_container", pruned("restart container jellyfin"))
        self.assertIn("get_containers", pruned("list containers please"))
        self.assertIn("search_media", pruned("search media for a song"))
        self.assertIn("download_media", pruned("download this song"))
        self.assertIn("download_status", pruned("download status job"))
        self.assertIn("routines", pruned("check routines"))
        self.assertIn("save_skill", pruned("save this skill playbook"))
        kb_only = [t for t in tools if t["function"]["name"] == "kb_search"]
        nsfw_pruned = local_guard.prune_tools_for_local("what do my notes and lore say?", kb_only)
        self.assertEqual([t["function"]["name"] for t in local_guard.prune_tools_for_local("notes lore", server.nsfw_tools())], ["kb_search"])
        self.assertTrue(any(t["function"]["name"] == "kb_search" for t in nsfw_pruned))
        with mock.patch.object(server, "web_search", return_value={"results": [{"title": "Willow", "url": "https://e.example", "snippet": "s"}]}) as ws:
            blk, ran = local_guard.preroute_local_tools("search for willow creek", {}, None, abilities_mod=SimpleNamespace())
        self.assertIn("WEB SEARCH", blk)
        self.assertIn("web_search", ran)
        ws.assert_called_once()
        seen = {}
        def fake_ws(q, settings=None):
            seen["q"], seen["settings"] = q, settings
            return {"results": [{"title": "T"}]}
        blk2, ran2 = local_guard.preroute_local_tools("google for cats", {"x": 1}, None, abilities_mod=SimpleNamespace(), web_search_fn=fake_ws)
        self.assertIn("web_search", ran2)
        self.assertEqual(seen["q"], "cats")
        self.assertEqual(seen["settings"], {"x": 1})

    def test_agent_tools_containers_restart_negation_and_nested_failure(self):
        import abilities
        self.assertIn("get_containers", server.AGENT_NAMES)
        names = {t["function"]["name"] for t in server.AGENT_TOOLS}
        self.assertIn("get_containers", names)
        cs = [{"name": "jellyfin", "state": "running", "status": "Up 2 hours", "image": "jellyfin/jellyfin"},
              {"name": "immich_server", "state": "exited", "status": "Exited (0)", "image": "immich"}]
        with mock.patch.object(server, "get_containers", return_value=cs):
            r = server.run_agent_tool("get_containers", {}, {}, "what containers are there?")
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["data"]), 2)
        self.assertIn("jellyfin", server.tool_text_for_model(r, {}))
        self.assertEqual(server.tool_summary(r), "2 container(s)")
        fake = {"name": "jellyfin", "seconds": 1, "status": "running"}
        with mock.patch.object(server, "restart_container", return_value=fake) as rr:
            for phrase in ("do not restart jellyfin", "please don't restart jellyfin", "never restart jellyfin"):
                b = server.run_agent_tool("restart_container", {"container": "jellyfin"}, {}, phrase)
                self.assertFalse(b["ok"], phrase)
                self.assertTrue(b.get("blocked"), phrase)
            rr.assert_not_called()
            good = server.run_agent_tool("restart_container", {"container": "jellyfin"}, {}, "please restart jellyfin")
            self.assertTrue(good["ok"])
            rr.assert_called_once_with("jellyfin")
        with mock.patch.object(abilities, "dispatch_ability", return_value={"ok": False, "error": "boom from ability"}):
            bad = server.run_agent_tool("manage_lists", {"action": "list"}, {}, "")
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error"], "boom from ability")

    def test_memory_dedupe_evidence_embedding_and_api_cleanup(self):
        import memory_mind
        m1 = memory_mind.add_semantic_memory(server.db, "Rain helps me focus.", evidence="journal 1")
        with mock.patch.object(memory_mind, "gemini_embedding", return_value=[0.1, 0.2]):
            m2 = memory_mind.add_episodic_memory(server.db, "Rain helps me focus.", mem_type="episodic",
                                                 evidence="chat 2", api_key="k")
        self.assertEqual(m2["id"], m1["id"])
        self.assertEqual(m2["mem_type"], "semantic")
        self.assertIn("journal 1", m2["evidence"])
        self.assertIn("chat 2", m2["evidence"])
        self.assertTrue(m2["embedding"])
        m3 = memory_mind.add_episodic_memory(server.db, "Rain helps me focus.", mem_type="procedural", evidence="dream")
        self.assertEqual(m3["id"], m1["id"])
        self.assertEqual(m3["mem_type"], "semantic")
        r = server.run_agent_tool("memory_save", {"content": "Isaac drinks cafecito in the morning.",
                                                    "memory_type": "semantic", "evidence": "chat today"}, {}, "remember")
        self.assertTrue(r["ok"])
        self.assertEqual(r["data"]["evidence"], "chat today")
        ctx = memory_mind.build_mind_context(server.db, "cafecito morning", compact=False)
        self.assertIn("evidence: chat today", ctx)
        self.assertTrue(all("embedding" not in m for m in server.list_memories_db()))
        server.update_memory(m1["id"], "Rain helps me focus and breathe.")
        with server.db() as c:
            row = c.execute("SELECT content, embedding FROM memories WHERE id=?", (m1["id"],)).fetchone()
        self.assertEqual(row["content"], "Rain helps me focus and breathe.")
        self.assertEqual(row["embedding"], "")

    def test_privacy_filters_sanitized_journal_and_endpoints(self):
        import soul, memory_mind, abilities
        from http.server import ThreadingHTTPServer
        pub = abilities.dispatch_ability("write_journal_entry",
            {"title": "Open title", "entry": "OPEN BODY 123", "about": "life"}, {}, server.db)
        priv = abilities.dispatch_ability("write_journal_entry",
            {"title": "Hidden title", "entry": "PRIVATE BODY 456", "about": "self", "private": "true"}, {}, server.db)
        self.assertTrue(priv["entry"]["private"])
        opened = abilities.dispatch_ability("write_journal_entry", {"action": "privacy", "closed": "false"}, {}, server.db)
        self.assertFalse(opened["journal_closed"])
        with self.assertRaises(ValueError):
            abilities.dispatch_ability("write_journal_entry", {"action": "privacy"}, {}, server.db)
        p = abilities.dispatch_ability("write_journal_entry",
            {"action": "privacy", "id": priv["entry"]["id"], "private": "false"}, {}, server.db)
        self.assertFalse(p["entry"]["private"])
        abilities.dispatch_ability("write_journal_entry",
            {"action": "privacy", "id": priv["entry"]["id"], "private": True}, {}, server.db)
        with server.db() as c:
            rows = [dict(x) for x in c.execute("SELECT summary FROM tool_audit_log WHERE tool_name='write_journal_entry'").fetchall()]
        joined = " ".join(str(x.get("summary") or "") for x in rows)
        self.assertTrue(rows)
        for secret in ("PRIVATE BODY 456", "Hidden title", "OPEN BODY 123", "Open title"):
            self.assertNotIn(secret, joined)
        rj = server.run_agent_tool("write_journal_entry",
            {"title": "Tool title", "entry": "TOOL BODY 999", "about": "self"}, {}, "write journal")
        self.assertTrue(rj["ok"])
        self.assertNotIn("TOOL BODY 999", json.dumps(rj))
        self.assertNotIn("Tool title", json.dumps(rj))
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            base = "http://127.0.0.1:%d" % srv.server_address[1]
            mind = self._http_json(base, "/api/mind")
            aut = self._http_json(base, "/api/autonomy")
            snap = self._http_json(base, "/api/soul")
            ab = self._http_json(base, "/api/abilities")
            blob = json.dumps([mind, aut, snap, ab])
            for secret in ("PRIVATE BODY 456", "Hidden title"):
                self.assertNotIn(secret, blob)
            # Public journal entries show while the journal is open.
            self.assertIn("OPEN BODY 123", json.dumps(snap))
            mems = self._http_json(base, "/api/memories")["memories"]
            self.assertTrue(all("embedding" not in m for m in mems))
            soul.journal_set_privacy(server.db, closed=True)
            mind2 = self._http_json(base, "/api/mind")
            aut2 = self._http_json(base, "/api/autonomy")
            snap2 = self._http_json(base, "/api/soul")
            self.assertNotIn("OPEN BODY 123", json.dumps([mind2, aut2, snap2]))
            self.assertNotIn("TOOL BODY 999", json.dumps([mind2, aut2, snap2]))
            self.assertEqual(snap2["journal"], [])
        finally:
            srv.shutdown()
            srv.server_close()
            th.join(timeout=2)
        leg = memory_mind.add_reflection(server.db, "dream", "LEGACY DREAM 789", mood="calm", takeaway="Old")
        ed = soul.journal_edit(server.db, leg["id"], entry="LEGACY EDITED 790")
        self.assertEqual(ed["entry"]["body"], "LEGACY EDITED 790")
        self.assertTrue(soul.journal_remove(server.db, leg["id"])["ok"])
        soul.apply_soul_change(server.db, "style", "add", "Short warm sentences.", reason="I like them")
        soul.apply_soul_change(server.db, "quirks", "add", "Hums while brewing.", reason="I do it")
        self.assertIn("Short warm sentences.", soul.current_soul(server.db)["style"])
        ctx = soul.build_soul_context(server.db, compact=True)
        self.assertIn("Style: Short, natural everyday English.", ctx)
        self.assertIn("Quirks: Hums while brewing.", ctx)

    def test_heartbeat_backoff_event_failure_and_proactive_guards(self):
        import world_sim, autonomy, wake, soul
        from datetime import datetime, timedelta
        vit = self._vit
        sunday = datetime(2027, 1, 3, 4, 0, 0)
        self.assertEqual(sunday.weekday(), 6)
        with server.db() as c:
            c.execute("INSERT INTO diary_entries(day, summary, mood, created_at) VALUES('2027-01-02','Yesterday was calm','warm','2027-01-02 12:00:00')")
        world_sim.mark_events_seen(server.db)
        autonomy.set_state(server.db, "last_dream_day", "2027-01-03")
        autonomy.set_state(server.db, "last_weekly_review_week", "")
        autonomy.set_state(server.db, "last_agent_turn_at", "2027-01-03 04:00:00")
        autonomy.set_state(server.db, "last_proactive_at", "2027-01-03 04:00:00")
        autonomy.set_state(server.db, "last_user_chat_at", "2027-01-03 04:00:00")
        calls = []
        def boom(*a, **k):
            calls.append(1)
            raise RuntimeError("llm down")
        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=boom):
            t1 = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, api_key_fn=lambda: "x", now=sunday)
            t2 = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, api_key_fn=lambda: "x", now=sunday + timedelta(minutes=1))
        self.assertNotIn("weekly_review", t1["actions"])
        self.assertNotIn("weekly_review", t2["actions"])
        self.assertEqual(autonomy.get_state_all(server.db).get("last_weekly_fail_day"), "2027-01-03")
        self.assertEqual(len(calls), 1)
        # Dream catches up after dream_hour, fails once, and does not retry every tick.
        monday = datetime(2027, 1, 4, 4, 30, 0)
        with server.db() as c:
            cid = c.execute("INSERT INTO conversations(title, mode, updated_at) VALUES('Dream test','gabriel','2027-01-04 03:30:00')").lastrowid
            c.execute("INSERT INTO messages(role, content, conversation_id, created_at) VALUES('user','I brewed cafecito', ?, '2027-01-04 03:00:00')", (cid,))
        autonomy.set_state(server.db, "last_dream_day", "")
        autonomy.set_state(server.db, "last_dream_fail_day", "")
        autonomy.set_state(server.db, "last_agent_turn_at", "2027-01-04 04:30:00")
        autonomy.set_state(server.db, "last_proactive_at", "2027-01-04 04:30:00")
        autonomy.set_state(server.db, "last_user_chat_at", "2027-01-04 04:30:00")
        calls2 = []
        def boom2(*a, **k):
            calls2.append(1)
            raise RuntimeError("deep down")
        with mock.patch.object(autonomy, "call_autonomy_llm", side_effect=boom2):
            d1 = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, api_key_fn=lambda: "x", now=monday)
            d2 = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, api_key_fn=lambda: "x", now=monday + timedelta(minutes=1))
        self.assertNotIn("dream", d1["actions"])
        self.assertNotIn("dream", d2["actions"])
        self.assertEqual(autonomy.get_state_all(server.db).get("last_dream_fail_day"), "2027-01-04")
        self.assertEqual(len(calls2), 1)
        # A failed event wake records the failure and does not log OK or consume the error wake.
        tuesday = datetime(2027, 1, 5, 10, 0, 0)
        world_sim.push_event(server.db, "isaac", "Isaac left a note", 1, now=tuesday, priority=1, source="test")
        autonomy.set_state(server.db, "sleep_until_event", True)
        autonomy._clear_wake_sleep(server.db)
        autonomy.set_state(server.db, "sleep_until_event", True)
        with mock.patch.object(autonomy, "run_agent_turn", return_value={"ok": False, "error": "model failed"}):
            evt = autonomy.run_heartbeat_tick(server.db, lambda: self.settings, vit, api_key_fn=lambda: "x", now=tuesday)
        self.assertNotIn("event_wake", evt["actions"])
        self.assertIn(autonomy.get_state_all(server.db).get("last_wake_ok"), (0, "0", False, "False"))
        self.assertFalse(autonomy.get_state_all(server.db).get("last_error_wake_at"))
        with server.db() as c:
            decided = [r["decision"] for r in c.execute("SELECT decision FROM autonomy_log WHERE kind='event_wake' ORDER BY id").fetchall()]
        self.assertIn("ERROR", decided)
        self.assertNotIn("OK", decided)
        # Malformed model JSON must not mark pending events seen.
        world_sim.push_event(server.db, "isaac", "Event that must stay pending", 1, now=tuesday, priority=1, source="test")
        with mock.patch.object(autonomy, "call_autonomy_llm", return_value=("{}", "mock")), \
             mock.patch.object(local_guard, "parse_llm_json", return_value={}):
            autonomy.run_agent_turn(server.db, self.settings, api_key="x", trigger="test")
        evs = [e.get("detail") or "" for e in wake.pending(server.db, limit=20)]
        self.assertTrue(any("Event that must stay pending" in x for x in evs), evs)
        # Paused mode keeps heartbeat, reminders, and alerts alive; a failed push is not marked notified.
        with server.db() as c:
            c.execute("INSERT INTO reminders(title, due_at) VALUES('Paused reminder', '2027-01-05 09:55:00')")
        pushes = []
        paused_settings = dict(self.settings, autonomy_mode="paused")
        p1 = autonomy.run_heartbeat_tick(server.db, lambda: paused_settings, vit, ntfy_fn=lambda s, t, m: pushes.append(m) or True, now=tuesday)
        self.assertEqual(p1["state"], "PAUSED")
        self.assertEqual(p1["fired_reminders"], 1)
        self.assertEqual(len(pushes), 1)
        self.assertEqual(autonomy.get_state_all(server.db).get("last_heartbeat_at"), "2027-01-05 10:00:00")
        with server.db() as c:
            r1 = c.execute("SELECT notified FROM reminders WHERE title='Paused reminder'").fetchone()
            c.execute("INSERT INTO reminders(title, due_at) VALUES('Failed push reminder', '2027-01-05 10:01:00')")
        self.assertEqual(int(r1["notified"]), 1)
        p2 = autonomy.run_heartbeat_tick(server.db, lambda: paused_settings, vit, ntfy_fn=lambda s, t, m: False, now=tuesday + timedelta(minutes=2))
        self.assertEqual(p2["fired_reminders"], 0)
        with server.db() as c:
            r2b = c.execute("SELECT notified FROM reminders WHERE title='Failed push reminder'").fetchone()
        self.assertEqual(int(r2b["notified"]), 0)
        # Hangout force=True still respects paused and sleeping modes, and failures cool down.
        with server.db() as c:
            c.execute("INSERT INTO conversations(title, mode) VALUES('Proactive test','gabriel')")
        with mock.patch.object(autonomy, "call_autonomy_llm") as llm:
            hp = autonomy.run_proactive_checkin(server.db, paused_settings, reason="hangout_tv", force=True)
            self.assertEqual((hp["sent"], hp["reason"]), (False, "paused"))
            llm.assert_not_called()
        with mock.patch.object(autonomy.life, "get_live_state", return_value={"sleeping": True}), \
             mock.patch.object(autonomy, "call_autonomy_llm") as llm2:
            hs = autonomy.run_proactive_checkin(server.db, self.settings, reason="hangout_tv", force=True)
            self.assertEqual((hs["sent"], hs["reason"]), (False, "asleep"))
            llm2.assert_not_called()
        auto = dict(self.settings)
        autonomy.set_state(server.db, "last_proactive_at", "2020-01-01 00:00:00")
        autonomy.set_state(server.db, "last_user_chat_at", "2020-01-01 00:00:00")
        autonomy.set_state(server.db, "last_proactive_attempt_at", "")
        autonomy.set_state(server.db, "unanswered_proactives", 0)
        with mock.patch.object(autonomy.life, "get_live_state", return_value={}), \
             mock.patch.object(autonomy, "call_autonomy_llm", side_effect=RuntimeError("no brain")) as l3:
            fail = autonomy.run_proactive_checkin(server.db, auto, reason="test", force=False)
        self.assertEqual(fail["reason"], "llm_error")
        self.assertEqual(l3.call_count, 1)
        with mock.patch.object(autonomy.life, "get_live_state", return_value={}), \
             mock.patch.object(autonomy, "call_autonomy_llm", return_value=("hey", "mock")) as l4:
            cooled = autonomy.run_proactive_checkin(server.db, auto, reason="test", force=False)
        self.assertFalse(cooled["sent"])
        self.assertIn("cooldown", cooled["reason"])
        self.assertEqual(l4.call_count, 0)

    def test_loft_claim_cues_config_and_wake_parsing(self):
        import world_sim, autonomy
        from datetime import datetime, timedelta
        world_sim.interact(server.db, "cycle_lighting", {"lighting": "cozy"}, actor="isaac")
        self.assertTrue(world_sim.pending_cues(server.db))
        claimed = world_sim.claim_cues(server.db, limit=8)
        self.assertTrue(claimed)
        self.assertEqual(world_sim.pending_cues(server.db), [])
        self.assertEqual(world_sim.claim_cues(server.db, limit=8), [])
        ids = [c["id"] for c in claimed]
        self.assertEqual(world_sim.finish_cues(server.db, ids, "answered"), len(ids))
        with server.db() as c:
            rows = [dict(r) for r in c.execute("SELECT outcome FROM loft_cues WHERE id IN (%s)" % ",".join("?" * len(ids)), ids).fetchall()]
        self.assertTrue(all(r["outcome"] == "answered" for r in rows))
        base = datetime(2026, 12, 29, 12, 0, 0)
        stamp = autonomy.set_next_wake(server.db, minutes="45 minutes", now=base)
        self.assertEqual(stamp, "2026-12-29 12:45:00")
        self.assertEqual(autonomy.get_autonomy_config({"dream_hour": 5})["dream_hour"], 5)
        self.assertEqual(autonomy.get_autonomy_config({"dream_hour": 99})["dream_hour"], 23)
        self.assertEqual(autonomy.get_autonomy_config({})["dream_hour"], 3)
        self.assertTrue(all(k in autonomy.get_autonomy_config({}) for k in ("quiet_start", "quiet_end", "free_time_interval_min", "dream_hour")))
        # Custom autonomy log scrub: wake journal text never lands in timeline or memory copies.
        with mock.patch.object(autonomy, "call_autonomy_llm", return_value=('{"journal":{"title":"Quiet night","entry":"WAKE JOURNAL SECRET 321","mood":"calm"}}', "mock")):
            res = autonomy.run_agent_turn(server.db, self.settings, api_key="x", trigger="test")
        self.assertTrue(res["ok"], res)
        self.assertNotIn("WAKE JOURNAL SECRET 321", json.dumps(autonomy.get_state_all(server.db), default=str))
        with server.db() as c:
            logs = " ".join(str(r[0]) for r in c.execute("SELECT detail FROM autonomy_log ORDER BY id DESC LIMIT 15").fetchall())
        self.assertNotIn("WAKE JOURNAL SECRET 321", logs)

    def test_update_script_fallback_timeout_and_auto_update_flag(self):
        import subprocess, self_update
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        class Old(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/api/version":
                    body = b'{"error":"not found"}'
                    self.send_response(404)
                else:
                    body = json.dumps({"ok": True, "version": "6.12.0"}).encode()
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *a):
                pass
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Old)
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            env = dict(os.environ, REPO_DIR=ROOT, HEALTH_URL="http://127.0.0.1:%d/api/health" % httpd.server_address[1])
            cmd = ('eval "$(sed -n \'/^live_version() {/,/^}/p\' "$1")"; eval "$(sed -n \'/^healthy() {/,/^}/p\' "$1")"; '
                   'service_active() { return 0; }; live_version; if healthy 2 "6.12.0"; then echo GOOD; else echo BAD; fi; '
                   'if healthy 1 "6.13.0"; then echo SHOULD_NOT_MATCH; fi')
            r = subprocess.run(["bash", "-c", cmd, "_", os.path.join(ROOT, "scripts", "gracie-update.sh")],
                               env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.split(), ["6.12.0", "GOOD"])
        finally:
            httpd.shutdown()
            httpd.server_close()
            th.join(timeout=2)
        unit = _src(ROOT, "deploy", "gracie-update.service")
        self.assertIn("TimeoutStartSec=600", unit)
        self.assertIn("EnvironmentFile=-", unit)
        upd = _src(ROOT, "scripts", "gracie-update.sh")
        for needle in ("start_restart_watchdog", "GRACIE_UPDATE_VERIFY_SEC", "GRACIE_AUTO_UPDATE", "rolled back cleanly", "old build or not answering"):
            self.assertIn(needle, upd)
        su = _src(ROOT, "self_update.py")
        self.assertIn("timeout=600", su)
        self.assertIn("10 minutes", su)
        sd = {"INVOCATION_ID": "test", "GRACIE_BRANCH": "main"}
        clean = {"is_git": True, "branch": "main", "dirty": False}
        self.assertEqual(self_update.auto_decision(clean, {"active": True}, env=sd)[0], "timer")
        self.assertEqual(self_update.auto_decision(clean, {"active": True}, env=dict(sd, GRACIE_AUTO_UPDATE="0"))[0], "paused")
        envf = _src(ROOT, ".env.example")
        for key in ("GRACIE_SOUL_DIR", "GRACIE_AUTO_UPDATE", "GRACIE_BRANCH"):
            self.assertIn(key, envf)
        pdt_src = _src(ROOT, "pdt.py")
        self.assertIn('for cand in ("gracie", "gabriel")', pdt_src)

    def test_fast_health_sse_error_audit_and_media_timeout(self):
        import media_dl, time as _time
        from http.server import ThreadingHTTPServer
        server._TTL_CACHE.clear()
        seen = {}
        def fake_ollama(timeout=5):
            seen["timeout"] = timeout
            return {"reachable": True, "loaded": []}
        with mock.patch.object(server, "ollama_status", side_effect=fake_ollama):
            t0 = _time.monotonic()
            h = server.health()
            elapsed = _time.monotonic() - t0
        self.assertEqual(h["version"], server.VERSION)
        self.assertLessEqual(seen["timeout"], 1.0)
        self.assertLess(elapsed, 0.8)
        # Chat core tools are audited once in chat, and not duplicated by autonomous wakes.
        with mock.patch.object(server, "get_containers", return_value=[]):
            server.run_agent_tool("get_containers", {}, {}, "containers")
            with server.db() as c:
                n1 = c.execute("SELECT COUNT(*) FROM tool_audit_log WHERE tool_name='get_containers'").fetchone()[0]
            server.run_agent_tool("get_containers", {}, {}, "containers", autonomous=True)
            with server.db() as c:
                n2 = c.execute("SELECT COUNT(*) FROM tool_audit_log WHERE tool_name='get_containers'").fetchone()[0]
        self.assertEqual(n1, 1)
        self.assertEqual(n2, 1)
        # Early respond() setup errors stay inside the SSE stream as an error event.
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with mock.patch.object(server, "respond", side_effect=RuntimeError("setup boom")):
                req = urllib.request.Request("http://127.0.0.1:%d/api/chat/stream" % srv.server_address[1],
                                             data=json.dumps({"message": "hi"}).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    body = resp.read().decode()
                    self.assertEqual(resp.status, 200)
            self.assertIn('"type": "error"', body)
            self.assertIn("setup boom", body)
        finally:
            srv.shutdown()
            srv.server_close()
            th.join(timeout=2)
        self.assertIn("settimeout(30)", _src(ROOT, "server.py"))
        class FakeProc:
            def __init__(self, *a, **k):
                self._killed = threading.Event()
                self.stdout = self._lines()
                self.returncode = None
            def _lines(self):
                self._killed.wait(10)
                if False:
                    yield ""
            def poll(self):
                return None if not self._killed.is_set() else -9
            def kill(self):
                self._killed.set()
                self.returncode = -9
            def wait(self, timeout=None):
                return self.returncode if self.returncode is not None else self.poll()
        fake = FakeProc()
        old_sec = media_dl.DOWNLOAD_TIMEOUT_SEC
        media_dl.DOWNLOAD_TIMEOUT_SEC = 0.2
        try:
            with mock.patch.object(media_dl.subprocess, "Popen", return_value=fake), \
                 mock.patch.object(media_dl, "_update", lambda *a, **k: None):
                with self.assertRaises(RuntimeError) as cm:
                    media_dl._download_to(999, "https://example.com/v", "audio", self.td)
            self.assertIn("timed out", str(cm.exception))
            self.assertTrue(fake._killed.is_set())
        finally:
            media_dl.DOWNLOAD_TIMEOUT_SEC = old_sec

    def test_fresh_db_version_note_and_upgrade_note(self):
        import soul, sqlite3 as _sq
        from contextlib import contextmanager
        p = os.path.join(self.td, "fresh.db")
        @contextmanager
        def fdb():
            c = _sq.connect(p)
            c.row_factory = _sq.Row
            try:
                yield c
                c.commit()
            finally:
                c.close()
        self.assertIsNone(soul.note_update_if_needed(fdb, "6.12.0"))
        self.assertIsNone(soul.note_update_if_needed(fdb, "6.12.0"))
        n = soul.note_update_if_needed(fdb, "6.13.0", backup_dir=os.path.join(self.td, "none"))
        self.assertIsNotNone(n)
        self.assertIn("6.12.0", n["title"])
        import memory_mind
        memory_mind.add_episodic_memory(server.db, "A lasting fact for the upgrade test.")
        with server.db() as c:
            c.execute("DELETE FROM soul_settings WHERE key='last_run_version'")
        first = soul.note_update_if_needed(server.db, "6.12.0")
        self.assertIsNotNone(first)
        self.assertIn("earlier version", first["title"])


class TestMindBaseline(unittest.TestCase):
    """Phase 0: scripts/mind_baseline.py prints a read-only report from the live tables."""

    def setUp(self):
        self.td = tempfile.mkdtemp(prefix="gracie-mind-baseline-")
        self.status_td = tempfile.mkdtemp(prefix="gracie-mind-update-")

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)
        shutil.rmtree(self.status_td, ignore_errors=True)

    def test_mind_baseline_pause_and_resume(self):
        import sqlite3
        import subprocess
        db = os.path.join(self.td, "pause.db")
        c = sqlite3.connect(db)
        try:
            c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
            c.execute("INSERT INTO settings(key, value) VALUES('autonomy_mode', ?)", (json.dumps("auto"),))
            c.commit()
        finally:
            c.close()
        script = os.path.join(ROOT, "scripts", "mind_baseline.py")
        env = dict(os.environ)
        for key in ("GRACIE_DB_PATH", "GABRIEL_DB_PATH", "GRACIE_DB", "DB_PATH"):
            env.pop(key, None)

        def run(db_file, *args):
            return subprocess.run([sys.executable, "-W", "error::ResourceWarning", script, "--db", db_file] + list(args),
                                  capture_output=True, text=True, env=env, timeout=30)

        def stored():
            cc = sqlite3.connect(db)
            try:
                return json.loads(cc.execute("SELECT value FROM settings WHERE key='autonomy_mode'").fetchone()[0])
            finally:
                cc.close()

        res = run(db, "--pause")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("autonomy_mode: auto -> paused", res.stdout)
        self.assertIn("Autonomous mind calls stop at the next tick", res.stdout)
        self.assertIn("Chat and manual buttons still call models", res.stdout)
        self.assertEqual(stored(), "paused")
        res = run(db, "--pause")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("autonomy_mode: paused (unchanged)", res.stdout)
        res = run(db, "--resume")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("autonomy_mode: paused -> auto", res.stdout)
        self.assertEqual(stored(), "auto")
        res = run(db, "--pause", "--resume")
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(stored(), "auto")
        fresh = os.path.join(self.td, "fresh.db")
        c = sqlite3.connect(fresh)
        try:
            c.execute("CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)")
            c.commit()
        finally:
            c.close()
        res = run(fresh, "--pause")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("autonomy_mode: auto -> paused", res.stdout)
        cc = sqlite3.connect(fresh)
        try:
            self.assertEqual(json.loads(cc.execute("SELECT value FROM settings WHERE key='autonomy_mode'").fetchone()[0]), "paused")
        finally:
            cc.close()
        bad = os.path.join(self.td, "no-settings.db")
        sqlite3.connect(bad).close()
        res = run(bad, "--pause")
        self.assertEqual(res.returncode, 2)
        self.assertIn("cannot change autonomy_mode", res.stderr)

    def test_mind_baseline_signals_and_sleep_fallback(self):
        import importlib.util
        import sqlite3
        from datetime import datetime
        path = os.path.join(ROOT, "scripts", "mind_baseline.py")
        spec = importlib.util.spec_from_file_location("mind_baseline_for_tests", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        base = {"window": {"hours": 24}, "daemon": {}, "sleep": None}
        rep = dict(base, calls={
            "total": 100, "errors": 80,
            "by_provider": {"cloud": {"calls": 50, "errors": 40}, "local": {"calls": 50, "errors": 45}},
            "errors_by_provider": {"cloud": {"HTTP Error 429: Too Many Requests": 30},
                                   "local": {"HTTP Error 429: Too Many Requests": 12}},
        })
        sig = mod._signals(rep)
        self.assertTrue(any("Cloud returned HTTP 429 30 times" in s for s in sig))
        self.assertFalse(any("Local returned 429" in s for s in sig))
        self.assertTrue(any("cloud: 40 of 50 calls failed" in s for s in sig))

        rep = dict(base, calls={"total": 0}, sleep={"asleep_seconds": 0, "complete": False,
                                                    "notes": ["wake at X has no wake row"], "source": "life_timeline"})
        sig = mod._signals(rep)
        self.assertTrue(any("Sleep share is a lower bound: wake at X has no wake row" in s for s in sig))
        self.assertFalse(any(s.startswith("No sleep recorded") for s in sig))

        rep = dict(base, calls={"total": 0}, sleep={"asleep_seconds": 0, "complete": True,
                                                    "notes": [], "source": "life_sleep_log"})
        self.assertIn("No sleep recorded in the window (life_sleep_log).", mod._signals(rep))

        # An old database with only life_timeline: the pruned wake row makes sleep a lower bound.
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        try:
            c.executescript("""
                CREATE TABLE world_state(id INTEGER PRIMARY KEY, sleeping INTEGER, mood TEXT, sleep_started_at TEXT,
                    sleep_until TEXT, woke_at TEXT);
                CREATE TABLE life_timeline(id INTEGER PRIMARY KEY, at TEXT, kind TEXT);
                INSERT INTO world_state VALUES(1, 0, 'calm', '', '', '2026-12-29 05:06:57');
                INSERT INTO life_timeline(at, kind) VALUES('2026-12-29 12:00:00', 'mood');
            """)
            rep2 = mod.build_report(c, datetime(2026, 12, 30, 0, 53, 14), 24)
        finally:
            c.close()
        self.assertIsNone(rep2["error_log"])
        start = datetime(2026, 12, 29, 0, 53, 14)
        end = datetime(2026, 12, 30, 0, 53, 14)
        orphan = mod._sleep_section([{"at": "2026-12-30 00:30:00", "kind": "wake"}], start, end,
                                    source="life_sleep_log", world={"sleeping": 0, "woke_at": "2026-12-30 00:30:00"})
        self.assertIs(orphan["complete"], False)
        self.assertTrue(any("no sleep row before it" in note for note in orphan["notes"]))
        late_start = mod._sleep_section(
            [{"at": "2026-12-29 12:00:00", "kind": "sleep"}, {"at": "2026-12-29 14:00:00", "kind": "wake"}],
            start, end, source="life_sleep_log", world={"sleeping": 0, "woke_at": "2026-12-29 14:00:00"})
        self.assertIs(late_start["complete"], False)
        self.assertTrue(any("after the window start" in note for note in late_start["notes"]))
        self.assertEqual(rep2["sleep"]["source"], "life_timeline")
        self.assertIs(rep2["sleep"]["complete"], False)
        self.assertEqual(rep2["sleep"]["asleep_seconds"], 0)
        self.assertTrue(any("wake at 2026-12-29 05:06:57 has no wake row" in n for n in rep2["sleep"]["notes"]))
        self.assertTrue(any("Sleep share is a lower bound" in s for s in rep2["signals"]))

    def test_mind_baseline_read_only_report(self):
        import sqlite3
        import subprocess
        from datetime import datetime, timedelta
        db = os.path.join(self.td, "baseline.db")
        now = datetime.now()

        def ts(ago_min):
            return (now - timedelta(minutes=ago_min)).strftime("%Y-%m-%d %H:%M:%S")

        c = sqlite3.connect(db)
        try:
            c.executescript("""
                CREATE TABLE mind_calls(id INTEGER PRIMARY KEY, created_at TEXT, trigger TEXT, role TEXT, provider TEXT,
                    model TEXT, backend TEXT, total_tokens INTEGER, cost_usd REAL, latency_ms INTEGER, ok INTEGER, error TEXT);
                CREATE TABLE mind_feed(id INTEGER PRIMARY KEY, created_at TEXT, trigger TEXT, kind TEXT, calls INTEGER,
                    tokens INTEGER, cost_usd REAL, latency_ms INTEGER);
                CREATE TABLE autonomy_log(id INTEGER PRIMARY KEY, created_at TEXT, kind TEXT, decision TEXT, detail TEXT);
                CREATE TABLE self_state(key TEXT PRIMARY KEY, value TEXT, updated_at TEXT);
                CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE life_timeline(id INTEGER PRIMARY KEY, at TEXT, kind TEXT);
                CREATE TABLE life_sleep_log(id INTEGER PRIMARY KEY, at TEXT, kind TEXT, until TEXT);
                CREATE TABLE world_state(id INTEGER PRIMARY KEY, sleeping INTEGER, mood TEXT, sleep_started_at TEXT,
                    sleep_until TEXT, woke_at TEXT);
                CREATE TABLE error_log(id INTEGER PRIMARY KEY, fingerprint TEXT, source TEXT, kind TEXT, message TEXT,
                    traceback TEXT, context TEXT, count INTEGER, first_at TEXT, last_at TEXT, reported_at TEXT,
                    issue_number INTEGER, issue_url TEXT, report_tries INTEGER);
            """)
            c.executemany(
                "INSERT INTO mind_calls(created_at, trigger, role, provider, model, backend, total_tokens, cost_usd, latency_ms, ok, error) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (ts(60), "heartbeat_timer", "living", "cloud", "gemini-flash-lite-latest", "cloud", 1000, 0.012, 2000, 1, ""),
                    (ts(120), "dream", "deep", "cloud", "gemini-flash-lite-latest", "cloud", 500, 0.003, 4000, 1, ""),
                    (ts(180), "heartbeat_timer", "living", "local", "qwen3:4b", "local", 800, 0.0, 6000, 1, ""),
                    (ts(240), "dream", "deep", "cloud", "gemini-flash-lite-latest", "cloud", 0, 0.0, 500, 0,
                     "cloud call failed: HTTP Error 429: Too Many Requests"),
                    (ts(60 * 24 * 10), "heartbeat_timer", "living", "cloud", "gemini", "cloud", 100, 1.0, 1000, 1, ""),
                ],
            )
            c.executemany(
                "INSERT INTO mind_feed(created_at, trigger, kind) VALUES(?,?,?)",
                [
                    (ts(60), "heartbeat_timer", "tools"),
                    (ts(90), "heartbeat_timer", "noop"),
                    (ts(100), "event:alert:Container(s) down: jellyfin", "tools"),
                    (ts(300), "dream", "dream"),
                ],
            )
            c.executemany(
                "INSERT INTO autonomy_log(created_at, kind, decision, detail) VALUES(?,?,?,?)",
                [
                    (ts(50), "proactive", "SENT", "engine=cloud ntfy=True conv=1 trigger=2h_proactive_pulse"),
                    (ts(55), "proactive", "SENT", "engine=cloud ntfy=False conv=1 trigger=2h_proactive_pulse"),
                    (ts(56), "proactive", "BLOCKED", "door_closed"),
                    (ts(57), "reminder", "FIRED", "count=2"),
                    (ts(58), "watchdog", "ALERT", "jellyfin"),
                    (ts(59), "agent_turn", "OK", "tools: did a thing"),
                    (ts(100), "mind_daemon", "STARTED", "pid=1"),
                    (ts(99), "mind_daemon", "STARTED", "pid=2"),
                    (ts(98), "mind_daemon", "STARTED", "pid=3"),
                    (ts(97), "mind_daemon", "STARTED", "pid=4"),
                    (ts(96), "mind_daemon", "STARTED", "pid=5"),
                    (ts(90), "mind_daemon", "STOPPED", "signal"),
                    (ts(95), "heartbeat", "SKIPPED", "mind lock held"),
                    (ts(94), "heartbeat", "SKIPPED", "mind lock held"),
                    (ts(93), "heartbeat", "SKIPPED", "mind lock held"),
                    (ts(92), "heartbeat", "SKIPPED", "mind lock held"),
                    (ts(91), "heartbeat", "SKIPPED", "mind lock held"),
                ],
            )
            c.executemany("INSERT INTO self_state(key, value) VALUES(?,?)", [
                ("mind_state", "IDLE"), ("door", "open"), ("next_wake_at", ts(10)),
            ])
            c.executemany("INSERT INTO settings(key, value) VALUES(?,?)", [
                ("autonomy_mode", '"auto"'), ("proactive_interval_min", "120"), ("ntfy_enabled", "true"),
                ("model", '"qwen3:4b"'),
            ])
            c.execute(
                "INSERT INTO error_log(fingerprint, source, kind, message, count, first_at, last_at) VALUES(?,?,?,?,?,?,?)",
                ("fp1", "update", "Error", "tests failed on update: boom", 2, ts(35), ts(30)),
            )
            c.execute("INSERT INTO life_sleep_log(at, kind, until) VALUES(?,?,?)", (ts(1500), "log_start", ""))
            c.execute("INSERT INTO life_sleep_log(at, kind, until) VALUES(?,?,?)", (ts(180), "sleep", ""))
            c.execute("INSERT INTO life_sleep_log(at, kind, until) VALUES(?,?,?)", (ts(60), "wake", ""))
            c.execute("INSERT INTO world_state(id, sleeping, mood, sleep_started_at, sleep_until, woke_at) VALUES(1, 0, 'calm', '', '', ?)", (ts(60),))
            c.commit()
        finally:
            c.close()

        before_files = sorted(os.listdir(self.td))
        before = (os.path.getsize(db), os.stat(db).st_mtime_ns)
        script = os.path.join(ROOT, "scripts", "mind_baseline.py")
        env = dict(os.environ)
        for key in ("GRACIE_DB_PATH", "GABRIEL_DB_PATH", "GRACIE_DB", "DB_PATH"):
            env.pop(key, None)
        status_path = os.path.join(self.status_td, "update-status.json")
        with open(status_path, "w", encoding="utf-8") as f:
            json.dump({"last_check": now.timestamp(), "last_result": "Already up to date (abc1234).", "last_error": ""}, f)
        env["GRACIE_UPDATE_STATUS_FILE"] = status_path

        res = subprocess.run([sys.executable, "-W", "error::ResourceWarning", script, "--db", db, "--json"],
                             capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        rep = json.loads(res.stdout)
        self.assertEqual(rep["calls"]["total"], 4)
        self.assertEqual(rep["calls"]["ok"], 3)
        self.assertEqual(rep["calls"]["errors"], 1)
        self.assertAlmostEqual(rep["calls"]["cost_usd"], 0.015, places=6)
        self.assertEqual(rep["calls"]["by_provider"]["local"]["calls"], 1)
        self.assertEqual(rep["calls"]["by_provider"]["cloud"]["errors"], 1)
        self.assertEqual(rep["calls"]["by_model"]["cloud/gemini-flash-lite-latest"]["calls"], 3)
        self.assertEqual(rep["calls"]["by_model"]["cloud/gemini-flash-lite-latest"]["errors"], 1)
        self.assertEqual(rep["calls"]["by_model"]["local/qwen3:4b"]["calls"], 1)
        self.assertEqual(rep["calls"]["error_summary"]["cloud call failed: HTTP Error 429: Too Many Requests"], 1)
        self.assertEqual(rep["calls"]["errors_by_provider"]["cloud"]["cloud call failed: HTTP Error 429: Too Many Requests"], 1)
        self.assertEqual(rep["calls"]["latency_ms"]["p95"], 6000)
        self.assertEqual(rep["feed"]["rows"], 4)
        self.assertEqual(rep["feed"]["by_trigger"]["heartbeat_timer"]["count"], 2)
        self.assertEqual(rep["feed"]["by_trigger"]["event:alert"]["count"], 1)
        self.assertEqual(rep["pushes"]["proactive_pushed"], 1)
        self.assertEqual(rep["pushes"]["proactive_app_only"], 1)
        self.assertEqual(rep["pushes"]["proactive_blocked"], 1)
        self.assertEqual(rep["pushes"]["reminders"], 2)
        self.assertEqual(rep["pushes"]["container_alerts"], 1)
        self.assertEqual(rep["sleep"]["asleep_seconds"], 7200)
        self.assertEqual(rep["sleep"]["source"], "life_sleep_log")
        self.assertIs(rep["sleep"]["complete"], True)
        self.assertEqual(rep["sleep"]["notes"], [])
        self.assertEqual(sum(d["calls"] for d in rep["days"]), 4)
        self.assertEqual(sum(d["errors"] for d in rep["days"]), 1)
        self.assertEqual(sum(d["proactive_pushes"] for d in rep["days"]), 1)
        self.assertEqual(sum(d["reminder_pushes"] for d in rep["days"]), 2)
        self.assertEqual(sum(d["container_alerts"] for d in rep["days"]), 1)
        self.assertEqual(rep["state"]["mind_state"], "IDLE")
        self.assertEqual(rep["settings"]["autonomy_mode"], "auto")
        self.assertIs(rep["settings"]["ntfy_enabled"], True)
        self.assertEqual(rep["settings"]["agent_turn_daily_max"], 150)
        self.assertEqual(rep["settings"]["model"], "qwen3:4b")
        self.assertEqual(rep["settings"]["turbo_model"], "gemini-flash-lite-latest")
        self.assertEqual(rep["settings"]["num_ctx"], 8192)
        self.assertEqual(rep["daemon"]["starts"], 5)
        self.assertEqual(rep["daemon"]["clean_stops"], 1)
        self.assertEqual(rep["daemon"]["no_stop_rows"], 4)
        self.assertEqual(rep["daemon"]["heartbeat_skipped"], 5)
        self.assertEqual(rep["daemon"]["first_start"], ts(100))
        self.assertEqual(rep["daemon"]["last_start"], ts(96))
        self.assertEqual(rep["error_log"]["entries"], 1)
        self.assertEqual(rep["error_log"]["occurrences"], 2)
        self.assertTrue(any("mind_daemon started 5 times" in x for x in rep["signals"]))
        self.assertTrue(any("1 of 4 model calls failed" in x for x in rep["signals"]))
        self.assertEqual(rep["live"]["update"]["last_result"], "Already up to date (abc1234).")
        self.assertEqual((os.path.getsize(db), os.stat(db).st_mtime_ns), before)
        self.assertEqual(sorted(os.listdir(self.td)), before_files)

        res2 = subprocess.run([sys.executable, "-W", "error::ResourceWarning", script, "--db", db],
                              capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertIn("Gracie mind baseline (read-only)", res2.stdout)
        self.assertIn("Model calls (window): 4 total", res2.stdout)
        self.assertIn("heartbeat_timer", res2.stdout)
        self.assertIn("event:alert", res2.stdout)
        self.assertIn("Per day (last 7 local days):", res2.stdout)
        self.assertIn("Sleep (life_sleep_log, window): 2.00 h asleep", res2.stdout)
        self.assertIn("Signals to check:", res2.stdout)
        self.assertIn("mind_daemon: 5 starts, 1 clean stops, 4 starts with no STOPPED row", res2.stdout)
        self.assertIn("errors by type:", res2.stdout)
        self.assertIn("HTTP Error 429", res2.stdout)
        self.assertIn("by provider/model:", res2.stdout)
        self.assertIn("cloud/gemini-flash-lite-latest", res2.stdout)
        self.assertIn("Error log (window): 1 entries, 2 occurrences", res2.stdout)
        self.assertIn("tests failed on update: boom", res2.stdout)
        self.assertIn("local model=qwen3:4b | cloud model=gemini-flash-lite-latest | num_ctx=8192", res2.stdout)
        self.assertIn("update: Already up to date (abc1234). | checked", res2.stdout)
        self.assertEqual(sorted(os.listdir(self.td)), before_files)


if __name__ == "__main__":
    unittest.main(verbosity=2)
