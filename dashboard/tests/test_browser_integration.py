"""Browser integration tests: the real dashboard in a real (headless) browser,
connected to the real Engine from ../../engine.

These tests start their own Engine processes on free ports, so they do not
clash with an Engine you already have running on 8765.

Requirements (for these tests only, not for using the dashboard):
    pip install websockets==15.0.1 playwright
    python -m playwright install chromium

Run from the dashboard folder:
    python -m unittest -v tests.test_browser_integration

The 140-second long run is skipped unless DASHBOARD_LONG_TEST=1 is set.
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import json
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - reported as a skip
    sync_playwright = None

try:
    from websockets.asyncio.server import serve as ws_serve
    from websockets.sync.client import connect as ws_connect
except ImportError:  # pragma: no cover - reported as a skip
    ws_serve = None
    ws_connect = None

DASHBOARD_DIR = Path(__file__).resolve().parents[1]
ENGINE_DIR = DASHBOARD_DIR.parent / "engine"
KEYS = ("heart_rate", "spo2", "temperature", "resp_rate")
DECIMALS = {"heart_rate": 0, "spo2": 0, "temperature": 1, "resp_rate": 0}
UNIT_LABELS = {"degC": "°C"}

SKIP_REASON = None
if sync_playwright is None:
    SKIP_REASON = "playwright is not installed"
elif ws_serve is None:
    SKIP_REASON = "websockets is not installed"
elif not (ENGINE_DIR / "server.py").exists():
    SKIP_REASON = f"Engine not found at {ENGINE_DIR}"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_until(predicate, timeout: float, interval: float = 0.1, message: str = "condition"):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"Timed out after {timeout} s waiting for {message} (last: {last!r})")


class EngineProcess:
    """One real Engine (engine/server.py) on a chosen port."""

    def __init__(self, port: int, scenario: str = "normal", hz: str = "10"):
        env = dict(os.environ)
        env.update({
            "ENGINE_HOST": "127.0.0.1",
            "ENGINE_PORT": str(port),
            "ENGINE_HZ": hz,
            "ENGINE_SCENARIO": scenario,
            "PYTHONUNBUFFERED": "1",
        })
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proc = subprocess.Popen(
            [sys.executable, "-B", "-u", "server.py"],
            cwd=ENGINE_DIR,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            creationflags=flags,
        )
        self.lines: list[str] = []
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        wait_until(lambda: any(l.startswith("[engine] Scenario:") for l in self.lines), 10,
                   message=f"Engine start ({self.lines})")

    def _read(self):
        for line in self.proc.stdout:
            self.lines.append(line.rstrip("\n"))

    def stop(self):
        if self.proc.poll() is None:
            if os.name == "nt":
                self.proc.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                self.proc.send_signal(signal.SIGINT)
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        self._reader.join(timeout=5)


class RawCollector:
    """An independent WebSocket client that records every raw Engine message by sequence."""

    def __init__(self, port: int):
        self.by_sequence: dict[int, dict] = {}
        self._stop = threading.Event()
        self._ws = ws_connect(f"ws://127.0.0.1:{port}")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                text = self._ws.recv(timeout=0.5)
            except TimeoutError:
                continue
            except Exception:
                return
            msg = json.loads(text)
            self.by_sequence[msg["sequence"]] = msg

    def close(self):
        self._stop.set()
        self._ws.close()
        self._thread.join(timeout=5)


class FakeEngine:
    """A test-only WebSocket server that sends exactly the frames a test asks for."""

    def __init__(self, port: int):
        self.port = port
        self.loop = asyncio.new_event_loop()
        self.outbox: asyncio.Queue | None = None
        self.client_connected = threading.Event()
        self.received_from_client: list = []
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
        self.thread.start()
        ready.wait(5)

    def _run(self, ready):
        asyncio.set_event_loop(self.loop)

        async def handler(ws):
            self.client_connected.set()

            async def reader():
                async for incoming in ws:
                    self.received_from_client.append(incoming)

            read_task = asyncio.create_task(reader())
            try:
                while True:
                    frame = await self.outbox.get()
                    await ws.send(frame)
            finally:
                read_task.cancel()

        async def main():
            self.outbox = asyncio.Queue()
            self.stopping = asyncio.Event()
            self.server = await ws_serve(handler, "127.0.0.1", self.port)
            ready.set()
            await self.stopping.wait()
            self.server.close()
            await self.server.wait_closed()

        self.loop.run_until_complete(main())
        self.loop.close()

    def send(self, frame):
        self.loop.call_soon_threadsafe(self.outbox.put_nowait, frame)

    def close(self):
        self.loop.call_soon_threadsafe(self.stopping.set)
        self.thread.join(timeout=10)


def engine_like(sequence: int, **changes) -> dict:
    msg = {
        "message_type": "telemetry",
        "schema_version": "0.1",
        "sequence": sequence,
        "timestamp_utc": "2026-12-10T01:02:03.456Z",
        "elapsed_seconds": sequence / 10,
        "measurements": {
            "heart_rate": {"value": 80, "unit": "bpm", "source": "simulated", "quality": "valid"},
            "spo2": {"value": 98, "unit": "%", "source": "simulated", "quality": "valid"},
            "temperature": {"value": 36.5, "unit": "degC", "source": "simulated", "quality": "valid"},
            "resp_rate": {"value": 14, "unit": "breaths/min", "source": "simulated", "quality": "valid"},
        },
    }
    msg.update(changes)
    return msg


# One JavaScript call reads everything shown on screen at the same instant,
# so the sequence number and the card values always belong to the same render.
READ_SCREEN_JS = """
() => {
  const out = {sequence: document.getElementById('t-sequence').textContent,
               status: document.getElementById('status-label').textContent,
               banner: document.getElementById('source-title').textContent,
               cards: {}};
  for (const card of document.querySelectorAll('.card')) {
    out.cards[card.dataset.key] = {
      value: card.querySelector('.card-value').textContent,
      unit: card.querySelector('.card-unit').textContent,
      source: card.querySelector('[data-field=source]').textContent,
      quality: card.querySelector('[data-field=quality]').textContent,
      note: card.querySelector('.card-note').textContent,
    };
  }
  return out;
}
"""


@unittest.skipIf(SKIP_REASON is not None, SKIP_REASON or "")
class DashboardBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class QuietHandler(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass

        handler = functools.partial(QuietHandler, directory=str(DASHBOARD_DIR))
        cls.http_port = free_port()
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", cls.http_port), handler)
        cls.http_thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.http_thread.start()
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception:
            cls.browser = cls.pw.chromium.launch(channel="chrome")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1366, "height": 900})
        self.page_errors: list[str] = []
        self.console_errors: list[str] = []
        self.page.on("pageerror", lambda e: self.page_errors.append(str(e)))
        self.page.on("console", lambda m: self.console_errors.append(m.text) if m.type == "error" else None)
        self.cleanups: list = []

    def tearDown(self):
        for fn in reversed(self.cleanups):
            try:
                fn()
            except Exception:
                pass
        self.page.close()

    # ---- helpers ----------------------------------------------------------

    def open_dashboard(self, ws_port: int, via_file: bool = False):
        if via_file:
            url = (DASHBOARD_DIR / "index.html").as_uri() + f"?ws=ws://127.0.0.1:{ws_port}"
        else:
            url = f"http://127.0.0.1:{self.http_port}/index.html?ws=ws://127.0.0.1:{ws_port}"
        self.page.goto(url)

    def snap(self) -> dict:
        return self.page.evaluate("() => window.__dashboard.snapshot()")

    def screen(self) -> dict:
        return self.page.evaluate(READ_SCREEN_JS)

    def wait_state(self, states, timeout=10.0):
        states = (states,) if isinstance(states, str) else tuple(states)
        return wait_until(lambda: self.snap()["connection"] in states and self.snap(), timeout,
                          message=f"connection state {states}")

    def assert_no_page_errors(self):
        self.assertEqual(self.page_errors, [], "JavaScript errors on the page")
        # The browser logs a console error for each refused WebSocket attempt
        # while the Engine is down; those are expected and not page faults.
        other = [e for e in self.console_errors if "WebSocket" not in e]
        self.assertEqual(other, [], "console errors")

    def expected_card(self, key: str, measurement: dict) -> dict:
        unit = measurement["unit"]
        return {
            "value": f"{measurement['value']:.{DECIMALS[key]}f}",
            "unit": UNIT_LABELS.get(unit, unit),
            "source": f"source: {measurement['source']}",
            "quality": f"quality: {measurement['quality']}",
        }

    def check_live_engine(self, scenario: str, hz: str, via_file: bool = False):
        port = free_port()
        engine = EngineProcess(port, scenario, hz)
        self.cleanups.append(engine.stop)
        collector = RawCollector(port)
        self.cleanups.append(collector.close)

        self.open_dashboard(port, via_file=via_file)
        self.wait_state("connected")
        wait_until(lambda: self.snap()["received"] >= 40, 15, message="40 messages")

        # Five times: what the page shows must equal the Engine's own message
        # with that sequence number, as received by an independent client.
        seen_sequences = []
        for _ in range(5):
            shown = self.screen()
            seq = int(shown["sequence"])
            raw = wait_until(lambda: collector.by_sequence.get(seq), 3, message=f"raw message {seq}")
            for key in KEYS:
                card = shown["cards"][key]
                expected = self.expected_card(key, raw["measurements"][key])
                for field in ("value", "unit", "source", "quality"):
                    self.assertEqual(card[field], expected[field], f"{scenario} seq {seq} {key} {field}")
            self.assertEqual(shown["status"], "Connected")
            self.assertEqual(shown["banner"], "Simulated data")
            snap = self.snap()
            if snap["latest"]["sequence"] == seq:
                self.assertEqual(snap["latest"]["timestampUtc"], raw["timestamp_utc"])
            seen_sequences.append(seq)
            time.sleep(0.7)

        self.assertEqual(len(set(seen_sequences)), 5, f"values did not update: {seen_sequences}")
        self.assertEqual(seen_sequences, sorted(seen_sequences))

        snap = self.snap()
        self.assertEqual(snap["malformed"], 0)
        self.assertEqual(snap["ignored"], 0)
        self.assertEqual(snap["sequenceGaps"], 0)
        target = float(hz)
        self.assertIsNotNone(snap["rate"])
        self.assertAlmostEqual(snap["rate"], target, delta=target * 0.1)
        for key in KEYS:
            # Every message adds one point to every graph.
            self.assertGreaterEqual(snap["historyLengths"][key], 40)
        self.assert_charts_have_ink()
        self.assert_no_page_errors()

        engine.stop()
        joined = "\n".join(engine.lines)
        self.assertIn(f"[engine] Scenario: {scenario}", joined)
        self.assertNotIn("Ignored a message", joined, "the dashboard must never send to the Engine")
        self.assertNotIn("Ignored malformed data", joined)
        return snap

    def assert_charts_have_ink(self):
        counts = self.page.evaluate("""
        () => Array.from(document.querySelectorAll('canvas.chart')).map(c => {
          const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
          let coloured = 0;
          for (let i = 0; i < d.length; i += 4) {
            const r = d[i], g = d[i+1], b = d[i+2], a = d[i+3];
            // count strongly coloured pixels (the data line), not grey grid/text
            if (a > 0 && Math.max(r, g, b) - Math.min(r, g, b) > 40) coloured++;
          }
          return coloured;
        })""")
        self.assertEqual(len(counts), 4)
        for c in counts:
            self.assertGreater(c, 50, f"a chart has no visible data line: {counts}")

    # ---- tests -------------------------------------------------------------

    def test_normal_scenario_10hz(self):
        self.check_live_engine("normal", "10")

    def test_deteriorating_scenario_10hz(self):
        self.check_live_engine("deteriorating", "10")

    def test_recovering_scenario_10hz(self):
        self.check_live_engine("recovering", "10")

    def test_deteriorating_scenario_20hz(self):
        self.check_live_engine("deteriorating", "20")

    def test_opened_directly_as_a_file(self):
        """Double-clicking index.html (file://) also works."""
        self.check_live_engine("normal", "10", via_file=True)

    def test_engine_stop_and_restart_reconnects(self):
        port = free_port()
        engine = EngineProcess(port, "normal", "10")
        self.cleanups.append(engine.stop)
        self.open_dashboard(port)
        self.wait_state("connected")
        wait_until(lambda: self.snap()["received"] >= 20, 10, message="20 messages")
        before = self.snap()

        engine.stop()
        self.wait_state(("disconnected", "reconnecting"), timeout=5)
        # The on-screen label is redrawn at most every 100 ms, so it can lag the
        # internal state by one frame: wait for it rather than read it instantly.
        shown = wait_until(lambda: self.screen()["status"] in ("Disconnected", "Reconnecting") and self.screen(),
                           2, message="status label to show the disconnection")
        self.assertIn(shown["status"], ("Disconnected", "Reconnecting"))
        # Values from before stay on screen, marked as old, and nothing crashes.
        time.sleep(3)
        self.assertIn(self.snap()["connection"], ("disconnected", "reconnecting"))
        self.assertEqual(self.screen()["cards"]["heart_rate"]["value"] != "—", True)

        engine2 = EngineProcess(port, "normal", "10")
        self.cleanups.append(engine2.stop)
        self.wait_state("connected", timeout=12)
        wait_until(lambda: self.snap()["received"] >= before["received"] + 20, 10,
                   message="messages after restart")
        after = self.snap()
        # A new Engine starts counting again from 1.
        self.assertLess(after["latest"]["sequence"], before["latest"]["sequence"] + 200)
        self.assertEqual(after["malformed"], 0)
        self.assert_no_page_errors()

    def test_malformed_incomplete_and_stale(self):
        port = free_port()
        fake = FakeEngine(port)
        self.cleanups.append(fake.close)
        self.open_dashboard(port)
        self.wait_state("connected")
        self.assertTrue(fake.client_connected.wait(5))

        def send_and_wait(frame, field, expected):
            fake.send(frame)
            wait_until(lambda: self.snap()[field] == expected, 5, message=f"{field} == {expected}")

        send_and_wait("this is not json", "malformed", 1)
        send_and_wait("[1, 2, 3]", "malformed", 2)
        send_and_wait(b"\x00\x01binary", "malformed", 3)
        send_and_wait(json.dumps({"message_type": "status"}), "ignored", 1)

        send_and_wait(json.dumps(engine_like(1)), "received", 1)
        time.sleep(0.3)
        self.assertEqual(self.screen()["cards"]["heart_rate"]["value"], "80")

        bad = engine_like(2)
        del bad["measurements"]["spo2"]
        bad["measurements"]["heart_rate"]["value"] = "eighty"
        bad["measurements"]["temperature"]["unit"] = "degF"
        bad["measurements"]["temperature"]["value"] = 97.7
        bad["measurements"]["resp_rate"]["quality"] = "questionable"
        bad["measurements"]["resp_rate"]["source"] = "test-fixture"
        send_and_wait(json.dumps(bad), "received", 2)
        time.sleep(0.3)
        cards = self.screen()["cards"]
        self.assertEqual(cards["spo2"]["value"], "—")
        self.assertIn("missing", cards["spo2"]["note"])
        self.assertEqual(cards["heart_rate"]["value"], "—")
        self.assertIn("not a number", cards["heart_rate"]["note"])
        self.assertEqual(cards["temperature"]["value"], "97.7")
        self.assertEqual(cards["temperature"]["unit"], "degF")
        self.assertIn("expected", cards["temperature"]["note"])
        self.assertEqual(cards["resp_rate"]["quality"], "quality: questionable")
        self.assertEqual(cards["resp_rate"]["source"], "source: test-fixture")
        self.assertNotEqual(self.screen()["banner"], "Simulated data")

        send_and_wait(json.dumps(engine_like(5)), "sequenceMissing", 2)
        no_measurements = engine_like(6)
        del no_measurements["measurements"]
        send_and_wait(json.dumps(no_measurements), "received", 4)
        time.sleep(0.3)
        for key in KEYS:
            self.assertEqual(self.screen()["cards"][key]["value"], "—")
        odd = engine_like(7, schema_version="0.2")
        odd["sequence"] = "seven"
        send_and_wait(json.dumps(odd), "received", 5)

        # Nothing more is sent: after 2 s the page must say the data is stale.
        self.wait_state("stale", timeout=5)
        self.assertEqual(self.screen()["status"], "Receiving stale data")
        send_and_wait(json.dumps(engine_like(8)), "received", 6)
        self.wait_state("connected", timeout=3)

        self.assertEqual(fake.received_from_client, [], "the dashboard must never send anything")
        self.assert_no_page_errors()

    def test_no_engine_at_start_then_engine_appears(self):
        port = free_port()
        self.open_dashboard(port)
        self.wait_state(("disconnected", "reconnecting"), timeout=6)
        engine = EngineProcess(port, "recovering", "10")
        self.cleanups.append(engine.stop)
        self.wait_state("connected", timeout=12)
        wait_until(lambda: self.snap()["received"] >= 10, 10, message="10 messages")
        self.assert_no_page_errors()

    @unittest.skipUnless(os.environ.get("DASHBOARD_LONG_TEST") == "1", "set DASHBOARD_LONG_TEST=1 for the 140 s run")
    def test_long_deteriorating_trend_and_bounded_history(self):
        port = free_port()
        engine = EngineProcess(port, "deteriorating", "10")
        self.cleanups.append(engine.stop)
        self.open_dashboard(port)
        self.wait_state("connected")
        time.sleep(3)
        early = self.screen()["cards"]
        samples = []
        t0 = time.monotonic()
        while time.monotonic() - t0 < 137:
            time.sleep(10)
            s = self.snap()
            samples.append((round(time.monotonic() - t0), s["historyLengths"]["heart_rate"],
                            s["historyOldestAgeMs"]["heart_rate"]))
        late = self.screen()["cards"]
        snap = self.snap()
        print("\n  early cards:", {k: v["value"] for k, v in early.items()})
        print("  late cards: ", {k: v["value"] for k, v in late.items()})
        print("  history (s, points, oldest ms):", samples)
        for _, points, oldest in samples:
            self.assertLessEqual(points, 61 * 10 + 5)
            self.assertLessEqual(oldest, 60000 + 500)
        self.assertGreater(snap["received"], 1300)
        self.assertGreaterEqual(float(late["heart_rate"]["value"]) - float(early["heart_rate"]["value"]), 4)
        self.assertGreaterEqual(float(late["resp_rate"]["value"]) - float(early["resp_rate"]["value"]), 1)
        self.assertLessEqual(float(late["temperature"]["value"]), float(early["temperature"]["value"]) - 0.1)
        self.assert_no_page_errors()


if __name__ == "__main__":
    unittest.main(verbosity=2)
