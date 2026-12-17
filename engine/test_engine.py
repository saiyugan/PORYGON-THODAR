"""Standard-library regression tests for Engine v0.1 stabilization."""
from __future__ import annotations

import asyncio
import json
import math
import random
import time
import unittest

import config
import server
import simulator
import test_client
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed


def valid_message() -> dict[str, object]:
    return {
        "message_type": "telemetry",
        "schema_version": "0.1",
        "sequence": 1,
        "timestamp_utc": "2026-12-09T12:00:00.123Z",
        "elapsed_seconds": 0.1,
        "measurements": {
            "heart_rate": {
                "value": 82,
                "unit": "bpm",
                "source": "simulated",
                "quality": "valid",
            },
            "spo2": {
                "value": 97,
                "unit": "%",
                "source": "simulated",
                "quality": "valid",
            },
            "temperature": {
                "value": 36.4,
                "unit": "degC",
                "source": "simulated",
                "quality": "valid",
            },
            "resp_rate": {
                "value": 16,
                "unit": "breaths/min",
                "source": "simulated",
                "quality": "valid",
            },
        },
    }


class ConfigTests(unittest.TestCase):
    def test_defaults(self) -> None:
        settings = config.load_settings({})
        self.assertEqual(settings.host, "127.0.0.1")
        self.assertEqual(settings.port, 8765)
        self.assertEqual(settings.broadcast_hz, 10.0)

    def test_valid_custom_settings(self) -> None:
        settings = config.load_settings(
            {
                "ENGINE_HOST": "localhost",
                "ENGINE_PORT": "9000",
                "ENGINE_HZ": "20",
            }
        )
        self.assertEqual(settings.host, "localhost")
        self.assertEqual(settings.port, 9000)
        self.assertEqual(settings.broadcast_hz, 20.0)

    def test_valid_setting_boundaries(self) -> None:
        lowest = config.load_settings(
            {"ENGINE_PORT": "1", "ENGINE_HZ": "0.001"}
        )
        highest = config.load_settings(
            {"ENGINE_PORT": "65535", "ENGINE_HZ": "100"}
        )
        self.assertEqual(lowest.port, 1)
        self.assertEqual(lowest.broadcast_hz, 0.001)
        self.assertEqual(highest.port, 65535)
        self.assertEqual(highest.broadcast_hz, 100.0)

    def test_invalid_settings_are_rejected(self) -> None:
        invalid_values = (
            {"ENGINE_HOST": ""},
            {"ENGINE_HOST": "not a host"},
            {"ENGINE_PORT": "not-a-number"},
            {"ENGINE_PORT": "0"},
            {"ENGINE_PORT": "65536"},
            {"ENGINE_HZ": "not-a-number"},
            {"ENGINE_HZ": "0"},
            {"ENGINE_HZ": "-1"},
            {"ENGINE_HZ": "nan"},
            {"ENGINE_HZ": "inf"},
            {"ENGINE_HZ": "101"},
        )
        for environ in invalid_values:
            with self.subTest(environ=environ):
                with self.assertRaises(config.ConfigError):
                    config.load_settings(environ)


