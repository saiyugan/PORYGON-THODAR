"""Tests for the replay adapter with a SYNTHETIC parquet (no real data)."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        t = np.arange(0, 300, 1.0)
        rows = []
        for g, base in (("aaa", 80), ("bbb", 60)):
            hr = np.full(t.size, base, float)
            hr[150:] += 15  # a notable change at 150 s
            rows.append(pd.DataFrame({"group": g, "t_s": t + 1000, "hr": hr, "spo2": 97.0, "rr": 16.0,
                                      "temp_c": np.where(t < 10, np.nan, 36.6)}))
        pd.concat(rows).to_parquet(d / "bidmc_full.parquet", index=False)
        pd.concat(rows).to_parquet(d / "challenge2019.parquet", index=False)  # must never be offered
        os.environ["REPLAY_DATA_DIR"] = str(d)
        sys.path.insert(0, str(HERE))
        import importlib
        import replay_server
        self.rs = importlib.reload(replay_server)

    def tearDown(self):
        self.tmp.cleanup()

    def test_catalog_only_allowed(self):
        cat = self.rs.catalog()
        self.assertEqual([c["dataset"] for c in cat], ["bidmc_full"])
        self.assertEqual(cat[0]["records"], 2)
        with self.assertRaises(ValueError):
            self.rs.load_record("challenge2019", 1)

    def test_record_and_events(self):
        d = self.rs.load_record("bidmc_full", 1)
        self.assertEqual(d.t_s.iloc[0], 0)
        ev = self.rs.find_events(d)
        self.assertTrue(any(140 <= e <= 160 for e in ev), ev)

    def test_frame_shape(self):
        d = self.rs.load_record("bidmc_full", 2)
        f = self.rs.frame(1, 0.0, d.iloc[0])
        self.assertEqual(f["schema_version"], "0.1")
        self.assertEqual(set(f["measurements"]), {"heart_rate", "spo2", "temperature", "resp_rate"})
        self.assertEqual(f["measurements"]["heart_rate"]["source"], "recorded-replay")
        self.assertIsNone(f["measurements"]["temperature"]["value"])  # missing stays missing
        self.assertEqual(f["measurements"]["temperature"]["quality"], "missing")

    def test_websocket_session(self):
        from websockets.asyncio.client import connect
        from websockets.asyncio.server import serve

        async def go():
            async with serve(self.rs.handler, "127.0.0.1", 0) as srv:
                port = srv.sockets[0].getsockname()[1]
                async with connect(f"ws://127.0.0.1:{port}") as ws:
                    first = json.loads(await ws.recv())
                    self.assertEqual(first["state"], "idle")
                    await ws.send(json.dumps({"cmd": "list"}))
                    cat = json.loads(await ws.recv())
                    self.assertEqual(cat["message_type"], "replay_catalog")
                    await ws.send(json.dumps({"cmd": "load", "dataset": "bidmc_full", "record": 1, "start_s": 100, "end_s": 200}))
                    st = json.loads(await ws.recv())
                    self.assertEqual(st["state"], "paused")
                    self.assertIn("NOT LIVE", st["label"])
                    await ws.send(json.dumps({"cmd": "speed", "value": 60}))
                    await ws.recv()
                    await ws.send(json.dumps({"cmd": "play"}))
                    frames = []
                    while len(frames) < 5:
                        m = json.loads(await ws.recv())
                        if m["message_type"] == "telemetry":
                            frames.append(m)
                    self.assertTrue(all(100 <= f["elapsed_seconds"] <= 200 for f in frames))
                    await ws.send(json.dumps({"cmd": "speed", "value": 7}))
                    while True:
                        m = json.loads(await ws.recv())
                        if m["message_type"] == "replay_error":
                            break
        asyncio.run(go())


if __name__ == "__main__":
    unittest.main()
