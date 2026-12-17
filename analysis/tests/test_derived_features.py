"""Tests for analysis/derived_features.py.

Run from the project root:  python -m unittest discover -s analysis/tests -v
"""

import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import derived_features as df  # noqa: E402


class PulsePressureTests(unittest.TestCase):
    def test_basic(self):
        r = df.pulse_pressure(120, 80)
        self.assertEqual(r.value, 40)
        self.assertEqual(r.unit, "mmHg")
        self.assertFalse(r.is_estimate)
        self.assertEqual(r.flags, ())

    def test_missing_and_nan(self):
        for sbp, dbp in [(None, 80), (120, None), (float("nan"), 80), (120, float("inf"))]:
            r = df.pulse_pressure(sbp, dbp)
            self.assertIsNone(r.value)
            self.assertTrue(any(f.startswith("missing_input") for f in r.flags))

    def test_rejects_bool_and_strings(self):
        self.assertIsNone(df.pulse_pressure(True, 80).value)
        self.assertIsNone(df.pulse_pressure("120", 80).value)

    def test_out_of_range(self):
        r = df.pulse_pressure(1200, 80)  # e.g. a unit error
        self.assertIsNone(r.value)
        self.assertIn("out_of_range:sbp", r.flags)

    def test_sbp_not_above_dbp(self):
        for sbp, dbp in [(80, 80), (70, 90)]:
            r = df.pulse_pressure(sbp, dbp)
            self.assertIsNone(r.value)
            self.assertIn("inconsistent:sbp_not_above_dbp", r.flags)


class EstimatedMapTests(unittest.TestCase):
    def test_value_and_labelled_estimate(self):
        r = df.estimated_map(120, 80)
        self.assertAlmostEqual(r.value, 80 + 40 / 3)
        self.assertTrue(r.is_estimate)
        self.assertEqual(r.name, "map_estimated")
        self.assertIn("/ 3", r.method)

    def test_invalid(self):
        self.assertIsNone(df.estimated_map(None, 80).value)


class ShockIndexTests(unittest.TestCase):
    def test_basic(self):
        r = df.shock_index(90, 120)
        self.assertAlmostEqual(r.value, 0.75)
        self.assertEqual(r.unit, "bpm/mmHg")

    def test_invalid_hr(self):
        r = df.shock_index(0, 120)
        self.assertIsNone(r.value)
        self.assertIn("out_of_range:hr", r.flags)

    def test_bounds_inclusive(self):
        self.assertIsNotNone(df.shock_index(20, 40).value)
        self.assertIsNotNone(df.shock_index(300, 300).value)
        self.assertIsNone(df.shock_index(19.9, 120).value)


class ModifiedShockIndexTests(unittest.TestCase):
    def test_measured_map_preferred(self):
        r = df.modified_shock_index(90, map_measured=75, sbp=120, dbp=80)
        self.assertEqual(r.name, "msi_measured_map")
        self.assertAlmostEqual(r.value, 90 / 75)
        self.assertFalse(r.is_estimate)

    def test_estimated_fallback_is_labelled(self):
        r = df.modified_shock_index(90, sbp=120, dbp=80)
        self.assertEqual(r.name, "msi_estimated_map")
        self.assertTrue(r.is_estimate)
        self.assertAlmostEqual(r.value, 90 / (80 + 40 / 3))

    def test_bad_measured_map_not_silently_replaced(self):
        r = df.modified_shock_index(90, map_measured=500, sbp=120, dbp=80)
        self.assertEqual(r.name, "msi_measured_map")
        self.assertIsNone(r.value)
        self.assertIn("out_of_range:map", r.flags)

    def test_nothing_usable(self):
        r = df.modified_shock_index(90)
        self.assertIsNone(r.value)
        self.assertIn("missing_input:sbp", r.flags)
        self.assertIn("missing_input:dbp", r.flags)