class MessageValidationTests(unittest.TestCase):
    def test_valid_provisional_message(self) -> None:
        self.assertEqual(test_client.check_message(valid_message()), [])

    def test_non_object_root_is_rejected(self) -> None:
        self.assertIn("root must be a JSON object", test_client.check_message(None))

    def test_boolean_sequence_is_not_an_integer(self) -> None:
        message = valid_message()
        message["sequence"] = True
        self.assertTrue(test_client.check_message(message))

    def test_nonfinite_measurement_is_rejected(self) -> None:
        message = valid_message()
        message["measurements"]["spo2"]["value"] = float("nan")
        self.assertTrue(test_client.check_message(message))

    def test_non_utc_timestamp_is_rejected(self) -> None:
        message = valid_message()
        message["timestamp_utc"] = "2026-12-09T12:00:00.123+01:00"
        self.assertTrue(test_client.check_message(message))

    def test_generated_message_keeps_the_provisional_contract(self) -> None:
        readings = simulator.BaselineSimulator(random.Random(7)).next_readings()
        message = server.build_message(12, 1.2, readings)
        self.assertEqual(set(message), set(test_client.REQUIRED_FIELDS))
        self.assertEqual(test_client.check_message(message), [])
        measurements = message["measurements"]
        self.assertEqual(
            set(measurements),
            {"heart_rate", "spo2", "temperature", "resp_rate"},
        )
        for name, expected_unit in test_client.EXPECTED_UNITS.items():
            self.assertEqual(
                set(measurements[name]), set(test_client.MEASUREMENT_FIELDS)
            )
            self.assertEqual(measurements[name]["unit"], expected_unit)
            self.assertEqual(measurements[name]["source"], "simulated")
            self.assertEqual(measurements[name]["quality"], "valid")


class SimulatorTests(unittest.TestCase):
    def test_first_readings_are_the_configured_baselines(self) -> None:
        instance = simulator.BaselineSimulator(random.Random(11))
        readings = instance.next_readings()
        self.assertEqual(
            readings,
            {profile.name: profile.baseline for profile in simulator.PROFILES},
        )

    def test_all_measurements_change_over_time(self) -> None:
        instance = simulator.BaselineSimulator(random.Random(2026))
        first = instance.next_readings()
        changed: set[str] = set()
        for _ in range(5000):
            current = instance.next_readings()
            changed.update(
                name for name in first if current[name] != first[name]
            )
        self.assertEqual(changed, set(first))

    def test_values_are_finite_bounded_and_smooth(self) -> None:
        instance = simulator.BaselineSimulator(random.Random(2026))
        profile_by_name = {p.name: p for p in simulator.PROFILES}
        allowed_display_steps = {
            "heart_rate": 1,
            "spo2": 1,
            "temperature": 0.1000001,
            "resp_rate": 1,
        }
        previous = instance.next_readings()
        for _ in range(5000):
            current = instance.next_readings()
            for name, value in current.items():
                profile = profile_by_name[name]
                self.assertTrue(math.isfinite(value))
                self.assertGreaterEqual(value, profile.minimum)
                self.assertLessEqual(value, profile.maximum)
                self.assertLessEqual(
                    abs(value - previous[name]), allowed_display_steps[name]
                )
            previous = current

    def test_seeded_generators_are_reproducible(self) -> None:
        first = simulator.BaselineSimulator(random.Random(1234))
        second = simulator.BaselineSimulator(random.Random(1234))
        first_run = [first.next_readings() for _ in range(1000)]
        second_run = [second.next_readings() for _ in range(1000)]
        self.assertEqual(first_run, second_run)


class CountingSimulator(simulator.BaselineSimulator):
    def __init__(self) -> None:
        super().__init__(random.Random(42))
        self.generated = 0
        self.history: list[dict[str, int | float]] = []

    def next_readings(self) -> dict[str, int | float]:
        self.generated += 1
        readings = super().next_readings()
        self.history.append(readings)
        return readings


class BroadcastIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.settings = config.EngineSettings(
            host="127.0.0.1", port=0, broadcast_hz=10.0
        )
        self.simulator = CountingSimulator()
        self.websocket_server = await serve(server.handle_client, "127.0.0.1", 0)
        port = self.websocket_server.sockets[0].getsockname()[1]
        self.url = f"ws://127.0.0.1:{port}"
        self.broadcast_task = asyncio.create_task(
            server.broadcast_loop(self.settings, self.simulator)
        )

    async def asyncTearDown(self) -> None:
        if not self.broadcast_task.done():
            self.broadcast_task.cancel()
        await asyncio.gather(self.broadcast_task, return_exceptions=True)
        self.websocket_server.close()
        await self.websocket_server.wait_closed()

    async def _receive(self, websocket) -> dict[str, object]:
        frame = await asyncio.wait_for(websocket.recv(), timeout=2)
        self.assertIsInstance(frame, str)
        message = json.loads(frame)
        self.assertEqual(test_client.check_message(message), [])
        return message

    def _assert_matches_generated_snapshot(self, message: dict[str, object]) -> None:
        sequence = message["sequence"]
        self.assertIs(type(sequence), int)
        expected = self.simulator.history[sequence - 1]
        measurements = message["measurements"]
        for name, value in expected.items():
            self.assertEqual(measurements[name]["value"], value)

    async def test_clients_share_updates_and_disconnect_independently(self) -> None:
        async with connect(self.url) as first, connect(self.url) as second:
            left, right = await asyncio.gather(
                self._receive(first), self._receive(second)
            )
            for _ in range(10):
                if left["sequence"] == right["sequence"]:
                    break
                if left["sequence"] < right["sequence"]:
                    left = await self._receive(first)
                else:
                    right = await self._receive(second)
            self.assertEqual(left["sequence"], right["sequence"])
            self.assertEqual(left, right)
            self._assert_matches_generated_snapshot(left)

            previous_sequence = left["sequence"]
            for _ in range(4):
                left, right = await asyncio.gather(
                    self._receive(first), self._receive(second)
                )
                self.assertEqual(left, right)
                self.assertEqual(left["sequence"], right["sequence"])
                self.assertEqual(left["sequence"], previous_sequence + 1)
                self._assert_matches_generated_snapshot(left)
                previous_sequence = left["sequence"]

            latest_sequence = left["sequence"]
            self.assertEqual(self.simulator.generated, latest_sequence)

            await first.close(code=1000, reason="clean disconnect test")
            continued = await self._receive(second)
            self.assertEqual(continued["sequence"], latest_sequence + 1)

            abrupt, survivor = await asyncio.gather(
                connect(self.url), connect(self.url)
            )
            try:
                await self._receive(abrupt)
                await self._receive(survivor)
                transport = abrupt.transport
                self.assertIsNotNone(transport)
                transport.abort()
                await asyncio.sleep(0.05)
                survivor_message = await self._receive(survivor)
                self.assertEqual(test_client.check_message(survivor_message), [])
            finally:
                await asyncio.gather(
                    abrupt.close(), survivor.close(), return_exceptions=True
                )

    async def test_broadcast_remains_approximately_ten_hz(self) -> None:
        async with connect(self.url) as websocket:
            timestamps: list[float] = []
            for _ in range(21):
                message = await self._receive(websocket)
                timestamps.append(time.monotonic())
            measured_hz = (len(timestamps) - 1) / (
                timestamps[-1] - timestamps[0]
            )
            self.assertGreaterEqual(measured_hz, 8.0)
            self.assertLessEqual(measured_hz, 12.0)


