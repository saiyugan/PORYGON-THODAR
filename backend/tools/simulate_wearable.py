"""Software stand-in for the THODAR wrist unit (simulated data only).

Sends readings to POST /ingest exactly as the real wrist unit will
(docs/thodar_device_contract.md). Register the device in the patient app with
kind "simulator" first: the server then labels every reading `simulated`, so
simulated data can never pass as a real measurement.

    python tools/simulate_wearable.py --serial SIM-001 --key <device key> [--interval 10]
    python tools/simulate_wearable.py ... --backfill-hours 6     # send past readings, then stop

Options --gap-every N makes every Nth hour lose 15 minutes of data and report a
disconnection, so the reports' data-quality section can be demonstrated.

The measurement types (heart_rate, spo2, temperature, resp_rate) are the ones
the existing Engine simulates; they are not a statement of what the real ring
hardware measures. Values are illustrative and do not represent a person.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

# name -> (unit, baseline, low, high, step, decimals)
SIGNALS = {
    "heart_rate": ("bpm", 76.0, 58.0, 104.0, 1.2, 0),
    "spo2": ("%", 97.0, 94.0, 99.0, 0.3, 0),
    "temperature": ("degC", 36.6, 36.1, 37.3, 0.03, 1),
    "resp_rate": ("breaths/min", 15.0, 11.0, 21.0, 0.3, 0),
}


class Walk:
    """Bounded, mean-reverting random walk per signal (like engine/simulator.py)."""

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.state = {k: v[1] for k, v in SIGNALS.items()}

    def step(self) -> dict[str, tuple[float, str]]:
        out = {}
        for k, (unit, base, lo, hi, step, dec) in SIGNALS.items():
            x = self.state[k] + 0.08 * (base - self.state[k]) + self.rng.gauss(0, step)
            self.state[k] = min(hi, max(lo, x))
            out[k] = (round(self.state[k], dec), unit)
        return out


def readings_at(walk: Walk, t: datetime) -> list[dict]:
    iso = t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return [{"type": k, "value": v, "unit": u, "observed_at": iso, "quality": "valid"} for k, (v, u) in walk.step().items()]


def post(base: str, key: str, body: dict) -> dict:
    req = urllib.request.Request(f"{base}/ingest", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Thodar-Device-Key": key})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


def backfill(base: str, key: str, serial: str, hours: float, interval_s: int, gap_every: int, seed: int | None,
             now: datetime | None = None, send=post) -> dict:
    """Send readings for the last `hours`, oldest first, in batches."""
    now = now or datetime.now(timezone.utc)
    walk, t = Walk(seed), now - timedelta(hours=hours)
    totals = {"accepted": 0, "duplicates": 0, "rejected": 0}
    batch, events = [], []
    while t < now:
        hour_index = int((t - (now - timedelta(hours=hours))).total_seconds() // 3600)
        in_gap = gap_every and hour_index % gap_every == gap_every - 1 and 20 <= t.minute < 35
        if in_gap and t.minute == 20 and t.second < interval_s:
            events.append({"event": "disconnected", "occurred_at": t.isoformat(), "detail": "simulated signal loss"})
        if in_gap and t.minute == 34 and t.second < interval_s:
            events.append({"event": "connected", "occurred_at": (t + timedelta(minutes=1)).isoformat()})
        if not in_gap:
            batch.extend(readings_at(walk, t))
        if len(batch) >= 1600:
            _flush(base, key, serial, batch, events, totals, send)
            batch, events = [], []
        t += timedelta(seconds=interval_s)
    _flush(base, key, serial, batch, events, totals, send)
    return totals


def _flush(base, key, serial, batch, events, totals, send):
    if not batch and not events:
        return
    r = send(base, key, {"serial": serial, "measurements": batch, "status_events": events})
    totals["accepted"] += r["accepted"]
    totals["duplicates"] += r["duplicates"]
    totals["rejected"] += len(r["rejected"])


def live(base: str, key: str, serial: str, interval_s: int, seed: int | None) -> None:
    walk = Walk(seed)
    pending: list[dict] = []
    print(f"Sending SIMULATED readings for {serial} every {interval_s} s to {base}. Ctrl+C to stop.")
    send_event = [{"event": "connected", "occurred_at": datetime.now(timezone.utc).isoformat()}]
    while True:
        pending.extend(readings_at(walk, datetime.now(timezone.utc)))
        try:
            r = post(base, key, {"serial": serial, "measurements": pending[-2000:], "status_events": send_event})
            print(f"{datetime.now():%H:%M:%S} accepted {r['accepted']} duplicates {r['duplicates']} rejected {len(r['rejected'])}")
            pending, send_event = [], []
        except (urllib.error.URLError, OSError) as e:  # store and forward, like the wrist unit should
            print(f"{datetime.now():%H:%M:%S} server not reachable ({e}); keeping {len(pending)} readings to resend")
        time.sleep(interval_s)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8770")
    ap.add_argument("--serial", required=True)
    ap.add_argument("--key", required=True, help="device key shown once at registration")
    ap.add_argument("--interval", type=int, default=10, help="seconds between readings (default 10)")
    ap.add_argument("--backfill-hours", type=float, default=0)
    ap.add_argument("--gap-every", type=int, default=3, help="every Nth backfilled hour has a 15-min gap (0 = never)")
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args(argv)
    if not 1 <= a.interval <= 3600:
        ap.error("--interval must be between 1 and 3600 seconds")
    try:
        if a.backfill_hours:
            print(backfill(a.base, a.key, a.serial, a.backfill_hours, a.interval, a.gap_every, a.seed))
            return 0
        live(a.base, a.key, a.serial, a.interval, a.seed)
    except urllib.error.HTTPError as e:
        print(f"Server refused the request: HTTP {e.code} {e.read().decode(errors='replace')[:300]}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
