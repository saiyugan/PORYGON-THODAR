"""Bench test for the ESP32 bridge: a fake device and a fake app, no hardware needed.

    python -m unittest hardware/test_esp32_bridge.py
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path

from websockets.asyncio.client import connect

HERE = Path(__file__).resolve().parent


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class BridgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ip, cls.sp = free_port(), free_port()
        env = dict(os.environ, BRIDGE_TOKEN="bench-token", BRIDGE_INGEST_HOST="127.0.0.1",
                   BRIDGE_INGEST_PORT=str(cls.ip), BRIDGE_STREAM_PORT=str(cls.sp), BRIDGE_STALE_S="1")
        cls.proc = subprocess.Popen([sys.executable, "-u", str(HERE / "esp32_bridge.py")], env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        line = cls.proc.stdout.readline()
        assert "ingest" in line, line
        time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(5)

    def run_async(self, coro):
        return asyncio.run(asyncio.wait_for(coro, 20))

    async def frames(self, app, n):
        out = []
        while len(out) < n:
            m = json.loads(await app.recv())
            if m["message_type"] == "telemetry":
                out.append(m)
        return out

    def test_flow(self):
        async def go():
            async with connect(f"ws://127.0.0.1:{self.sp}") as app:
                first = json.loads(await app.recv())
                self.assertEqual(first["message_type"], "bridge_status")
                self.assertFalse(first["device_connected"])
                async with connect(f"ws://127.0.0.1:{self.ip}/ingest") as dev:
                    # second device is refused
                    async with connect(f"ws://127.0.0.1:{self.ip}/ingest") as dev2:
                        with self.assertRaises(Exception):
                            await dev2.recv()
                    await dev.send(json.dumps({"device_id": "esp32-bench", "token": "bench-token", "seq": 1,
                                               "heart_rate": 72, "spo2": 97, "temperature": 36.64}))
                    ack = json.loads(await dev.recv())
                    self.assertTrue(ack["ok"])
                    f = (await self.frames(app, 2))[-1]["measurements"]
                    self.assertEqual(f["heart_rate"], {"value": 72, "unit": "bpm", "source": "esp32-hardware", "quality": "measured"})
                    self.assertEqual(f["temperature"]["value"], 36.6)
                    self.assertEqual(f["resp_rate"]["quality"], "missing")
                    self.assertIsNone(f["resp_rate"]["value"])
                    # implausible value is rejected, not shown
                    await dev.send(json.dumps({"token": "bench-token", "seq": 2, "heart_rate": 400, "spo2": True}))
                    ack = json.loads(await dev.recv())
                    self.assertFalse(ack["ok"])
                    f = (await self.frames(app, 2))[-1]["measurements"]
                    self.assertEqual(f["heart_rate"]["quality"], "rejected")
                    self.assertIsNone(f["heart_rate"]["value"])
                    # values go stale after BRIDGE_STALE_S (1 s) without new data
                    # (frames queued before the wait are drained; a stale frame must arrive within ~2 s)
                    t0 = time.monotonic()
                    while True:
                        f = (await self.frames(app, 1))[-1]["measurements"]
                        if f["spo2"]["quality"] == "stale" or time.monotonic() - t0 > 3:
                            break
                    self.assertEqual(f["spo2"]["quality"], "stale")
                    self.assertIsNone(f["spo2"]["value"])
                    self.assertEqual(f["temperature"]["quality"], "stale")
        self.run_async(go())

    def test_bad_token_closes(self):
        async def go():
            async with connect(f"ws://127.0.0.1:{self.ip}/ingest") as dev:
                await dev.send(json.dumps({"token": "wrong", "heart_rate": 70}))
                ack = json.loads(await dev.recv())
                self.assertEqual(ack["error"], "bad token")
                with self.assertRaises(Exception):
                    await dev.recv()
        self.run_async(go())

    def test_wrong_path_refused(self):
        async def go():
            async with connect(f"ws://127.0.0.1:{self.ip}/other") as dev:
                with self.assertRaises(Exception):
                    await dev.recv()
        self.run_async(go())


if __name__ == "__main__":
    unittest.main()
