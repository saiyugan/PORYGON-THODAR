# Derived physiological parameter catalogue

Version 1.0 · 10 Dec 2026 · K! Hacks 4.0 team (Saiyugan, Neharikaa, Shreehan)

Code: `analysis/derived_features.py`.

Tests: `analysis/tests/test_derived_features.py`.

Machine-readable registry: `data/derived_parameter_registry.json`.

> **Research and education only.** Nothing here is a medical device, a
> diagnosis or an alert. Derived numbers are offline analysis outputs. They
> are not part of the Engine, the telemetry schema or the deployed dashboard.

<br>

## 1. Rules every parameter follows

1. **Every result carries its unit, its formula and its flags.** Functions
   return a `DerivedValue`, never a bare number.

2. **Estimates are labelled as estimates.** `is_estimate = True` for the
   one-third MAP rule and anything built on it.

3. **Measured and estimated variants never share a name.**
   `msi_measured_map` and `msi_estimated_map` are separate. A bad measured MAP
   gives `None` with a flag; it is *not* silently replaced by the estimate.

4. **Bad input gives `None` plus a reason, never a guess.**
   - Missing or NaN: `missing_input:<field>`.
   - Outside the cleaning limits: `out_of_range:<field>`.
   - SBP not above DBP: `inconsistent:sbp_not_above_dbp`.

5. **Cleaning limits are not clinical thresholds.** They exist to catch unit
   errors and artefacts:

   | Input | Accepted range |
   |---|---|
   | HR | 20–300 bpm |
   | SBP | 40–300 mmHg |
   | DBP | 10–200 mmHg |
   | MAP | 20–250 mmHg |

6. **Time series use real timestamps** (seconds, strictly increasing).
   Windows are measured in time, not in sample counts, so gaps are handled
   honestly.

<br>

## 2. Implemented parameters

| ID | Formula | Unit | Estimate? |
|---|---|---|---|
| `pulse_pressure` | SBP − DBP | mmHg | No |
| `map_estimated` | DBP + (SBP − DBP) / 3 | mmHg | **Yes** |
| `shock_index` | HR / SBP | bpm/mmHg | No |
| `msi_measured_map` | HR / MAP (measured) | bpm/mmHg | No |
| `msi_estimated_map` | HR / MAP (estimated) | bpm/mmHg | **Yes** |
| `rolling_stats` | mean, min, max, SD (n−1), count over (t − W, t] | input unit | No |
| `trend_slope` | least-squares slope vs timestamp × 60 | input unit per minute | No |
| `missingness_gaps` | missing fraction; time gaps; missing-value runs | fraction, seconds | No |

<br>

### Notes per parameter

**Pulse pressure.**
SBP and DBP must come from the same reading. Cuff (NIBP) and arterial-line
values are different measurements and must not be paired with each other.

**Estimated MAP.**
Use it only when no measured MAP exists. Measured MAP is available in:
- Challenge 2019 (`MAP` column);
- eICU demo (`systemicmean` in vitalPeriodic, `noninvasivemean` in vitalAperiodic);
- VitalDB (monitor MAP tracks).

**Shock index and modified shock index.**
Shown for research only. No thresholds, colours or alerts are attached.

**Rolling statistics.**
The window is `(t − W, t]` by timestamp. Missing values are skipped. If fewer
than `min_count` values fall in the window, every statistic is `None`.

**Slope.**
Least squares on real timestamps, reported per minute. A slope needs at least
3 points spanning at least half the window (both configurable); otherwise it
is `None` with `too_few_points` and/or `span_too_short`.

On hourly data (Challenge 2019), a "per-minute" slope is an average over
hours. Always report the window length with it.

**Missingness and gaps.** Two kinds of gap are reported:

- `time_gap`: rows further apart than `gap_factor ×` the expected interval.
- `missing_values`: rows present but empty, measured from the last good value
  to the next good value.

Expected intervals come from the publisher's documentation:

| Source | Expected interval |
|---|---|
| Challenge 2019 | 3600 s (one row per hour) |
| eICU vitalPeriodic | 300 s (5-minute medians) |
| BIDMC numerics | 1 s |
| Engine telemetry | 0.1 s |

<br>

## 3. Deliberately not implemented

| ID | Status | Why |
|---|---|---|
| HRV from coarse data | `NOT_SUPPORTED` | HRV needs beat-to-beat intervals from a ≥ 250 Hz ECG/PPG with beat annotations. A 1 Hz, hourly or 10 Hz HR number cannot give HRV. `hrv_feasibility()` returns *False* with the reason. |
| NEWS2 | `RESEARCH_ONLY_NOT_IMPLEMENTED` | Needs inputs we do not reliably have (e.g. consciousness level, supplemental O₂) and clinical validation. |
| MEWS | `RESEARCH_ONLY_NOT_IMPLEMENTED` | Same reason. |
| qSOFA | `RESEARCH_ONLY_NOT_IMPLEMENTED` | Needs mental status; the sepsis context must not enter the demo. |
| SOFA | `RESEARCH_ONLY_NOT_IMPLEMENTED` | Needs labs, ventilation and vasopressor data. |

The tests check that no HRV or score function exists in the module.

<br>

## 4. Which datasets can feed which parameter

| Parameter | Challenge 2019 | eICU demo | MIMIC-IV demo | VitalDB | BIDMC | Engine |
|---|---|---|---|---|---|---|
| Pulse pressure | ✅ hourly | ✅ 5-min | ✅ charted | ✅ | ❌ no BP | ❌ no BP |
| Estimated MAP | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ |
| Shock index | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ |
| MSI, measured MAP | ✅ | ✅ | ⚠️ item-dependent | ✅ | ❌ | ❌ |
| Rolling stats, slope, gaps | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

The Engine's telemetry schema 0.1 has no blood pressure. That is why BP-based
parameters are offline-only for now (the schema is not being changed).

<br>

## 5. How to run the tests

From the project root, in a Windows CMD window:

```
python -m unittest discover -s analysis\tests -v
```

Standard library only. No installation is needed.
