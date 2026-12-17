"""Browser tests for Dashboard v0.2: Simulation Lab modal, Browser Preview,
Engine Live tab and the Nemotron AI Insights panel.

The AI tests use a small *fake* llama-server (below) that answers like the real
llama.cpp server (same endpoints, CORS echo). That checks the dashboard's side:
states, request shape, bounded payload, safe rendering and failure handling.
It does NOT prove the real model works; that is a separate, manual test
against the real Nemotron runtime (see dashboard/README.md).

Requirements (tests only): pip install websockets==15.0.1 playwright
                           python -m playwright install chromium
Run from the dashboard folder:
    python -m unittest -v tests.test_lab_browser
"""
from __future__ import annotations

import http.server
import json
import threading
import time
import unittest

import tests.test_browser_integration as base
from tests.test_browser_integration import EngineProcess, SKIP_REASON, free_port, wait_until



class FakeLlamaServer:
    """Answers /health and /v1/chat/completions like llama-server (CORS: echo Origin)."""

    def __init__(self, mode="good"):
        self.mode = mode
        self.requests: list[dict] = []
        self.health_hits = 0
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _cors(self):
                origin = self.headers.get("Origin")
                if origin:
                    self.send_header("Access-Control-Allow-Origin", origin)
                    self.send_header("Vary", "Origin")

            def do_OPTIONS(self):
                self.send_response(204)
                self._cors()
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()

            def _json(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self._cors()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/health":
                    outer.health_hits += 1
                    if outer.mode == "loading":
                        self._json(503, {"error": {"message": "Loading model"}})
                    else:
                        self._json(200, {"status": "ok"})
                else:
                    self._json(404, {})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                outer.requests.append(body)
                if outer.mode == "badjson":
                    content = "Sure! Here is your summary: heart rate went up."
                elif outer.mode == "html":
                    content = json.dumps({
                        "summary": "<img src=x onerror=\"window.__pwned=1\">Heart rate rose.",
                        "observations": ["<b>bold?</b>", "SpO2 stayed near 97%."],
                        "data_limitations": ["Only 60 seconds of data."],
                    })
                elif outer.mode == "error":
                    self._json(500, {"error": {"message": "boom"}})
                    return
                else:
                    content = json.dumps({
                        "summary": "Heart rate stayed between 80 and 84 bpm.",
                        "observations": ["SpO2 was steady.", "Respiratory rate varied by 1 breath/min."],
                        "data_limitations": ["The window is only 60 seconds."],
                    })
                self._json(200, {
                    "choices": [{"message": {"role": "assistant", "content": content}}],
                    "usage": {"prompt_tokens": 321, "completion_tokens": 45},
                })

        self.port = free_port()
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@unittest.skipIf(SKIP_REASON is not None, SKIP_REASON or "")
class SimulationLabTests(base.DashboardBrowserTests):
    # Re-use setUpClass/setUp/tearDown and helpers from the v0.1 tests, but do
    # not re-run the v0.1 test methods here (the module is referenced as `base`,
    # not imported by class name, so unittest does not collect it twice).
    for _name in [n for n in dir(base.DashboardBrowserTests) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def assert_no_page_errors(self):
        self.assertEqual(self.page_errors, [], "JavaScript errors on the page")
        # Chrome logs every refused or failed network request (Engine or model
        # down, the fake server's HTTP 500) as a console error. Those are the
        # situations being tested, not page faults.
        other = [e for e in self.console_errors
                 if "WebSocket" not in e and not e.startswith("Failed to load resource")]
        self.assertEqual(other, [], "console errors")

    def open_page(self, ws_port, ai_url=None):
        url = f"http://127.0.0.1:{self.http_port}/index.html?ws=ws://127.0.0.1:{ws_port}"
        if ai_url:
            url += f"&ai={ai_url}"
        self.page.goto(url)
        self.page.wait_for_function("() => window.__lab && window.__dashboard")

    def lab_open(self):
        return self.page.evaluate("() => document.getElementById('lab').open")

    def preview(self):
        return self.page.evaluate("() => window.__lab.previewState()")

    def ai(self):
        return self.page.evaluate("() => window.__lab.aiState()")

    # ---- modal behaviour ---------------------------------------------------

    def test_modal_open_close_focus_and_scroll_lock(self):
        self.open_page(free_port())
        start_url = self.page.url
        self.page.click("#open-lab")
        self.assertTrue(self.lab_open())
        self.assertEqual(self.page.url, start_url, "opening the Lab must not navigate")
        self.assertTrue(self.page.evaluate("() => document.documentElement.classList.contains('modal-open')"))
        self.assertTrue(self.page.evaluate("() => document.getElementById('lab').contains(document.activeElement)"))
        self.assertEqual(self.page.evaluate("() => document.activeElement.id"), "tab-preview")

        # Keyboard: arrows move between tabs.
        self.page.keyboard.press("ArrowRight")
        self.assertEqual(self.page.evaluate("() => document.activeElement.id"), "tab-engine")
        self.assertFalse(self.page.is_hidden("#panel-engine"))
        self.assertTrue(self.page.is_hidden("#panel-preview"))
        self.page.keyboard.press("ArrowLeft")

        # Escape closes and returns focus to the button that opened it.
        self.page.keyboard.press("Escape")
        self.assertFalse(self.lab_open())
        self.assertEqual(self.page.evaluate("() => document.activeElement.id"), "open-lab")
        # The scroll lock is released in the dialog's "close" event, which the
        # browser fires asynchronously just after Escape.
        wait_until(lambda: not self.page.evaluate("() => document.documentElement.classList.contains('modal-open')"),
                   2, message="scroll lock released")

        # Close button.
        self.page.click("#open-lab")
        self.page.click("#lab-close")
        self.assertFalse(self.lab_open())

        # Backdrop click (outside the frame) closes; a click inside does not.
        self.page.click("#open-lab")
        self.page.click("#panel-preview .synthetic-banner")
        self.assertTrue(self.lab_open())
        self.page.mouse.click(5, 5)
        self.assertFalse(self.lab_open())

        # Tab key stays inside the modal (native <dialog> makes the page behind inert).
        self.page.click("#open-lab")
        for _ in range(25):
            self.page.keyboard.press("Tab")
            self.assertTrue(self.page.evaluate(
                "() => document.getElementById('lab').contains(document.activeElement) || document.activeElement === document.body"))
        self.assert_no_page_errors()

    def test_modal_layout_at_common_desktop_sizes(self):
        self.open_page(free_port())
        for w, h in [(1366, 768), (1920, 1080), (1280, 720), (1024, 768)]:
            self.page.set_viewport_size({"width": w, "height": h})
            self.page.click("#open-lab")
            box = self.page.evaluate("""() => { const r = document.getElementById('lab').getBoundingClientRect();
                return {l: r.left, t: r.top, r: r.right, b: r.bottom}; }""")
            self.assertGreaterEqual(box["l"], 0)
            self.assertGreaterEqual(box["t"], 0)
            self.assertLessEqual(box["r"], w)
            self.assertLessEqual(box["b"], h)
            self.page.keyboard.press("Escape")

    # ---- Browser Preview ----------------------------------------------------

    def test_preview_controls_and_separation_from_engine(self):
        # No Engine on this port: the main page must stay Disconnected while the
        # preview runs, proving preview data never feeds the Engine Live view.
        self.open_page(free_port())
        self.page.click("#open-lab")
        self.assertEqual(self.preview()["state"], "stopped")

        self.page.check('input[name="preview-scenario"][value="deteriorating"]')
        self.page.click("#pv-start")
        self.assertEqual(self.preview()["state"], "running")
        self.assertTrue(self.page.is_disabled('input[name="preview-scenario"][value="normal"]'))
        time.sleep(1.5)
        t1 = self.preview()["elapsed"]
        self.assertGreater(t1, 0.8)
        self.assertEqual(self.preview()["scenario"], "deteriorating")

        self.page.click("#pv-pause")
        self.assertEqual(self.preview()["state"], "paused")
        p1 = self.preview()["elapsed"]
        time.sleep(0.8)
        self.assertEqual(self.preview()["elapsed"], p1, "paused preview must not advance")
        self.assertEqual(self.page.inner_text("#pv-start"), "Resume")

        self.page.click("#pv-start")
        time.sleep(0.6)
        self.assertGreater(self.preview()["elapsed"], p1)

        self.page.click("#pv-stop")
        self.assertEqual(self.preview()["state"], "stopped")
        self.assertFalse(self.page.is_disabled('input[name="preview-scenario"][value="normal"]'))

        self.page.click("#pv-reset")
        self.assertEqual(self.preview()["elapsed"], 0)
        self.assertEqual(self.preview()["historyLength"], 1)

        # Speed: 30x runs 30 preview steps per 100 ms tick.
        self.page.select_option("#pv-speed", "30")
        self.page.click("#pv-start")
        time.sleep(5)
        state = self.preview()
        self.assertGreater(state["elapsed"], 100, f"30x for 5 s should pass 100 s of preview time ({state['elapsed']})")
        latest = state["latest"]
        for key in ("heart_rate", "spo2", "temperature", "resp_rate"):
            self.assertEqual(latest[key]["source"], "browser-preview")
            self.assertEqual(latest[key]["quality"], "synthetic")
        # Deteriorating after ~2+ minutes of preview time: HR well above baseline.
        self.assertGreaterEqual(latest["heart_rate"]["value"], 85)
        # History stays bounded to 60 s of preview time (600 steps at 0.1 s).
        self.assertLessEqual(state["historyLength"], 602)

        # Main page: still the Engine stream only, and it is not connected.
        snap = self.snap()
        self.assertEqual(snap["received"], 0)
        self.assertIn(snap["connection"], ("disconnected", "reconnecting", "connecting"))
        self.assertEqual(self.page.evaluate(
            "() => document.querySelector('.card[data-key=heart_rate] .card-value').textContent"), "—")
        self.assertIn("Engine Live", self.page.inner_text("#stream-label"))
        self.assertIn("BROWSER-GENERATED SYNTHETIC PREVIEW", self.page.inner_text("#panel-preview"))

        # Closing the Lab pauses the preview (the dialog's close event is async).
        self.page.keyboard.press("Escape")
        wait_until(lambda: self.preview()["state"] == "paused", 2, message="preview paused on close")
        self.assert_no_page_errors()

    def test_engine_live_tab_is_read_only_and_matches_main_cards(self):
        port = free_port()
        engine = EngineProcess(port, "recovering", "10")
        self.cleanups.append(engine.stop)
        self.open_page(port)
        self.wait_state("connected")
        wait_until(lambda: self.snap()["received"] >= 20, 10, message="20 messages")
        self.page.click("#open-lab")
        self.page.click("#tab-engine")
        time.sleep(0.4)
        both = self.page.evaluate("""() => {
            const seqMain = document.getElementById('t-sequence').textContent;
            const seqLab = document.getElementById('el-sequence').textContent;
            const v = k => [document.querySelector('.card[data-key=' + k + '] .card-value').textContent,
                            document.querySelector('#el-tiles .tile[data-key=' + k + '] .tile-value').textContent];
            return {seqMain, seqLab, hr: v('heart_rate'), meta: document.querySelector('#el-tiles .tile-meta').textContent,
                    conn: document.getElementById('el-connection').textContent}; }""")
        self.assertEqual(both["conn"], "Connected")
        self.assertRegex(both["meta"], r"source: simulated")
        self.assertTrue(both["seqLab"].isdigit())
        # The Lab can redraw a frame apart from the main page; sequences stay close.
        self.assertLessEqual(abs(int(both["seqMain"]) - int(both["seqLab"])), 3)
        self.assertIn("ENGINE_SCENARIO", self.page.inner_text("#panel-engine"))
        self.page.keyboard.press("Escape")
        engine.stop()
        log = "\n".join(engine.lines)
        self.assertNotIn("Ignored a message", log, "the dashboard must never send to the Engine")
        self.assertNotIn("Ignored malformed data", log)
        self.assert_no_page_errors()

    # ---- Nemotron AI Insights ------------------------------------------------

    def test_ai_offline_does_not_break_anything(self):
        port = free_port()
        engine = EngineProcess(port, "normal", "10")
        self.cleanups.append(engine.stop)
        dead_ai = f"http://127.0.0.1:{free_port()}"
        self.open_page(port, ai_url=dead_ai)
        self.wait_state("connected")
        self.page.click("#open-ai")
        wait_until(lambda: self.ai()["state"] == "offline", 8, message="AI offline state")
        self.assertEqual(self.page.inner_text("#ai-state"), "Local runtime offline")
        self.assertEqual(self.page.inner_text("#ai-chip"), "offline")
        self.assertTrue(self.page.is_disabled("#ai-run"))
        self.assertIn("Start_Nemotron.bat", self.page.inner_text("#ai-hint"))
        self.assertTrue(self.page.is_hidden("#ai-output"))
        # The rest of the dashboard keeps running.
        before = self.snap()["received"]
        time.sleep(1)
        self.assertGreater(self.snap()["received"], before)
        self.page.click("#tab-preview")
        self.page.click("#pv-start")
        time.sleep(0.5)
        self.assertEqual(self.preview()["state"], "running")
        self.assert_no_page_errors()

    def test_ai_loading_state(self):
        fake = FakeLlamaServer(mode="loading")
        self.cleanups.append(fake.close)
        self.open_page(free_port(), ai_url=fake.url)
        self.page.click("#open-ai")
        wait_until(lambda: self.ai()["state"] == "loading", 8, message="loading state")
        self.assertTrue(self.page.is_disabled("#ai-run"))

    def test_ai_analysis_engine_stream_request_and_rendering(self):
        port = free_port()
        engine = EngineProcess(port, "deteriorating", "10")
        self.cleanups.append(engine.stop)
        fake = FakeLlamaServer(mode="good")
        self.cleanups.append(fake.close)
        self.open_page(port, ai_url=fake.url)
        self.wait_state("connected")
        wait_until(lambda: self.snap()["received"] >= 30, 10, message="30 messages")

        # Nothing is sent to the model until the user clicks Analyse.
        time.sleep(1)
        self.assertEqual(fake.requests, [])
        self.page.click("#open-ai")
        wait_until(lambda: self.ai()["state"] == "ready", 8, message="ready")
        self.assertEqual(self.page.inner_text("#ai-chip"), "ready")
        self.page.click("#ai-run")
        wait_until(lambda: self.ai()["state"] == "done", 15, message="analysis done")
        time.sleep(2)
        self.assertEqual(len(fake.requests), 1, "exactly one model request per click")

        body = fake.requests[0]
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertIn("Do NOT diagnose", body["messages"][0]["content"])
        user = body["messages"][1]["content"]
        self.assertLess(len(user), 3000, "the model gets a bounded summary, not the raw stream")
        payload = json.loads(user.split("JSON data:\n", 1)[1])
        self.assertTrue(payload["synthetic"])
        self.assertIn("Engine Live", payload["data_stream"])
        hr = payload["measurements"]["heart_rate"]
        self.assertTrue(hr["available"])
        self.assertEqual(hr["unit"], "bpm")
        self.assertEqual(hr["source"], "simulated")
        self.assertGreaterEqual(hr["stats"]["samples"], 30)

        out = self.page.evaluate("""() => ({
            summary: document.getElementById('ai-summary').textContent,
            obs: Array.from(document.querySelectorAll('#ai-observations li')).map(li => li.textContent),
            lim: Array.from(document.querySelectorAll('#ai-limitations li')).map(li => li.textContent),
            rows: document.querySelectorAll('#ai-table-body tr').length,
            meta: document.getElementById('ai-meta').textContent,
            src: document.getElementById('ai-source-label').textContent,
            disclaimer: document.querySelector('.ai-disclaimer').textContent })""")
        self.assertEqual(out["summary"], "Heart rate stayed between 80 and 84 bpm.")
        self.assertEqual(len(out["obs"]), 2)
        self.assertEqual(out["rows"], 4)
        self.assertIn("321 prompt tokens", out["meta"])
        self.assertIn("Engine Live", out["src"])
        self.assertIn("Not a diagnosis", out["disclaimer"])
        self.assert_no_page_errors()

    def test_ai_output_is_escaped_and_bad_replies_fail_cleanly(self):
        fake = FakeLlamaServer(mode="html")
        self.cleanups.append(fake.close)
        self.open_page(free_port(), ai_url=fake.url)
        self.page.click("#open-lab")
        self.page.select_option("#pv-speed", "30")
        self.page.click("#pv-start")
        time.sleep(1.5)
        self.page.click("#tab-ai")
        wait_until(lambda: self.ai()["state"] == "ready", 8, message="ready")
        self.page.check('input[name="ai-stream"][value="preview"]')
        self.page.click("#ai-run")
        wait_until(lambda: self.ai()["state"] == "done", 15, message="done")
        result = self.page.evaluate("""() => ({
            imgs: document.querySelectorAll('#ai-output img, #ai-output b').length,
            pwned: window.__pwned === 1,
            summary: document.getElementById('ai-summary').textContent })""")
        self.assertEqual(result["imgs"], 0, "model text must never become HTML elements")
        self.assertFalse(result["pwned"])
        self.assertIn("<img", result["summary"])
        payload = json.loads(fake.requests[0]["messages"][1]["content"].split("JSON data:\n", 1)[1])
        self.assertIn("Browser Simulation Preview", payload["data_stream"])
        self.assertEqual(payload["context"]["preview_scenario"], "normal")

        for mode, expected in (("badjson", "not valid JSON"), ("error", "HTTP 500")):
            fake.mode = mode
            self.page.click("#ai-run")
            wait_until(lambda: self.ai()["state"] == "failed", 15, message=f"{mode} -> failed")
            self.assertIn(expected, self.page.inner_text("#ai-summary"))
            self.assertFalse(self.page.is_disabled("#ai-run"), "user can try again")
        self.assert_no_page_errors()

    def test_ai_with_no_data_says_so_instead_of_calling_the_model(self):
        fake = FakeLlamaServer(mode="good")
        self.cleanups.append(fake.close)
        self.open_page(free_port(), ai_url=fake.url)
        self.page.click("#open-ai")
        wait_until(lambda: self.ai()["state"] == "ready", 8, message="ready")
        self.page.click("#ai-run")
        wait_until(lambda: self.ai()["state"] == "failed", 5, message="failed (no data)")
        self.assertIn("no data", self.page.inner_text("#ai-hint"))
        self.assertEqual(fake.requests, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
