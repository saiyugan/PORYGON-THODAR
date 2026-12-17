"""Vectorised derived-parameter calculations for the dataset pipeline (v2).

Offline research analysis only. Not imported by the Engine, the dashboard or
anything deployed. Not a medical device.

Formulas are the SAME as the scalar reference implementations in
``analysis/derived_features.py`` (tests check every row against them); this
module just applies them to whole tables, and adds:

* ROX index  = (SpO2 / FiO2) / RR      (FiO2 as a FRACTION 0.21-1.0)
* NEWS2      (Royal College of Physicians 2017, Chart 1). Computed ONLY when
  all seven inputs are present for the same observation set, including
  consciousness (ACVPU) and the air/oxygen flag. Otherwise the result is
  ``None`` with the list of missing inputs; a partial sum is never called
  NEWS2.
* time-series summaries (first/last/min/max/mean/median/SD/range/delta/
  percent change/OLS slope per minute/trend/measurement frequency/coverage)

Every output column records the formula version (``FORMULA_VERSION``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Iterable, Optional

import numpy as np
import pandas as pd

FORMULA_VERSION = "khacks-derived/2.0 (2026-12-10)"

# Data-cleaning plausibility limits (not clinical thresholds). Same as v1 for
# the shared variables; extra ones for the new variables.
PLAUSIBLE = {
    "hr": (20.0, 300.0),
    "sbp": (40.0, 300.0),
    "dbp": (10.0, 200.0),
    "map": (20.0, 250.0),
    "spo2": (50.0, 100.0),
    "rr": (2.0, 80.0),
    "temp_c": (25.0, 45.0),
    "fio2_frac": (0.21, 1.0),
}

UNITS = {
    "pulse_pressure": "mmHg",
    "map_estimated": "mmHg",
    "shock_index": "bpm/mmHg",
    "msi_measured_map": "bpm/mmHg",
    "msi_estimated_map": "bpm/mmHg",
    "rox_index": "%/(fraction x breaths/min)",
    "news2": "points (0-20)",
}


def clean(s: pd.Series, var: str) -> pd.Series:
    """Numeric copy with implausible values set to NaN (source kept elsewhere)."""
    x = pd.to_numeric(s, errors="coerce").astype(float)
    lo, hi = PLAUSIBLE[var]
    return x.where((x >= lo) & (x <= hi))


def bp_pair(sbp: pd.Series, dbp: pd.Series) -> tuple[pd.Series, pd.Series]:
    s, d = clean(sbp, "sbp"), clean(dbp, "dbp")
    bad = s.notna() & d.notna() & (s <= d)
    return s.where(~bad), d.where(~bad)


def pulse_pressure(sbp, dbp) -> pd.Series:
    s, d = bp_pair(sbp, dbp)
    return (s - d).rename("pulse_pressure")


def estimated_map(sbp, dbp) -> pd.Series:
    s, d = bp_pair(sbp, dbp)
    return (d + (s - d) / 3.0).rename("map_estimated")


def shock_index(hr, sbp) -> pd.Series:
    return (clean(hr, "hr") / clean(sbp, "sbp")).rename("shock_index")


def msi_measured(hr, map_measured) -> pd.Series:
    return (clean(hr, "hr") / clean(map_measured, "map")).rename("msi_measured_map")


def msi_estimated(hr, sbp, dbp) -> pd.Series:
    return (clean(hr, "hr") / estimated_map(sbp, dbp)).rename("msi_estimated_map")


def fio2_to_fraction(fio2: pd.Series, declared_unit: str) -> tuple[pd.Series, dict]:
    """Convert FiO2 to a fraction using the DECLARED unit, then audit it.

    declared_unit: 'percent' or 'fraction'. Values that contradict the declared
    unit (e.g. 0.5 declared as percent) are NOT reinterpreted: they become NaN
    and are counted in the audit, because guessing the unit per value would
    silently change data.
    """
    x = pd.to_numeric(fio2, errors="coerce").astype(float)
    n = int(x.notna().sum())
    if declared_unit == "percent":
        frac = x / 100.0
        contradict = x.notna() & (x <= 1.0)
    elif declared_unit == "fraction":
        frac = x
        contradict = x.notna() & (x > 1.0)
    else:
        raise ValueError(declared_unit)
    frac = frac.where(~contradict)
    lo, hi = PLAUSIBLE["fio2_frac"]
    out_range = frac.notna() & ((frac < lo) | (frac > hi))
    frac = frac.where(~out_range)
    audit = {"declared_unit": declared_unit, "values": n,
             "contradicting_declared_unit": int(contradict.sum()),
             "out_of_range_after_conversion": int(out_range.sum()),
             "usable": int(frac.notna().sum())}
    return frac, audit


def rox_index(spo2, fio2_fraction, rr) -> pd.Series:
    """ROX = (SpO2 % / FiO2 fraction) / RR. All three must be present and plausible."""
    s = clean(spo2, "spo2")
    f = pd.to_numeric(fio2_fraction, errors="coerce").astype(float)
    f = f.where((f >= 0.21) & (f <= 1.0))
    r = clean(rr, "rr")
    return ((s / f) / r).rename("rox_index")


# --------------------------------------------------------------------------
# NEWS2 (RCP 2017, Chart 1)
# --------------------------------------------------------------------------

NEWS2_INPUTS = ("rr", "spo2", "on_oxygen", "sbp", "hr", "acvpu", "temp_c")


def _half_up(v, digits: int = 0):
    from decimal import ROUND_HALF_UP, Decimal
    q = Decimal(1).scaleb(-digits)
    r = Decimal(str(float(v))).quantize(q, rounding=ROUND_HALF_UP)
    return float(r) if digits else int(r)


def _band(v: float, bands: list[tuple[float, float, int]]) -> int:
    for lo, hi, pts in bands:
        if lo <= v <= hi:
            return pts
    raise ValueError(v)


def news2_score(rr=None, spo2=None, on_oxygen=None, sbp=None, hr=None, acvpu=None,
                temp_c=None, spo2_scale: int = 1) -> dict:
    """Full NEWS2 or None with the missing inputs listed.

    Values are rounded as charted (RR, SpO2, SBP, HR to whole numbers; temperature
    to 0.1 degC) before banding, matching the integer/one-decimal chart bands.
    acvpu: one of 'A','C','V','P','U'. on_oxygen: bool.
    spo2_scale 2 is only for a clinician-set 88-92 % target; default scale 1.
    """
    vals = {"rr": rr, "spo2": spo2, "on_oxygen": on_oxygen, "sbp": sbp, "hr": hr,
            "acvpu": acvpu, "temp_c": temp_c}
    missing = [k for k, v in vals.items()
               if v is None or (isinstance(v, float) and math.isnan(v))]
    if missing:
        return {"news2": None, "missing": missing, "components": None}
    if acvpu not in ("A", "C", "V", "P", "U"):
        return {"news2": None, "missing": ["acvpu (invalid)"], "components": None}
    # half-up rounding as charted (Python's round() is round-half-to-even, which would chart
    # RR 24.5 as 24 instead of 25 and change the band)
    r, s, b, h = (_half_up(v) for v in (rr, spo2, sbp, hr))
    t = _half_up(temp_c, 1)
    comp = {
        "rr": _band(r, [(-1e9, 8, 3), (9, 11, 1), (12, 20, 0), (21, 24, 2), (25, 1e9, 3)]),
        "sbp": _band(b, [(-1e9, 90, 3), (91, 100, 2), (101, 110, 1), (111, 219, 0), (220, 1e9, 3)]),
        "hr": _band(h, [(-1e9, 40, 3), (41, 50, 1), (51, 90, 0), (91, 110, 1), (111, 130, 2), (131, 1e9, 3)]),
        "acvpu": 0 if acvpu == "A" else 3,
        "temp_c": _band(t, [(-1e9, 35.0, 3), (35.1, 36.0, 1), (36.1, 38.0, 0), (38.1, 39.0, 1), (39.1, 1e9, 2)]),
        "on_oxygen": 2 if on_oxygen else 0,
    }
    if spo2_scale == 1:
        comp["spo2"] = _band(s, [(-1e9, 91, 3), (92, 93, 2), (94, 95, 1), (96, 1e9, 0)])
    else:
        if s <= 83:
            comp["spo2"] = 3
        elif s <= 85:
            comp["spo2"] = 2
        elif s <= 87:
            comp["spo2"] = 1
        elif s <= 92 or not on_oxygen:
            comp["spo2"] = 0
        elif s <= 94:
            comp["spo2"] = 1
        elif s <= 96:
            comp["spo2"] = 2
        else:
            comp["spo2"] = 3
    return {"news2": int(sum(comp.values())), "missing": [], "components": comp}


def news2_input_audit(available: Iterable[str]) -> dict:
    av = set(available)
    miss = [k for k in NEWS2_INPUTS if k not in av]
    return {"complete": not miss, "missing_inputs": miss,
            "status": "CALCULABLE" if not miss else "NOT CALCULABLE (inputs missing)"}


# --------------------------------------------------------------------------
# Time-series summaries
# --------------------------------------------------------------------------

@dataclass
class SeriesSummary:
    n: int
    coverage: float            # fraction of expected samples present
    first: Optional[float]
    last: Optional[float]
    min: Optional[float]
    max: Optional[float]
    mean: Optional[float]
    median: Optional[float]
    sd: Optional[float]
    range: Optional[float]
    delta: Optional[float]
    pct_change: Optional[float]
    slope_per_min: Optional[float]
    trend: str
    median_interval_s: Optional[float]


def summarise(t_s: np.ndarray, v: np.ndarray, expected_interval_s: float | None = None,
              flat_tol_per_min: float = 0.0) -> SeriesSummary:
    t = np.asarray(t_s, float)
    x = np.asarray(v, float)
    ok = np.isfinite(t) & np.isfinite(x)
    t, x = t[ok], x[ok]
    n = int(len(x))
    span = float(t.max() - t.min()) if n > 1 else 0.0
    if expected_interval_s and n:
        expected = span / expected_interval_s + 1
        cov = min(1.0, n / expected) if expected > 0 else 1.0
    else:
        cov = float("nan")
    if n == 0:
        return SeriesSummary(0, cov, *([None] * 11), "no data", None)
    order = np.argsort(t, kind="stable")
    t, x = t[order], x[order]
    slope = None
    if n >= 3 and span > 0:
        slope = float(np.polyfit(t, x, 1)[0] * 60.0)
    delta = float(x[-1] - x[0])
    pct = float(delta / x[0] * 100.0) if x[0] != 0 else None
    if slope is None:
        trend = "insufficient data"
    elif abs(slope) <= flat_tol_per_min:
        trend = "flat"
    else:
        trend = "rising" if slope > 0 else "falling"
    return SeriesSummary(
        n, cov, float(x[0]), float(x[-1]), float(x.min()), float(x.max()), float(x.mean()),
        float(np.median(x)), float(x.std(ddof=1)) if n > 1 else None, float(x.max() - x.min()),
        delta, pct, slope, trend, float(np.median(np.diff(t))) if n > 1 else None)


def aggregate_distribution(values: pd.Series) -> dict:
    """Dataset-level distribution only (count, mean, SD, percentiles)."""
    x = pd.to_numeric(values, errors="coerce").dropna().astype(float)
    if x.empty:
        return {"count": 0}
    q = x.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
    return {"count": int(x.size), "mean": float(x.mean()), "sd": float(x.std(ddof=1)) if x.size > 1 else None,
            "min": float(x.min()), "p05": float(q[0.05]), "p25": float(q[0.25]), "median": float(q[0.5]),
            "p75": float(q[0.75]), "p95": float(q[0.95]), "max": float(x.max())}


def summary_dict(s: SeriesSummary) -> dict:
    return asdict(s)
