"""ESP32 hardware bridge (separate from the locked Engine).

The Engine (engine/server.py, schema 0.1, port 8765) is listen-only and must not be
modified, so real sensor data cannot be pushed into it. This bridge is the hardware path:

    ESP32  --(Wi-Fi, WebSocket client, JSON)-->  INGEST  ws://<laptop LAN IP>:8767/ingest
    bridge --(schema 0.1 telemetry frames)---->  STREAM  ws://127.0.0.1:8768   (desktop app / dashboard)

Every frame it emits says ``source: "esp32-hardware"``. Quality per measurement:
  "measured"   value arrived from the device within STALE_S seconds and passed range checks
  "stale"      last value is older than STALE_S (value sent as null)
  "rejected"   device sent a value outside the plausible range (value sent as null)
  "missing"    the device has never sent this measurement
No value is ever invented, smoothed or carried forward past STALE_S. When no device is
connected the stream says so in a ``bridge_status`` message and sends no telemetry.

Device message (one JSON object, at most 1 KB):
  {"device_id":"esp32-01","token":"<shared token>","seq":17,"uptime_ms":123456,
   "heart_rate":72,"spo2":97,"temperature":36.6,"resp_rate":15,"sensor_flags":{"finger":true}}
Any measurement may be omitted or null. Unknown keys are ignored.

Environment: BRIDGE_TOKEN (required unless BRIDGE_ALLOW_NO_TOKEN=1 for bench tests),
BRIDGE_INGEST_HOST (default 0.0.0.0 so the ESP32 on the LAN can reach it),
BRIDGE_INGEST_PORT (8767), BRIDGE_STREAM_HOST (127.0.0.1), BRIDGE_STREAM_PORT (8768),
BRIDGE_HZ (10), BRIDGE_STALE_S (3).

    venv\\Scripts\\python.exe hardware\\esp32_bridge.py
"""
from __future__ import annotations

import asyncio
import hmac
import json
import math
import os
import time
from datetime import datetime, timezone

from websockets.asyncio.server import broadcast, serve

INGEST_HOST = os.environ.get("BRIDGE_INGEST_HOST", "0.0.0.0")
INGEST_PORT = int(os.environ.get("BRIDGE_INGEST_PORT", "8767"))
STREAM_HOST = os.environ.get("BRIDGE_STREAM_HOST", "127.0.0.1")
STREAM_PORT = int(os.environ.get("BRIDGE_STREAM_PORT", "8768"))
HZ = float(os.environ.get("BRIDGE_HZ", "10"))
STALE_S = float(os.environ.get("BRIDGE_STALE_S", "3"))
TOKEN = os.environ.get("BRIDGE_TOKEN", "")
ALLOW_NO_TOKEN = os.environ.get("BRIDGE_ALLOW_NO_TOKEN") == "1"

UNITS = {"heart_rate": "bpm", "spo2": "%", "temperature": "degC", "resp_rate": "breaths/min"}
# plausible ranges for a sensor reading (engineering sanity limits, not clinical thresholds)
RANGES = {"heart_rate": (20, 250), "spo2": (50, 100), "temperature": (25.0, 43.0), "resp_rate": (2, 70)}
MAX_MSG = 1024
MAX_MSGS_PER_S = 50


