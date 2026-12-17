"""Small bounded simulator for the provisional telemetry stream.

v0.3 adds three illustrative scenarios (normal, deteriorating, recovering).
They are smooth demonstration trajectories, not a model of any real patient.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import random


@dataclass(frozen=True)
class MeasurementProfile:
    """Parameters for one illustrative, mean-reverting measurement."""

    name: str
    baseline: float
    minimum: float
    maximum: float
    precision: int
    mean_reversion: float
    noise_stddev: float
    maximum_step: float


# The per-update parameters below (mean_reversion, noise_stddev, maximum_step)
# are tuned for REFERENCE_DT, the time between messages at the default 10 Hz.
# For other broadcast rates the simulator rescales them (see _advance), so the
# values drift at the same speed per second whatever ENGINE_HZ is set to.
REFERENCE_DT = 0.1

# These are demonstration ranges, not clinically validated reference ranges.
PROFILES: tuple[MeasurementProfile, ...] = (
    MeasurementProfile(
        name="heart_rate",
        baseline=82,
        minimum=72,
        maximum=92,
        precision=0,
        mean_reversion=0.02,
        noise_stddev=0.22,
        maximum_step=0.65,
    ),
    MeasurementProfile(
        name="spo2",
        baseline=97,
        minimum=95,
        maximum=99,
        precision=0,
        mean_reversion=0.01,
        noise_stddev=0.06,
        maximum_step=0.22,
    ),
    MeasurementProfile(
        name="temperature",
        baseline=36.4,
        minimum=36.0,
        maximum=36.8,
        precision=1,
        mean_reversion=0.005,
        noise_stddev=0.006,
        maximum_step=0.018,
    ),
    MeasurementProfile(
        name="resp_rate",
        baseline=16,
        minimum=12,
        maximum=20,
        precision=0,
        mean_reversion=0.01,
        noise_stddev=0.09,
        maximum_step=0.18,
    ),
)
_PROFILE_BY_NAME = {profile.name: profile for profile in PROFILES}

# --- Scenarios (v0.3) -------------------------------------------------------
# A scenario only moves the point each value is gently pulled toward (its
# "centre"). The random wandering, step caps and bounds are exactly the same as
# the normal v0.2 behaviour.
SCENARIOS: tuple[str, ...] = ("normal", "deteriorating", "recovering")

# Illustrative end points for the deteriorating scenario (and start points for
# recovering). Demonstration values only, not clinical thresholds. The small
# temperature fall is an arbitrary illustrative choice, not a claim about how
# real patients behave or where temperature is measured.
DETERIORATING_TARGETS: dict[str, float] = {
    "heart_rate": 90.0,
    "spo2": 95.5,
    "temperature": 36.1,
    "resp_rate": 19.0,
}

# Real seconds a deteriorating or recovering transition takes, at any ENGINE_HZ.
DEFAULT_TRANSITION_SECONDS = 120.0


def smoothstep(progress: float) -> float:
    """Ease from 0 to 1: slow start, faster middle, slow finish (3p^2 - 2p^3)."""
    p = min(1.0, max(0.0, progress))
    return p * p * (3.0 - 2.0 * p)


def _display_value(value: float, profile: MeasurementProfile) -> int | float:
    rounded = round(value, profile.precision)
    bounded = min(profile.maximum, max(profile.minimum, rounded))
    if profile.precision == 0:
        return int(bounded)
    return float(bounded)


class BaselineSimulator:
    """Produce smooth bounded values, starting exactly at each baseline.

    Pass ``random.Random(seed)`` to make a run reproducible in tests. Each call
    returns the current snapshot and advances the internal state once for the
    next telemetry message, so the first snapshot is always the baseline.
    """

    def __init__(
        self,
        rng: random.Random | None = None,
        dt: float = REFERENCE_DT,
        scenario: str = "normal",
        transition_seconds: float = DEFAULT_TRANSITION_SECONDS,
    ) -> None:
        """``dt`` is the time between telemetry messages, i.e. 1 / ENGINE_HZ.

        ``transition_seconds`` sets how long a deteriorating or recovering
        transition lasts in real seconds (tests use a short one).
        """
        if not (isinstance(dt, (int, float)) and math.isfinite(dt) and dt > 0):
            raise ValueError("dt must be a finite number of seconds greater than 0")
        if not (
            isinstance(transition_seconds, (int, float))
            and math.isfinite(transition_seconds)
            and transition_seconds > 0
        ):
            raise ValueError(
                "transition_seconds must be a finite number greater than 0"
            )
        self._rng = rng if rng is not None else random.Random()
        self._dt = float(dt)
        self._transition_seconds = float(transition_seconds)
        # How many "reference steps" one real step is worth (1.0 at 10 Hz).
        scale = dt / REFERENCE_DT
        # The pull toward baseline grows with time, but never past the baseline
        # itself (a fraction above 1 would overshoot and oscillate).
        self._pull_fraction = {
            p.name: min(1.0, p.mean_reversion * scale) for p in PROFILES
        }
        # Random wandering grows with the square root of time (as in a random
        # walk), and the step cap grows the same way so it trims the same share
        # of unusually large draws at every rate.
        self._noise_stddev = {
            p.name: p.noise_stddev * math.sqrt(scale) for p in PROFILES
        }
        self._maximum_step = {
            p.name: p.maximum_step * math.sqrt(scale) for p in PROFILES
        }

        self.start_scenario(scenario)

    @property
    def scenario(self) -> str:
        """Name of the scenario currently running."""
        return self._scenario

    def start_scenario(self, scenario: str) -> None:
        """(Re)start a scenario from its own starting values.

        The server calls this once at startup. It is kept separate so a future
        command handler can start a scenario without touching the maths below.
        """
        if scenario not in SCENARIOS:
            raise ValueError(
                f"Unknown scenario {scenario!r}; choose one of: {', '.join(SCENARIOS)}"
            )
        baselines = {p.name: float(p.baseline) for p in PROFILES}
        if scenario == "deteriorating":
            start, end = baselines, dict(DETERIORATING_TARGETS)
        elif scenario == "recovering":
            start, end = dict(DETERIORATING_TARGETS), baselines
        else:
            start, end = baselines, baselines
        self._scenario = scenario
        self._centre_start = start
        self._centre_end = end
        self._elapsed = 0.0
        # Normal keeps the exact v0.2 starting values (the baselines as given).
        if scenario == "normal":
            self._values = {p.name: p.baseline for p in PROFILES}
        else:
            self._values = dict(start)

    def centre(self, name: str) -> float:
        """Where ``name`` is currently being pulled toward."""
        progress = smoothstep(self._elapsed / self._transition_seconds)
        start = self._centre_start[name]
        return start + progress * (self._centre_end[name] - start)

    def maximum_step(self, name: str) -> float:
        """Largest internal change one update may make to ``name`` at this rate."""
        return self._maximum_step[name]

    @staticmethod
    def _to_readings(
        values: dict[str, float],
    ) -> dict[str, int | float]:
        return {
            name: _display_value(value, _PROFILE_BY_NAME[name])
            for name, value in values.items()
        }

    def next_readings(self) -> dict[str, int | float]:
        """Return one frame's values, then advance once for the next frame."""
        readings = self._to_readings(self._values)
        self._advance()
        return readings

    def _advance(self) -> None:
        # Simulated time moves on by exactly one message interval, so a
        # transition lasts the same number of seconds at any ENGINE_HZ.
        self._elapsed += self._dt
        for profile in PROFILES:
            current = self._values[profile.name]
            name = profile.name
            # For "normal" the centre is always the baseline, exactly as in v0.2.
            target = (
                profile.baseline if self._scenario == "normal" else self.centre(name)
            )
            pull = self._pull_fraction[name] * (target - current)
            noise = self._rng.gauss(0.0, self._noise_stddev[name])
            if not math.isfinite(noise):
                noise = 0.0

            limit = self._maximum_step[name]
            change = min(limit, max(-limit, pull + noise))
            updated = current + change
            self._values[profile.name] = min(
                profile.maximum, max(profile.minimum, updated)
            )
