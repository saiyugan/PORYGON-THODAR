"""Client for checking telemetry schema, sequence continuity, and arrival rate."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from datetime import datetime, timedelta

try:
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed
except ImportError:
    sys.exit("The 'websockets' package is missing. Run: pip install -r requirements.txt")

import config

REQUIRED_FIELDS = (
    "message_type",
    "schema_version",
    "sequence",
    "timestamp_utc",
    "elapsed_seconds",
    "measurements",
)
EXPECTED_UNITS = {
    "heart_rate": "bpm",
    "spo2": "%",
    "temperature": "degC",
    "resp_rate": "breaths/min",
}
MEASUREMENT_FIELDS = ("value", "unit", "source", "quality")


def _is_finite_number(value: object) -> bool:
    """Accept JSON numbers but reject booleans, NaN, and infinity."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isinstance(value, int) or math.isfinite(value)


def _is_utc_timestamp(value: object) -> bool:
    """Accept ISO-8601 timestamps whose explicit offset is UTC."""
    if not isinstance(value, str) or "T" not in value:
        return False
    if value.endswith("Z"):
        normalized = value[:-1] + "+00:00"
    elif value.endswith("+00:00"):
        normalized = value
    else:
        return False

    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() == timedelta(0)


def check_message(msg: object) -> list[str]:
    """Return validation problems; an empty list means the message is valid."""
    if not isinstance(msg, dict):
        return ["root must be a JSON object"]

    problems = [
        f"missing field '{field}'"
        for field in REQUIRED_FIELDS
        if field not in msg
    ]

    if "message_type" in msg and msg["message_type"] != "telemetry":
        problems.append("message_type must be 'telemetry'")
    if "schema_version" in msg and msg["schema_version"] != "0.1":
        problems.append("schema_version must be '0.1'")

    sequence = msg.get("sequence")
    if type(sequence) is not int or sequence <= 0:
        problems.append("sequence must be a positive integer")

    if "timestamp_utc" in msg and not _is_utc_timestamp(msg["timestamp_utc"]):
        problems.append("timestamp_utc must be a valid UTC ISO-8601 timestamp")

    elapsed = msg.get("elapsed_seconds")
    if not _is_finite_number(elapsed) or elapsed < 0:
        problems.append("elapsed_seconds must be finite and nonnegative")

    measurements = msg.get("measurements")
    if not isinstance(measurements, dict):
        problems.append("measurements must be an object")
        return problems

    for name, expected_unit in EXPECTED_UNITS.items():
        if name not in measurements:
            problems.append(f"missing measurement '{name}'")
            continue

        item = measurements[name]
        if not isinstance(item, dict):
            problems.append(f"measurement '{name}' must be an object")
            continue

        for field in MEASUREMENT_FIELDS:
            if field not in item:
                problems.append(f"measurement '{name}' is missing '{field}'")

        if "value" in item and not _is_finite_number(item["value"]):
            problems.append(f"measurement '{name}' value must be a finite number")
        if "unit" in item and item["unit"] != expected_unit:
            problems.append(f"measurement '{name}' unit must be '{expected_unit}'")
        if "source" in item and item["source"] != "simulated":
            problems.append(f"measurement '{name}' source must be 'simulated'")
        if "quality" in item and item["quality"] != "valid":
            problems.append(f"measurement '{name}' quality must be 'valid'")

    return problems


def positive_int(value: str) -> int:
    """argparse type that accepts only a positive message count."""
    try:
        count = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("count must be a positive integer") from None
    if count <= 0:
        raise argparse.ArgumentTypeError("count must be greater than zero")
    return count


async def run(url: str, count: int | None, quiet: bool) -> int:
    arrival_times: list[float] = []
    last_sequence: int | None = None
    sequence_errors = 0
    bad_messages = 0

    async with connect(url) as websocket:
        print(f"[client] Connected to {url}")
        try:
            async for frame in websocket:
                arrival_times.append(time.monotonic())
                if not isinstance(frame, str):
                    bad_messages += 1
                    print("[client] Received an unsupported binary frame")
                    if count is not None and len(arrival_times) >= count:
                        break
                    continue

                try:
                    msg = json.loads(frame)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    bad_messages += 1
                    print("[client] Received invalid JSON")
                    if count is not None and len(arrival_times) >= count:
                        break
                    continue

                problems = check_message(msg)
                if problems:
                    bad_messages += 1
                    print(f"[client] Bad message: {problems}")

                sequence = msg.get("sequence") if isinstance(msg, dict) else None
                if type(sequence) is int and sequence > 0:
                    if (
                        last_sequence is not None
                        and sequence != last_sequence + 1
                    ):
                        sequence_errors += 1
                        print(
                            f"[client] Sequence error: {last_sequence} -> {sequence}"
                        )
                    last_sequence = sequence

                if not quiet and not problems:
                    measurements = msg["measurements"]
                    print(
                        f"#{sequence:>5}  "
                        f"HR {measurements['heart_rate']['value']} bpm  "
                        f"SpO2 {measurements['spo2']['value']}%  "
                        f"Temp {measurements['temperature']['value']} degC  "
                        f"RR {measurements['resp_rate']['value']} breaths/min"
                    )

                if count is not None and len(arrival_times) >= count:
                    break
        except ConnectionClosed:
            print("[client] Server closed the connection.")

    received = len(arrival_times)
    print(
        f"\n[client] Received {received} messages, {bad_messages} bad, "
        f"{sequence_errors} sequence errors"
    )

    count_shortfall = count is not None and received < count
    if count_shortfall:
        print(f"[client] Expected {count} messages but received {received}.")

    if received >= 3:
        gaps_ms = [
            (later - earlier) * 1000
            for earlier, later in zip(arrival_times, arrival_times[1:])
        ]
        elapsed = arrival_times[-1] - arrival_times[0]
        rate = (received - 1) / elapsed
        print(
            f"[client] Observed rate: {rate:.2f} messages/second; "
            f"gap mean {statistics.mean(gaps_ms):.1f} ms, "
            f"std {statistics.pstdev(gaps_ms):.1f} ms, "
            f"min {min(gaps_ms):.1f}, max {max(gaps_ms):.1f}"
        )

    return (
        0
        if bad_messages == 0 and sequence_errors == 0 and not count_shortfall
        else 1
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Engine test client")
    parser.add_argument(
        "--url",
        default=None,
        help="WebSocket URL (default: ws://127.0.0.1:ENGINE_PORT)",
    )
    parser.add_argument(
        "--count",
        type=positive_int,
        default=None,
        help="stop after N messages (must be greater than zero)",
    )
    parser.add_argument(
        "--quiet", action="store_true", help="don't print each valid message"
    )
    args = parser.parse_args()

    try:
        settings = config.load_settings()
    except config.ConfigError as error:
        parser.error(str(error))

    url = args.url or f"ws://127.0.0.1:{settings.port}"
    try:
        exit_code = asyncio.run(run(url, args.count, args.quiet))
    except KeyboardInterrupt:
        print("\n[client] Stopped.")
        return
    except OSError as error:
        sys.exit(
            f"[client] Could not connect to {url}. "
            f"Is server.py running? ({error})"
        )
    except ValueError as error:
        sys.exit(f"[client] Invalid WebSocket URL: {error}")

    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()