class State:
    def __init__(self):
        self.last = {k: None for k in UNITS}       # (value, monotonic time) or None
        self.rejected = {k: 0.0 for k in UNITS}    # monotonic time of last rejection
        self.device_id = None
        self.device_connected = False
        self.device_seq = None
        self.msgs = 0
        self.dropped = 0
        self.seq = 0
        self.started = time.monotonic()
        self.clients = set()

    def accept(self, msg: dict) -> list[str]:
        """Validate one device message; returns a list of problems (empty if all fine)."""
        problems = []
        now = time.monotonic()
        for k, (lo, hi) in RANGES.items():
            if k not in msg or msg[k] is None:
                continue
            v = msg[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
                self.rejected[k] = now
                problems.append(f"{k} rejected")
                continue
            self.last[k] = (float(v), now)
        if isinstance(msg.get("seq"), int):
            self.device_seq = msg["seq"]
        return problems

    def frame(self) -> dict:
        now = time.monotonic()
        meas = {}
        for k, unit in UNITS.items():
            entry = self.last[k]
            if self.rejected[k] and (entry is None or self.rejected[k] > entry[1]) and now - self.rejected[k] <= STALE_S:
                val, q = None, "rejected"
            elif entry is None:
                val, q = None, "missing"
            elif now - entry[1] > STALE_S:
                val, q = None, "stale"
            else:
                val = round(entry[0], 1) if k == "temperature" else round(entry[0])
                q = "measured"
            meas[k] = {"value": val, "unit": unit, "source": "esp32-hardware", "quality": q}
        self.seq += 1
        return {"message_type": "telemetry", "schema_version": "0.1", "sequence": self.seq,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "elapsed_seconds": round(now - self.started, 3), "measurements": meas}

    def status(self) -> dict:
        return {"message_type": "bridge_status", "label": "ESP32 HARDWARE BRIDGE",
                "device_connected": self.device_connected, "device_id": self.device_id,
                "device_seq": self.device_seq, "messages": self.msgs, "dropped": self.dropped,
                "stale_after_s": STALE_S, "rate_hz": HZ}


STATE = State()


async def ingest_handler(ws):
    """One ESP32 at a time; a second device is refused so data cannot mix."""
    if ws.request is not None and ws.request.path not in ("/ingest", "/ingest/"):
        await ws.close(1008, "use /ingest")
        return
    if STATE.device_connected:
        await ws.close(1013, "another device is connected")
        return
    STATE.device_connected = True
    window_start, count = time.monotonic(), 0
    try:
        async for raw in ws:
            count += 1
            if time.monotonic() - window_start >= 1:
                window_start, count = time.monotonic(), 1
            if count > MAX_MSGS_PER_S or not isinstance(raw, str) or len(raw) > MAX_MSG:
                STATE.dropped += 1
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                STATE.dropped += 1
                continue
            if not isinstance(msg, dict):
                STATE.dropped += 1
                continue
            if not ALLOW_NO_TOKEN and not hmac.compare_digest(str(msg.get("token", "")), TOKEN):
                await ws.send(json.dumps({"ok": False, "error": "bad token"}))
                await ws.close(1008, "bad token")
                return
            STATE.device_id = str(msg.get("device_id", "unknown"))[:32]
            STATE.msgs += 1
            problems = STATE.accept(msg)
            await ws.send(json.dumps({"ok": not problems, "problems": problems, "seq": msg.get("seq")}))
    finally:
        STATE.device_connected = False
        broadcast(STATE.clients, json.dumps(STATE.status()))


async def stream_handler(ws):
    STATE.clients.add(ws)
    try:
        await ws.send(json.dumps(STATE.status()))
        async for _ in ws:  # listen-only, like the Engine
            pass
    finally:
        STATE.clients.discard(ws)


async def ticker():
    period = 1.0 / HZ
    nxt = time.monotonic()
    last_status = 0.0
    while True:
        nxt += period
        if STATE.device_connected or any(v is not None for v in STATE.last.values()):
            broadcast(STATE.clients, json.dumps(STATE.frame()))
        if time.monotonic() - last_status >= 1:
            last_status = time.monotonic()
            broadcast(STATE.clients, json.dumps(STATE.status()))
        await asyncio.sleep(max(0.0, nxt - time.monotonic()))


async def main():
    if not TOKEN and not ALLOW_NO_TOKEN:
        raise SystemExit("Set BRIDGE_TOKEN (shared with the ESP32 firmware) or BRIDGE_ALLOW_NO_TOKEN=1 for a bench test.")
    async with serve(ingest_handler, INGEST_HOST, INGEST_PORT, max_size=MAX_MSG), \
               serve(stream_handler, STREAM_HOST, STREAM_PORT, max_size=1024):
        print(f"ESP32 ingest on ws://{INGEST_HOST}:{INGEST_PORT}/ingest ; app stream on ws://{STREAM_HOST}:{STREAM_PORT}", flush=True)
        await ticker()


if __name__ == "__main__":
    asyncio.run(main())