class FakeWebSocket:
    def __init__(self, block_first_send: bool = True) -> None:
        self.sent_sequences: list[int] = []
        self.first_send_started = asyncio.Event()
        self.second_send_started = asyncio.Event()
        self.release_first_send = asyncio.Event()
        self.block_first_send = block_first_send

    async def send(self, text: str) -> None:
        message = json.loads(text)
        self.sent_sequences.append(message["sequence"])
        if len(self.sent_sequences) == 1:
            self.first_send_started.set()
            if self.block_first_send:
                await self.release_first_send.wait()
        elif len(self.sent_sequences) == 2:
            self.second_send_started.set()

    async def close(self, code: int = 1000, reason: str = "") -> None:
        return None


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_slow_sender_gets_inflight_and_latest_pending_update(self) -> None:
        previous_total = server.total_dropped_updates
        server.total_dropped_updates = 0
        fake_socket = FakeWebSocket()
        session = server.ClientSession(
            websocket=fake_socket,  # type: ignore[arg-type]
            address="test-client",
            outgoing=asyncio.Queue(maxsize=1),
        )
        sender = asyncio.create_task(server._send_queued_messages(session))
        try:
            server.queue_telemetry(session, json.dumps({"sequence": 1}))
            await asyncio.wait_for(fake_socket.first_send_started.wait(), timeout=1)

            server.queue_telemetry(session, json.dumps({"sequence": 2}))
            server.queue_telemetry(session, json.dumps({"sequence": 3}))

            self.assertEqual(session.outgoing.qsize(), 1)
            self.assertEqual(
                json.loads(session.outgoing.get_nowait())["sequence"], 3
            )
            self.assertEqual(session.dropped_updates, 1)
            self.assertEqual(server.total_dropped_updates, 1)

            # Put the latest item back so the real sender loop consumes it.
            server.queue_telemetry(session, json.dumps({"sequence": 3}))
            fake_socket.release_first_send.set()
            await asyncio.wait_for(fake_socket.second_send_started.wait(), timeout=1)
            self.assertEqual(fake_socket.sent_sequences, [1, 3])
        finally:
            fake_socket.release_first_send.set()
            if not sender.done():
                sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)
            server.total_dropped_updates = previous_total

    async def test_slow_sender_does_not_block_fast_sender(self) -> None:
        slow_socket = FakeWebSocket()
        fast_socket = FakeWebSocket(block_first_send=False)
        slow = server.ClientSession(
            websocket=slow_socket,  # type: ignore[arg-type]
            address="slow-client",
            outgoing=asyncio.Queue(maxsize=1),
        )
        fast = server.ClientSession(
            websocket=fast_socket,  # type: ignore[arg-type]
            address="fast-client",
            outgoing=asyncio.Queue(maxsize=1),
        )
        senders = [
            asyncio.create_task(server._send_queued_messages(session))
            for session in (slow, fast)
        ]
        try:
            server.queue_telemetry(slow, json.dumps({"sequence": 1}))
            server.queue_telemetry(fast, json.dumps({"sequence": 1}))
            await asyncio.wait_for(slow_socket.first_send_started.wait(), timeout=1)
            await asyncio.wait_for(fast_socket.first_send_started.wait(), timeout=1)
            self.assertEqual(fast_socket.sent_sequences, [1])
            self.assertFalse(senders[0].done())
        finally:
            slow_socket.release_first_send.set()
            for sender in senders:
                if not sender.done():
                    sender.cancel()
            await asyncio.gather(*senders, return_exceptions=True)