class RollingStatsTests(unittest.TestCase):
    def test_time_based_window(self):
        t = [0, 1, 2, 3, 10]
        v = [1, 2, 3, 4, 5]
        out = df.rolling_stats(t, v, window_s=3, unit="bpm")
        self.assertEqual([o.count for o in out], [1, 2, 3, 3, 1])
        self.assertAlmostEqual(out[3].mean, 3.0)       # values at t=1,2,3
        self.assertEqual((out[3].min, out[3].max), (2, 4))
        self.assertAlmostEqual(out[3].sd, 1.0)
        self.assertIsNone(out[0].sd)
        self.assertEqual(out[4].mean, 5)               # gap: window holds only t=10
        self.assertEqual(out[0].unit, "bpm")

    def test_missing_skipped_and_min_count(self):
        out = df.rolling_stats([0, 1, 2], [None, float("nan"), 7], window_s=10, unit="x", min_count=2)
        self.assertEqual(out[2].count, 1)
        self.assertIsNone(out[2].mean)

    def test_validation(self):
        with self.assertRaises(ValueError):
            df.rolling_stats([0, 0], [1, 2], 5, "x")    # not strictly increasing
        with self.assertRaises(ValueError):
            df.rolling_stats([0, 1], [1], 5, "x")       # length mismatch
        with self.assertRaises(ValueError):
            df.rolling_stats([0, 1], [1, 2], 0, "x")    # bad window
        with self.assertRaises(ValueError):
            df.rolling_stats([0, None], [1, 2], 5, "x")  # missing timestamp


class SlopeTests(unittest.TestCase):
    def test_linear_per_minute(self):
        t = [0, 30, 60, 90, 120]
        v = [80, 81, 82, 83, 84]  # +1 per 30 s = +2 per min
        out = df.timestamp_slope(t, v, window_s=120, unit="bpm")
        self.assertAlmostEqual(out[-1].slope_per_min, 2.0)
        self.assertEqual(out[-1].unit, "bpm/min")

    def test_uses_timestamps_not_index(self):
        t = [0, 10, 100]
        v = [0, 1, 10]  # exactly 0.1 per s even though spacing is uneven
        out = df.timestamp_slope(t, v, window_s=200, unit="x", min_span_fraction=0.1)
        self.assertAlmostEqual(out[-1].slope_per_min, 6.0)

    def test_insufficient_data_flags(self):
        out = df.timestamp_slope([0, 1], [1, 2], window_s=60, unit="x")
        self.assertIsNone(out[-1].slope_per_min)
        self.assertIn("too_few_points", out[-1].flags)
        self.assertIn("span_too_short", out[-1].flags)

    def test_missing_values_ignored(self):
        t = [0, 60, 120, 180]
        v = [10, None, 14, 16]
        out = df.timestamp_slope(t, v, window_s=240, unit="x")
        self.assertIsNotNone(out[-1].slope_per_min)
        self.assertEqual(out[-1].count, 3)


class MissingnessTests(unittest.TestCase):
    def test_time_gap_and_missing_run(self):
        t = [0, 1, 2, 3, 10, 11, 12]
        v = [1, None, None, 4, 5, 6, None]
        s = df.missingness_summary(t, v, expected_interval_s=1)
        self.assertEqual(s.n_rows, 7)
        self.assertEqual(s.n_missing_values, 3)
        self.assertAlmostEqual(s.missing_fraction, 3 / 7)
        kinds = [(g.kind, g.start_t, g.end_t) for g in s.gaps]
        self.assertIn(("missing_values", 0, 3), kinds)
        self.assertIn(("time_gap", 3, 10), kinds)
        self.assertIn(("missing_values", 11, 12), kinds)
        self.assertEqual(s.longest_gap_s, 7)
        self.assertEqual(s.median_interval_s, 1)

    def test_clean_series(self):
        s = df.missingness_summary([0, 1, 2], [1, 2, 3], expected_interval_s=1)
        self.assertEqual(s.n_gaps, 0)
        self.assertEqual(s.missing_fraction, 0)

    def test_empty_and_validation(self):
        s = df.missingness_summary([], [], expected_interval_s=1)
        self.assertIsNone(s.missing_fraction)
        with self.assertRaises(ValueError):
            df.missingness_summary([0], [1], expected_interval_s=0)


class HrvGuardTests(unittest.TestCase):
    def test_numeric_stream_refused(self):
        ok, why = df.hrv_feasibility("numeric", sampling_hz=1)
        self.assertFalse(ok)
        self.assertIn("beat-to-beat", why)

    def test_engine_rate_refused(self):
        self.assertFalse(df.hrv_feasibility("waveform", sampling_hz=10, has_beat_annotations=True)[0])

    def test_no_hrv_function_exported(self):
        self.assertFalse(any("hrv" in n and n != "hrv_feasibility" for n in df.__all__))


class NoClinicalScoresTests(unittest.TestCase):
    def test_scores_not_implemented(self):
        for name in ("news2", "mews", "qsofa", "sofa"):
            self.assertFalse(hasattr(df, name), name)


if __name__ == "__main__":
    unittest.main()
