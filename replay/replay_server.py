"""Recorded-data replay adapter (separate from the locked Engine).

Plays processed, openly licensed recordings back over a WebSocket using the
Engine's schema 0.1 message shape, so the desktop app can show them - but on
its OWN port (default ws://127.0.0.1:8766) and with every measurement labelled
``source: "recorded-replay"``. The app shows it on a separate Replay page
under the banner "RECORDED HISTORICAL DATA - NOT LIVE PATIENT MONITORING".
It is never mixed with Engine Live, the Browser Preview or hardware data.

    venv\\Scripts\\python.exe replay\\replay_server.py
    (REPLAY_HOST, REPLAY_PORT, REPLAY_DATA_DIR override the defaults)

Data: ~/khacks-data/processed/timeseries/<dataset>.parquet written by
analysis/pipeline/process_physio.py. Only datasets in ALLOWED are offered
(open licences; Challenge 2019 is on legal hold; credentialed data is never
offered). Records are numbered 1..N; original identifiers are not present.

Client commands (JSON):
  {"cmd":"list"}
  {"cmd":"load","dataset":"bidmc_full","record":1,"start_s":0,"end_s":null}
  {"cmd":"play"} {"cmd":"pause"} {"cmd":"speed","value":10} {"cmd":"seek","t_s":120}
  {"cmd":"next_event"} {"cmd":"prev_event"}
Server messages: {"message_type":"replay_status",...}, {"message_type":"replay_catalog",...}
and schema 0.1 {"message_type":"telemetry",...} frames.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from websockets.asyncio.server import serve

HOST = os.environ.get("REPLAY_HOST", "127.0.0.1")
PORT = int(os.environ.get("REPLAY_PORT", "8766"))
DATA = Path(os.environ.get("REPLAY_DATA_DIR", Path.home() / "khacks-data" / "processed" / "timeseries"))
ALLOWED = {
    "bidmc_full": {"title": "BIDMC PPG and Respiration (1 Hz numerics)", "licence": "ODC-By 1.0", "native": "1 s"},
    "bidmc": {"title": "BIDMC PPG and Respiration (pilot, 1 Hz)", "licence": "ODC-By 1.0", "native": "1 s"},
    "vitaldb_subset": {"title": "VitalDB surgical monitor numerics (2 s grid)", "licence": "CC BY 4.0", "native": "2 s"},
    "eicu_crd_demo": {"title": "eICU-CRD Demo (5-minute periodic vitals)", "licence": "ODbL 1.0", "native": "5 min"},
    "mimic_iv_demo": {"title": "MIMIC-IV Demo (charted vitals, irregular)", "licence": "ODbL 1.0", "native": "irregular (charted)"},
}
SPEEDS = [1, 5, 10, 30, 60, 300]
MAX_FPS = 20
UNITS = {"heart_rate": "bpm", "spo2": "%", "temperature": "degC", "resp_rate": "breaths/min"}
COLS = {"heart_rate": "hr", "spo2": "spo2", "temperature": "temp_c", "resp_rate": "rr"}


def catalog() -> list[dict]:
    out = []
    for ds, info in ALLOWED.items():
        f = DATA / f"{ds}.parquet"
        if not f.exists():
            continue
        groups = pd.read_parquet(f, columns=["group"]).group
        out.append({"dataset": ds, **info, "records": int(groups.nunique())})
    return out


def load_record(ds: str, record: int) -> pd.DataFrame:
    if ds not in ALLOWED:
        raise ValueError("dataset not offered for replay")
    df = pd.read_parquet(DATA / f"{ds}.parquet", columns=["group", "t_s"] + [c for c in COLS.values()])
    groups = sorted(df.group.unique())
    if not 1 <= record <= len(groups):
        raise ValueError("record out of range")
    d = df[df.group == groups[record - 1]].drop(columns=["group"]).sort_values("t_s").reset_index(drop=True)
    d["t_s"] = d.t_s - d.t_s.iloc[0]
    return d


def find_events(d: pd.DataFrame, max_events: int = 60) -> list[float]:
    """Engineering markers: moments where HR moved >= 10 bpm or SpO2 fell >= 3 %
    against the value 60 s earlier. Not clinical events."""
    ev = []
    t = d.t_s.values
    for col, thr, sign in (("hr", 10, 0), ("spo2", 3, -1)):
        v = d[col].values.astype(float)
        j = 0
        for i in range(len(t)):
            while j < i and t[j] < t[i] - 60:
                j += 1
            if np.isnan(v[i]) or np.isnan(v[j]):
                continue
            diff = v[i] - v[j]
            if (sign == 0 and abs(diff) >= thr) or (sign < 0 and -diff >= thr):
                if not ev or t[i] - ev[-1] > 60:
                    ev.append(float(t[i]))
    return sorted(set(ev))[:max_events]


def frame(seq: int, t_s: float, row) -> dict:
    meas = {}
    for k, c in COLS.items():
        v = row[c]
        ok = v is not None and not (isinstance(v, float) and math.isnan(v))
        meas[k] = {"value": (round(float(v), 1) if k == "temperature" else round(float(v))) if ok else None,
                   "unit": UNITS[k], "source": "recorded-replay", "quality": "historical" if ok else "missing"}
    return {"message_type": "telemetry", "schema_version": "0.1", "sequence": seq,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "elapsed_seconds": round(t_s, 3), "measurements": meas}


class Session:
    def __init__(self, ws):
        self.ws = ws
        self.d = None
        self.ds = None
        self.record = None
        self.idx = 0
        self.playing = False
        self.speed = 10
        self.seq = 0
        self.events: list[float] = []
        self.start_s = 0.0
        self.end_s = None

    def status(self) -> dict:
        info = ALLOWED.get(self.ds, {})
        dur = float(self.d.t_s.iloc[-1]) if self.d is not None and len(self.d) else 0.0
        return {"message_type": "replay_status", "label": "RECORDED HISTORICAL DATA - NOT LIVE PATIENT MONITORING",
                "dataset": self.ds, "title": info.get("title"), "licence": info.get("licence"), "native_interval": info.get("native"),
                "record": self.record, "state": "playing" if self.playing else ("paused" if self.d is not None else "idle"),
                "speed": self.speed, "t_s": float(self.d.t_s.iloc[min(self.idx, len(self.d) - 1)]) if self.d is not None and len(self.d) else 0.0,
                "start_s": self.start_s, "end_s": self.end_s if self.end_s is not None else dur, "duration_s": dur,
                "rows": int(len(self.d)) if self.d is not None else 0, "events": self.events,
                "time_compression": f"x{self.speed} (recording seconds per real second)"}

    async def send(self, obj):
        await self.ws.send(json.dumps(obj))

    async def handle(self, msg: dict):
        cmd = msg.get("cmd")
        if cmd == "list":
            await self.send({"message_type": "replay_catalog", "datasets": catalog(), "speeds": SPEEDS})
            return
        if cmd == "load":
            ds, rec = str(msg.get("dataset")), int(msg.get("record", 1))
            d = load_record(ds, rec)
            s = float(msg.get("start_s") or 0)
            e = msg.get("end_s")
            e = float(e) if e not in (None, "") else None
            d = d[(d.t_s >= s) & ((d.t_s <= e) if e is not None else True)].reset_index(drop=True)
            if d.empty:
                raise ValueError("no samples in that time window")
            self.d, self.ds, self.record, self.idx, self.playing = d, ds, rec, 0, False
            self.start_s, self.end_s = s, e
            self.events = find_events(d)
        elif cmd == "play" and self.d is not None:
            if self.idx >= len(self.d) - 1:
                self.idx = 0
            self.playing = True
        elif cmd == "pause":
            self.playing = False
        elif cmd == "speed":
            v = msg.get("value")
            if v not in SPEEDS:
                raise ValueError("speed not allowed")
            self.speed = v
        elif cmd == "seek" and self.d is not None:
            self.idx = int(np.searchsorted(self.d.t_s.values, float(msg.get("t_s", 0))))
            self.idx = min(self.idx, len(self.d) - 1)
            await self.send(frame(self._seq(), float(self.d.t_s.iloc[self.idx]), self.d.iloc[self.idx]))
        elif cmd in ("next_event", "prev_event") and self.d is not None and self.events:
            now = float(self.d.t_s.iloc[self.idx])
            cand = [e for e in self.events if (e > now + 0.5 if cmd == "next_event" else e < now - 0.5)]
            if cand:
                target = cand[0] if cmd == "next_event" else cand[-1]
                self.idx = int(np.searchsorted(self.d.t_s.values, target))
                await self.send(frame(self._seq(), float(self.d.t_s.iloc[self.idx]), self.d.iloc[self.idx]))
        else:
            raise ValueError("unknown or invalid command")
        await self.send(self.status())

    def _seq(self) -> int:
        self.seq += 1
        return self.seq

    async def player(self):
        last_status = 0.0
        while True:
            if not self.playing or self.d is None:
                await asyncio.sleep(0.05)
                continue
            t0 = float(self.d.t_s.iloc[self.idx])
            await self.send(frame(self._seq(), t0, self.d.iloc[self.idx]))
            if self.idx >= len(self.d) - 1:
                self.playing = False
                await self.send(self.status())
                continue
            nxt = float(self.d.t_s.iloc[self.idx + 1])
            wait = max(1 / MAX_FPS, (nxt - t0) / self.speed)
            # skip samples when the speed asks for more than MAX_FPS frames per second
            step = 1
            while wait < 1 / MAX_FPS and self.idx + step < len(self.d) - 1:
                step += 1
                wait = (float(self.d.t_s.iloc[self.idx + step]) - t0) / self.speed
            self.idx += step
            if time.monotonic() - last_status > 1:
                last_status = time.monotonic()
                await self.send(self.status())
            await asyncio.sleep(min(wait, 2.0))


async def handler(ws):
    s = Session(ws)
    task = asyncio.create_task(s.player())
    try:
        await s.send(s.status())
        async for raw in ws:
            try:
                msg = json.loads(raw) if isinstance(raw, str) and len(raw) < 4096 else {}
                await s.handle(msg if isinstance(msg, dict) else {})
            except Exception as exc:  # report and keep the connection
                await s.send({"message_type": "replay_error", "error": str(exc)[:200]})
    finally:
        task.cancel()


async def main():
    async with serve(handler, HOST, PORT, max_size=8192) as server:
        print(f"Replay adapter on ws://{HOST}:{PORT} (data: {DATA})", flush=True)
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