class SimulatorBehaviourTests(unittest.TestCase):
    """Extra v0.2 checks: direction, seeds, precision, step limits, rate."""

    PROFILE_BY_NAME = {p.name: p for p in simulator.PROFILES}

    def test_values_move_both_up_and_down_and_return_toward_baseline(self) -> None:
        instance = simulator.BaselineSimulator(random.Random(7))
        baseline = instance.next_readings()
        seen_above = {name: False for name in baseline}
        seen_below = {name: False for name in baseline}
        returned = {name: False for name in baseline}
        for _ in range(20000):
            current = instance.next_readings()
            for name, value in current.items():
                if value > baseline[name]:
                    seen_above[name] = True
                elif value < baseline[name]:
                    seen_below[name] = True
                elif seen_above[name] or seen_below[name]:
                    returned[name] = True
        self.assertTrue(all(seen_above.values()), seen_above)
        self.assertTrue(all(seen_below.values()), seen_below)
        self.assertTrue(all(returned.values()), returned)

    def test_different_seeds_differ_but_share_the_baseline(self) -> None:
        first = simulator.BaselineSimulator(random.Random(1))
        second = simulator.BaselineSimulator(random.Random(2))
        self.assertEqual(first.next_readings(), second.next_readings())
        first_run = [first.next_readings() for _ in range(500)]
        second_run = [second.next_readings() for _ in range(500)]
        self.assertNotEqual(first_run, second_run)

    def test_unseeded_simulator_still_starts_at_baseline(self) -> None:
        readings = simulator.BaselineSimulator().next_readings()
        self.assertEqual(
            readings, {p.name: p.baseline for p in simulator.PROFILES}
        )

    def test_display_precision_and_types_are_preserved(self) -> None:
        instance = simulator.BaselineSimulator(random.Random(99))
        for _ in range(3000):
            for name, value in instance.next_readings().items():
                profile = self.PROFILE_BY_NAME[name]
                if profile.precision == 0:
                    self.assertIs(type(value), int, name)
                else:
                    self.assertIs(type(value), float, name)
                    self.assertEqual(value, round(value, profile.precision))

    def test_internal_change_never_exceeds_the_step_limit(self) -> None:
        for hz in (1.0, 10.0, 20.0, 100.0):
            with self.subTest(hz=hz):
                instance = simulator.BaselineSimulator(
                    random.Random(5), dt=1.0 / hz
                )
                previous = dict(instance._values)
                for _ in range(5000):
                    instance.next_readings()
                    for name, value in instance._values.items():
                        self.assertTrue(math.isfinite(value))
                        self.assertLessEqual(
                            abs(value - previous[name]),
                            instance.maximum_step(name) + 1e-12,
                        )
                    previous = dict(instance._values)

    def test_step_size_follows_the_broadcast_rate(self) -> None:
        at_10_hz = simulator.BaselineSimulator(dt=0.1)
        at_40_hz = simulator.BaselineSimulator(dt=0.025)
        for profile in simulator.PROFILES:
            self.assertAlmostEqual(
                at_10_hz.maximum_step(profile.name), profile.maximum_step
            )
            # A quarter of the time step gives half the step (square-root law).
            self.assertAlmostEqual(
                at_40_hz.maximum_step(profile.name), profile.maximum_step / 2
            )

    def test_invalid_time_step_is_rejected(self) -> None:
        for bad in (0, -0.1, float("nan"), float("inf")):
            with self.subTest(dt=bad):
                with self.assertRaises(ValueError):
                    simulator.BaselineSimulator(dt=bad)


class ServerSimulatorWiringTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_simulator_uses_the_configured_rate(self) -> None:
        created: list[float] = []

        class RecordingSimulator(simulator.BaselineSimulator):
            def __init__(self, rng=None, dt=simulator.REFERENCE_DT) -> None:
                created.append(dt)
                super().__init__(rng, dt)

        settings = config.EngineSettings(
            host="127.0.0.1", port=0, broadcast_hz=40.0
        )
        original = server.BaselineSimulator
        server.BaselineSimulator = RecordingSimulator
        try:
            task = asyncio.create_task(server.broadcast_loop(settings))
            await asyncio.sleep(0.1)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        finally:
            server.BaselineSimulator = original
        self.assertEqual(len(created), 1)
        self.assertAlmostEqual(created[0], 1 / 40.0)


# --- v0.3 scenario tests -----------------------------------------------------

import hashlib
import os
import socket
import subprocess
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parent
TARGETS = simulator.DETERIORATING_TARGETS
BASELINES = {p.name: float(p.baseline) for p in simulator.PROFILES}

# SHA-256 of 3,000 seeded normal readings produced by the v0.2 simulator
# (seed 2024), recorded before v0.3 was written. Normal must not change.
V02_NORMAL_FINGERPRINTS = {
    10.0: "7d376558b0bcaf6a566e41f5fe2478f4a43622baacc80073e49951c2376eaf1f",
    20.0: "d0439061a38f2b720a34636c355b9c3bd23420d9daede10f7f274948d3d375fb",
}


def _fingerprint(instance: simulator.BaselineSimulator, steps: int) -> str:
    readings = [instance.next_readings() for _ in range(steps)]
    return hashlib.sha256(json.dumps(readings).encode()).hexdigest()


