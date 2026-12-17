"""Derived physiological parameters for offline research analysis.

K! Hacks 4.0 project, ``analysis/`` package. Offline only: this module is not
imported by the Engine, the dashboard or anything deployed.

What is here
------------
Per-sample formulas (each returns a :class:`DerivedValue`, never a bare float):

* :func:`pulse_pressure`         PP = SBP - DBP                        (mmHg)
* :func:`estimated_map`          MAP_est = DBP + (SBP - DBP) / 3       (mmHg, ESTIMATE)
* :func:`shock_index`            SI = HR / SBP                         (bpm/mmHg)
* :func:`modified_shock_index`   MSI = HR / MAP                        (bpm/mmHg)
  - uses a *measured* MAP when given (name ``msi_measured_map``);
  - otherwise falls back to the *estimated* MAP (name ``msi_estimated_map``).
  The two are never mixed or silently swapped.

Time-series helpers (timestamps in seconds, strictly increasing):

* :func:`rolling_stats`          trailing time-window mean/min/max/SD/count
* :func:`timestamp_slope`        least-squares slope over a trailing window,
                                 using real timestamps (units per minute)
* :func:`missingness_summary`    missing fraction and gaps against an
                                 expected sampling interval

Deliberately NOT here
---------------------
* Heart-rate variability. HRV needs beat-to-beat (RR-interval) data from a
  high-rate ECG/PPG waveform with beat annotations. Coarse numeric streams
  (1 Hz HR, hourly charted HR, 10 Hz Engine telemetry) cannot give HRV.
  :func:`hrv_feasibility` says so explicitly.
* Clinical scores (NEWS2, MEWS, qSOFA, SOFA). Listed as research-only in the
  registry; not implemented, never shown as clinical output.

Plausibility limits below are for *data cleaning* (catching unit errors and
artefacts). They are not clinical thresholds and say nothing about whether a
value is normal.

Standard library only. Research and education use only; not a medical device.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Sequence

__all__ = [
    "DerivedValue",
    "PLAUSIBLE_RANGES",
    "pulse_pressure",
    "estimated_map",
    "shock_index",
    "modified_shock_index",
    "rolling_stats",
    "timestamp_slope",
    "missingness_summary",
    "hrv_feasibility",
]

# Data-cleaning plausibility limits (inclusive). Not clinical thresholds.
PLAUSIBLE_RANGES: dict[str, tuple[float, float]] = {
    "hr": (20.0, 300.0),     # beats per minute
    "sbp": (40.0, 300.0),    # mmHg
    "dbp": (10.0, 200.0),    # mmHg
    "map": (20.0, 250.0),    # mmHg
}


@dataclass(frozen=True)
class DerivedValue:
    """One derived number plus everything needed to interpret it.

    ``value`` is ``None`` when the inputs were missing or implausible; the
    reason is in ``flags``. ``is_estimate`` is True when the formula is an
    approximation of something that can also be measured directly.
    """

    name: str
    value: Optional[float]
    unit: str
    method: str
    is_estimate: bool = False
    flags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return self.value is not None


# --------------------------------------------------------------------------
# Input handling
# --------------------------------------------------------------------------

def _clean(x: object) -> Optional[float]:
    """Return a finite float, or None for missing/invalid input.

    Booleans are rejected (``True`` is not a heart rate). Strings are not
    parsed: callers must convert units and types explicitly.
    """
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        f = float(x)
        return f if math.isfinite(f) else None
    return None


def _check(label: str, x: object, flags: list[str]) -> Optional[float]:
    v = _clean(x)
    if v is None:
        flags.append(f"missing_input:{label}")
        return None
    lo, hi = PLAUSIBLE_RANGES[label]
    if not (lo <= v <= hi):
        flags.append(f"out_of_range:{label}")
        return None
    return v


def _bp_pair(sbp: object, dbp: object, flags: list[str]) -> tuple[Optional[float], Optional[float]]:
    s = _check("sbp", sbp, flags)
    d = _check("dbp", dbp, flags)
    if s is not None and d is not None and s <= d:
        flags.append("inconsistent:sbp_not_above_dbp")
        return None, None
    return s, d


# --------------------------------------------------------------------------
# Per-sample formulas
# --------------------------------------------------------------------------

def pulse_pressure(sbp: object, dbp: object) -> DerivedValue:
    """Pulse pressure, PP = SBP - DBP, in mmHg.

    SBP and DBP must come from the same measurement (same cuff reading or the
    same arterial-line beat window).
    """
    flags: list[str] = []
    s, d = _bp_pair(sbp, dbp, flags)
    value = None if s is None or d is None else s - d
    return DerivedValue("pulse_pressure", value, "mmHg", "SBP - DBP", False, tuple(flags))


def estimated_map(sbp: object, dbp: object) -> DerivedValue:
    """Estimated mean arterial pressure, DBP + (SBP - DBP)/3, in mmHg.

    This is an ESTIMATE (the classic one-third rule). A monitor's measured MAP
    (oscillometric NIBP or integrated arterial-line MAP) is a different
    quantity and should be preferred when present.
    """
    flags: list[str] = []
    s, d = _bp_pair(sbp, dbp, flags)
    value = None if s is None or d is None else d + (s - d) / 3.0
    return DerivedValue("map_estimated", value, "mmHg", "DBP + (SBP - DBP) / 3", True, tuple(flags))


def shock_index(hr: object, sbp: object) -> DerivedValue:
    """Shock index, SI = HR / SBP (bpm per mmHg). Research use only."""
    flags: list[str] = []
    h = _check("hr", hr, flags)
    s = _check("sbp", sbp, flags)
    value = None if h is None or s is None else h / s
    return DerivedValue("shock_index", value, "bpm/mmHg", "HR / SBP", False, tuple(flags))


def modified_shock_index(
    hr: object,
    map_measured: object = None,
    sbp: object = None,
    dbp: object = None,
) -> DerivedValue:
    """Modified shock index, MSI = HR / MAP (bpm per mmHg). Research use only.

    * If ``map_measured`` is a usable number, it is used and the result is
      named ``msi_measured_map``.
    * Otherwise, if SBP and DBP are usable, MAP is estimated with
      :func:`estimated_map`; the result is named ``msi_estimated_map`` and
      marked ``is_estimate=True``.
    * A measured MAP that is present but implausible is NOT silently replaced
      by the estimate; the result is None with a flag.
    """
    flags: list[str] = []
    h = _check("hr", hr, flags)

    if map_measured is not None:
        m = _check("map", map_measured, flags)
        value = None if h is None or m is None else h / m
        return DerivedValue("msi_measured_map", value, "bpm/mmHg", "HR / MAP(measured)", False, tuple(flags))

    est = estimated_map(sbp, dbp)
    flags.extend(est.flags)
    value = None if h is None or est.value is None else h / est.value
    return DerivedValue("msi_estimated_map", value, "bpm/mmHg",
                        "HR / (DBP + (SBP - DBP) / 3)", True, tuple(flags))


# --------------------------------------------------------------------------
# Time-series helpers
# --------------------------------------------------------------------------

def _validate_series(times: Sequence[object], values: Sequence[object]) -> list[float]:
    if len(times) != len(values):
        raise ValueError("times and values must have the same length")
    ts: list[float] = []
    prev = -math.inf
    for i, t in enumerate(times):
        tv = _clean(t)
        if tv is None:
            raise ValueError(f"timestamp at index {i} is missing or not a finite number")
        if tv <= prev:
            raise ValueError(f"timestamps must be strictly increasing (index {i})")
        ts.append(tv)
        prev = tv
    return ts


@dataclass(frozen=True)
class WindowStats:
    t: float
    count: int
    mean: Optional[float]
    min: Optional[float]
    max: Optional[float]
    sd: Optional[float]
    unit: str
    window_s: float


def rolling_stats(
    times: Sequence[object],
    values: Sequence[object],
    window_s: float,
    unit: str,
    min_count: int = 1,
) -> list[WindowStats]:
    """Trailing time-window statistics at every timestamp.

    The window for sample *i* is ``(t_i - window_s, t_i]``, by timestamp, not
    by sample count, so irregular or gappy data is handled honestly. Missing
    values (None/NaN) are skipped. ``sd`` is the sample SD (n-1) and needs at
    least two values. If fewer than ``min_count`` values are in the window,
    all statistics are None.
    """
    if not (window_s > 0):
        raise ValueError("window_s must be > 0")
    ts = _validate_series(times, values)
    vs = [_clean(v) for v in values]
    out: list[WindowStats] = []
    start = 0
    for i, t in enumerate(ts):
        while ts[start] <= t - window_s:
            start += 1
        window = [v for v in vs[start:i + 1] if v is not None]
        n = len(window)
        if n < max(1, min_count):
            out.append(WindowStats(t, n, None, None, None, None, unit, window_s))
            continue
        mean = sum(window) / n
        sd = math.sqrt(sum((v - mean) ** 2 for v in window) / (n - 1)) if n >= 2 else None
        out.append(WindowStats(t, n, mean, min(window), max(window), sd, unit, window_s))
    return out


@dataclass(frozen=True)
class SlopeResult:
    t: float
    slope_per_min: Optional[float]
    count: int
    span_s: float
    unit: str
    flags: tuple[str, ...]


def timestamp_slope(
    times: Sequence[object],
    values: Sequence[object],
    window_s: float,
    unit: str,
    min_points: int = 3,
    min_span_fraction: float = 0.5,
) -> list[SlopeResult]:
    """Least-squares slope over a trailing time window, per minute.

    Uses the real timestamps, so gaps and irregular sampling do not distort
    the rate. The result is reported in ``<unit>/min``. A slope is only
    returned if the window holds at least ``min_points`` values and they span
    at least ``min_span_fraction * window_s`` seconds; otherwise it is None
    with a flag saying why.
    """
    if not (window_s > 0):
        raise ValueError("window_s must be > 0")
    if min_points < 2:
        raise ValueError("min_points must be at least 2")
    ts = _validate_series(times, values)
    vs = [_clean(v) for v in values]
    out: list[SlopeResult] = []
    start = 0
    for i, t in enumerate(ts):
        while ts[start] <= t - window_s:
            start += 1
        pts = [(ts[j], vs[j]) for j in range(start, i + 1) if vs[j] is not None]
        n = len(pts)
        span = pts[-1][0] - pts[0][0] if n >= 2 else 0.0
        flags: list[str] = []
        if n < min_points:
            flags.append("too_few_points")
        if span < min_span_fraction * window_s:
            flags.append("span_too_short")
        if flags:
            out.append(SlopeResult(t, None, n, span, f"{unit}/min", tuple(flags)))
            continue
        mx = sum(p[0] for p in pts) / n
        my = sum(p[1] for p in pts) / n
        sxx = sum((p[0] - mx) ** 2 for p in pts)
        sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
        slope_per_s = sxy / sxx
        out.append(SlopeResult(t, slope_per_s * 60.0, n, span, f"{unit}/min", ()))
    return out


@dataclass(frozen=True)
class Gap:
    start_t: float
    end_t: float
    duration_s: float
    kind: str  # "time_gap" (no rows) or "missing_values" (rows with no value)


@dataclass(frozen=True)
class MissingnessSummary:
    n_rows: int
    n_missing_values: int
    missing_fraction: Optional[float]
    expected_interval_s: float
    median_interval_s: Optional[float]
    n_gaps: int
    longest_gap_s: float
    total_gap_s: float
    gaps: tuple[Gap, ...]


def missingness_summary(
    times: Sequence[object],
    values: Sequence[object],
    expected_interval_s: float,
    gap_factor: float = 2.0,
) -> MissingnessSummary:
    """Missing values and gaps for one signal.

    Two kinds of gap are reported:

    * ``time_gap``: consecutive rows further apart than
      ``gap_factor * expected_interval_s`` (rows absent altogether);
    * ``missing_values``: a run of rows present but with no value, from the
      last good value before the run to the first good value after it (or the
      series edge).
    """
    if not (expected_interval_s > 0):
        raise ValueError("expected_interval_s must be > 0")
    if not (gap_factor >= 1):
        raise ValueError("gap_factor must be >= 1")
    ts = _validate_series(times, values)
    vs = [_clean(v) for v in values]
    n = len(ts)
    n_missing = sum(1 for v in vs if v is None)
    intervals = sorted(b - a for a, b in zip(ts, ts[1:]))
    median = None
    if intervals:
        k = len(intervals)
        median = intervals[k // 2] if k % 2 else (intervals[k // 2 - 1] + intervals[k // 2]) / 2

    gaps: list[Gap] = []
    limit = gap_factor * expected_interval_s
    for a, b in zip(ts, ts[1:]):
        if b - a > limit:
            gaps.append(Gap(a, b, b - a, "time_gap"))

    i = 0
    while i < n:
        if vs[i] is None:
            j = i
            while j + 1 < n and vs[j + 1] is None:
                j += 1
            start = ts[i - 1] if i > 0 else ts[i]
            end = ts[j + 1] if j + 1 < n else ts[j]
            gaps.append(Gap(start, end, end - start, "missing_values"))
            i = j + 1
        else:
            i += 1

    gaps.sort(key=lambda g: (g.start_t, g.kind))
    return MissingnessSummary(
        n_rows=n,
        n_missing_values=n_missing,
        missing_fraction=(n_missing / n) if n else None,
        expected_interval_s=expected_interval_s,
        median_interval_s=median,
        n_gaps=len(gaps),
        longest_gap_s=max((g.duration_s for g in gaps), default=0.0),
        total_gap_s=sum(g.duration_s for g in gaps),
        gaps=tuple(gaps),
    )


# --------------------------------------------------------------------------
# HRV guard
# --------------------------------------------------------------------------

def hrv_feasibility(
    source_kind: str,
    sampling_hz: Optional[float] = None,
    has_beat_annotations: bool = False,
) -> tuple[bool, str]:
    """Say whether HRV could be computed from a source. This module never computes it.

    ``source_kind`` is ``"waveform"`` (ECG/PPG samples) or ``"numeric"``
    (an HR number stream). Only waveforms sampled at >= 250 Hz with beat
    annotations (or a validated beat detector) are potentially suitable.
    """
    if source_kind != "waveform":
        return False, "HRV needs beat-to-beat intervals; a numeric HR stream cannot provide them."
    if sampling_hz is None or sampling_hz < 250:
        return False, "Waveform sampling below 250 Hz is too coarse for reliable RR intervals."
    if not has_beat_annotations:
        return False, "No beat annotations; a validated beat detector would be needed first."
    return True, "Potentially suitable; HRV is still out of scope for this module."