def _mean_internal(instance: simulator.BaselineSimulator, steps: int) -> dict[str, float]:
    totals = {name: 0.0 for name in BASELINES}
    for _ in range(steps):
        instance.next_readings()
        for name, value in instance._values.items():
            totals[name] += value
    return {name: total / steps for name, total in totals.items()}


class ScenarioConfigTests(unittest.TestCase):
    def test_default_scenario_is_normal(self) -> None:
        self.assertEqual(config.load_settings({}).scenario, "normal")

    def test_each_scenario_can_be_selected(self) -> None:
        for name in ("normal", "deteriorating", "recovering"):
            with self.subTest(scenario=name):
                settings = config.load_settings({"ENGINE_SCENARIO": name})
                self.assertEqual(settings.scenario, name)

    def test_scenario_name_ignores_case_and_spaces(self) -> None:
        settings = config.load_settings({"ENGINE_SCENARIO": " Deteriorating "})
        self.assertEqual(settings.scenario, "deteriorating")

    def test_invalid_scenarios_are_rejected(self) -> None:
        for bad in ("", "sick", "deteriorate", "normal2"):
            with self.subTest(value=bad):
                with self.assertRaises(config.ConfigError):
                    config.load_settings({"ENGINE_SCENARIO": bad})

    def test_config_and_simulator_agree_on_scenario_names(self) -> None:
        self.assertEqual(config.SCENARIOS, simulator.SCENARIOS)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class ScenarioStartupTests(unittest.TestCase):
    """Runs the real server.py in a separate process."""

    def _environment(self, **extra: str) -> dict[str, str]:
        env = dict(os.environ)
        env.update(extra)
        env["PYTHONUNBUFFERED"] = "1"
        return env

    def test_startup_log_names_the_selected_scenario(self) -> None:
        for name in ("normal", "deteriorating", "recovering"):
            with self.subTest(scenario=name):
                process = subprocess.Popen(
                    [sys.executable, "-B", "server.py"],
                    cwd=ENGINE_DIR,
                    env=self._environment(
                        ENGINE_SCENARIO=name, ENGINE_PORT=str(_free_port())
                    ),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                try:
                    lines = [process.stdout.readline() for _ in range(2)]
                finally:
                    process.terminate()
                    process.communicate(timeout=10)
                self.assertIn("Server started", lines[0])
                self.assertEqual(lines[1].strip(), f"[engine] Scenario: {name}")

    def test_invalid_scenario_stops_before_the_server_starts(self) -> None:
        result = subprocess.run(
            [sys.executable, "-B", "server.py"],
            cwd=ENGINE_DIR,
            env=self._environment(ENGINE_SCENARIO="sick"),
            capture_output=True,
            text=True,
            timeout=20,
        )
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ENGINE_SCENARIO must be one of", output)
        self.assertNotIn("Server started", output)


class NormalScenarioRegressionTests(unittest.TestCase):
    def test_normal_output_is_identical_to_v02(self) -> None:
        for hz, expected in V02_NORMAL_FINGERPRINTS.items():
            with self.subTest(hz=hz):
                instance = simulator.BaselineSimulator(random.Random(2024), dt=1 / hz)
                self.assertEqual(_fingerprint(instance, 3000), expected)

    def test_explicit_normal_matches_the_default(self) -> None:
        default = simulator.BaselineSimulator(random.Random(8))
        explicit = simulator.BaselineSimulator(random.Random(8), scenario="normal")
        restarted = simulator.BaselineSimulator(random.Random(8))
        restarted.start_scenario("normal")
        self.assertEqual(_fingerprint(default, 500), _fingerprint(explicit, 500))
        self.assertEqual(
            _fingerprint(simulator.BaselineSimulator(random.Random(8)), 500),
            _fingerprint(restarted, 500),
        )


class TransitionScenarioTests(unittest.TestCase):
    """Deteriorating and recovering trajectories (default 120 s transition)."""

    PROFILE_BY_NAME = {p.name: p for p in simulator.PROFILES}

    def test_deteriorating_starts_at_the_normal_baseline(self) -> None:
        instance = simulator.BaselineSimulator(random.Random(1), scenario="deteriorating")
        self.assertEqual(
            instance.next_readings(),
            {p.name: p.baseline for p in simulator.PROFILES},
        )

    def test_recovering_starts_at_the_deteriorating_targets(self) -> None:
        instance = simulator.BaselineSimulator(random.Random(1), scenario="recovering")
        self.assertEqual(instance._values, TARGETS)
        first = instance.next_readings()
        self.assertEqual(first["heart_rate"], 90)
        self.assertEqual(first["temperature"], 36.1)
        self.assertEqual(first["resp_rate"], 19)
        self.assertEqual(first["spo2"], 96)  # 95.5 shown at whole-percent precision

    def test_deteriorating_trends_toward_the_targets(self) -> None:
        for seed in range(5):
            with self.subTest(seed=seed):
                instance = simulator.BaselineSimulator(
                    random.Random(seed), scenario="deteriorating"
                )
                instance.next_readings()
                early = _mean_internal(instance, 100)      # first 10 s
                for _ in range(1100):                       # finish the 120 s
                    instance.next_readings()
                late = _mean_internal(instance, 600)        # next 60 s
                self.assertGreater(late["heart_rate"], early["heart_rate"] + 8 / 3)
                self.assertLess(late["spo2"], early["spo2"] - 1.5 / 3)
                self.assertGreater(late["resp_rate"], early["resp_rate"] + 3 / 3)
                self.assertLess(late["temperature"], early["temperature"] - 0.3 / 3)
                for name, target in TARGETS.items():
                    self.assertAlmostEqual(late[name], target, delta=abs(target - BASELINES[name]) * 0.35)

    def test_recovering_trends_toward_the_baselines(self) -> None:
        for seed in range(5):
            with self.subTest(seed=seed):
                instance = simulator.BaselineSimulator(
                    random.Random(seed), scenario="recovering"
                )
                instance.next_readings()
                early = _mean_internal(instance, 100)
                for _ in range(1100):
                    instance.next_readings()
                late = _mean_internal(instance, 600)
                self.assertLess(late["heart_rate"], early["heart_rate"] - 8 / 3)
                self.assertGreater(late["spo2"], early["spo2"] + 1.5 / 3)
                self.assertLess(late["resp_rate"], early["resp_rate"] - 3 / 3)
                self.assertGreater(late["temperature"], early["temperature"] + 0.3 / 3)
                for name, baseline in BASELINES.items():
                    self.assertAlmostEqual(late[name], baseline, delta=abs(TARGETS[name] - baseline) * 0.35)

    def test_centre_reaches_its_end_exactly_after_the_transition(self) -> None:
        for scenario, end in (("deteriorating", TARGETS), ("recovering", BASELINES)):
            with self.subTest(scenario=scenario):
                instance = simulator.BaselineSimulator(
                    random.Random(0), scenario=scenario, transition_seconds=10
                )
                for _ in range(150):  # 15 s at 10 Hz
                    instance.next_readings()
                for name, value in end.items():
                    self.assertEqual(instance.centre(name), value)

    def test_duration_is_in_real_seconds_at_any_rate(self) -> None:
        # Halfway through a 120 s transition (60 s) the centre is exactly halfway.
        for hz in (1.0, 10.0, 20.0, 100.0):
            with self.subTest(hz=hz):
                instance = simulator.BaselineSimulator(
                    random.Random(0), dt=1 / hz, scenario="deteriorating"
                )
                for _ in range(round(60 * hz)):
                    instance.next_readings()
                for name, target in TARGETS.items():
                    midpoint = (BASELINES[name] + target) / 2
                    self.assertAlmostEqual(instance.centre(name), midpoint, places=6)

    def test_bounds_step_caps_and_finiteness_hold_in_every_scenario(self) -> None:
        for scenario in simulator.SCENARIOS:
            for hz in (1.0, 10.0, 20.0, 100.0):
                with self.subTest(scenario=scenario, hz=hz):
                    instance = simulator.BaselineSimulator(
                        random.Random(13), dt=1 / hz, scenario=scenario
                    )
                    previous = dict(instance._values)
                    for _ in range(round(150 * hz)):  # 150 s covers the transition
                        readings = instance.next_readings()
                        for name, value in instance._values.items():
                            profile = self.PROFILE_BY_NAME[name]
                            self.assertTrue(math.isfinite(value))
                            self.assertGreaterEqual(value, profile.minimum)
                            self.assertLessEqual(value, profile.maximum)
                            self.assertLessEqual(
                                abs(value - previous[name]),
                                instance.maximum_step(name) + 1e-12,
                            )
                            self.assertGreaterEqual(readings[name], profile.minimum)
                            self.assertLessEqual(readings[name], profile.maximum)
                        previous = dict(instance._values)

    def test_same_seed_same_path_different_seed_same_start(self) -> None:
        for scenario in ("deteriorating", "recovering"):
            with self.subTest(scenario=scenario):
                a = simulator.BaselineSimulator(random.Random(5), scenario=scenario)
                b = simulator.BaselineSimulator(random.Random(5), scenario=scenario)
                c = simulator.BaselineSimulator(random.Random(6), scenario=scenario)
                self.assertEqual(a.next_readings(), c.next_readings())
                b.next_readings()
                run_a = [a.next_readings() for _ in range(1000)]
                run_b = [b.next_readings() for _ in range(1000)]
                run_c = [c.next_readings() for _ in range(1000)]
                self.assertEqual(run_a, run_b)
                self.assertNotEqual(run_a, run_c)

    def test_invalid_scenario_and_duration_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            simulator.BaselineSimulator(scenario="sick")
        with self.assertRaises(ValueError):
            simulator.BaselineSimulator().start_scenario("sick")
        for bad in (0, -5, float("nan"), float("inf")):
            with self.subTest(transition_seconds=bad):
                with self.assertRaises(ValueError):
                    simulator.BaselineSimulator(transition_seconds=bad)


class ServerScenarioWiringTests(unittest.IsolatedAsyncioTestCase):
    async def test_broadcast_loop_starts_the_configured_scenario(self) -> None:
        started: list[str] = []

        class RecordingSimulator(simulator.BaselineSimulator):
            def start_scenario(self, scenario: str) -> None:
                started.append(scenario)
                super().start_scenario(scenario)

        settings = config.EngineSettings(
            host="127.0.0.1", port=0, broadcast_hz=10.0, scenario="recovering"
        )
        original = server.BaselineSimulator
        server.BaselineSimulator = RecordingSimulator
        try:
            task = asyncio.create_task(server.broadcast_loop(settings))
            await asyncio.sleep(0.15)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        finally:
            server.BaselineSimulator = original
        # "normal" from the constructor, then the configured scenario once.
        self.assertEqual(started, ["normal", "recovering"])


class DeterioratingCountingSimulator(CountingSimulator):
    def __init__(self) -> None:
        super().__init__()
        self.start_scenario("deteriorating")


class DeterioratingBroadcastIntegrationTests(BroadcastIntegrationTests):
    """Re-runs the existing two-client, disconnect and rate tests while the
    deteriorating scenario is active."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.broadcast_task.cancel()
        await asyncio.gather(self.broadcast_task, return_exceptions=True)
        self.simulator = DeterioratingCountingSimulator()
        self.broadcast_task = asyncio.create_task(
            server.broadcast_loop(self.settings, self.simulator)
        )


if __name__ == "__main__":
    unittest.main()

