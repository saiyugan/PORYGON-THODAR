"""Formula-level audit: every derived parameter against hand-calculated values,
plus missing, zero, invalid-unit, boundary and ordering cases (2026-12-11).

Hand calculations are written out in the comments so a reviewer can check them
without running code.
"""
import math
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ecg  # noqa: E402
import features_v2 as F  # noqa: E402

S = lambda *v: pd.Series(v, dtype="float64")  # noqa: E731


class PulsePressureAndMAP(unittest.TestCase):
    def test_hand_values(self):
        # 120/80: PP = 40; MAP_est = 80 + 40/3 = 93.333...
        self.assertEqual(F.pulse_pressure(S(120), S(80))[0], 40.0)
        self.assertAlmostEqual(F.estimated_map(S(120), S(80))[0], 93.3333333, places=6)
        # 90/60: PP 30, MAP_est 70
        self.assertAlmostEqual(F.estimated_map(S(90), S(60))[0], 70.0)

    def test_invalid_pairs_and_missing(self):
        pp = F.pulse_pressure(S(80, 120, np.nan, 0, 400), S(120, 80, 80, 0, 80))
        self.assertTrue(math.isnan(pp[0]))   # SBP <= DBP: swapped/invalid pair, not used
        self.assertEqual(pp[1], 40.0)
        self.assertTrue(math.isnan(pp[2]))   # missing SBP
        self.assertTrue(math.isnan(pp[3]))   # zero values are implausible -> NaN, no division issue
        self.assertTrue(math.isnan(pp[4]))   # SBP 400 implausible

    def test_estimated_never_named_like_measured(self):
        self.assertEqual(F.estimated_map(S(120), S(80)).name, "map_estimated")
        self.assertEqual(F.msi_measured(S(80), S(93)).name, "msi_measured_map")
        self.assertEqual(F.msi_estimated(S(80), S(120), S(80)).name, "msi_estimated_map")


class ShockIndices(unittest.TestCase):
    def test_hand_values(self):
        self.assertAlmostEqual(F.shock_index(S(100), S(100))[0], 1.0)
        self.assertAlmostEqual(F.shock_index(S(72), S(120))[0], 0.6)
        # MSI uses MAP as denominator: 90 / 90 = 1.0 (measured), 90 / 93.33 = 0.964 (estimated from 120/80)
        self.assertAlmostEqual(F.msi_measured(S(90), S(90))[0], 1.0)
        self.assertAlmostEqual(F.msi_estimated(S(90), S(120), S(80))[0], 90 / (80 + 40 / 3))

    def test_zero_and_missing(self):
        self.assertTrue(math.isnan(F.shock_index(S(80), S(0))[0]))      # never divides by zero
        self.assertTrue(math.isnan(F.shock_index(S(np.nan), S(120))[0]))
        self.assertTrue(math.isnan(F.msi_measured(S(80), S(np.nan))[0]))


class FiO2AndROX(unittest.TestCase):
    def test_units(self):
        f, a = F.fio2_to_fraction(S(21, 40, 100, 0.5), "percent")
        self.assertEqual(list(f[:3]), [0.21, 0.40, 1.0])
        self.assertTrue(math.isnan(f[3]))                  # 0.5 declared as % contradicts the unit: excluded, counted
        self.assertEqual(a["contradicting_declared_unit"], 1)
        f, a = F.fio2_to_fraction(S(0.4, 40), "fraction")
        self.assertEqual(f[0], 0.4)
        self.assertTrue(math.isnan(f[1]))
        self.assertEqual(a["contradicting_declared_unit"], 1)
        f, a = F.fio2_to_fraction(S(15), "percent")          # 0.15 < room air: implausible
        self.assertEqual(a["out_of_range_after_conversion"], 1)
        with self.assertRaises(ValueError):
            F.fio2_to_fraction(S(40), "litres")

    def test_rox_hand_and_missing(self):
        # (95 / 0.40) / 20 = 237.5 / 20 = 11.875
        self.assertAlmostEqual(F.rox_index(S(95), S(0.40), S(20))[0], 11.875)
        # (92 / 0.21) / 30 = 14.603...
        self.assertAlmostEqual(F.rox_index(S(92), S(0.21), S(30))[0], 92 / 0.21 / 30)
        for spo2, fio2, rr in ((np.nan, 0.4, 20), (95, np.nan, 20), (95, 0.4, np.nan), (95, 40, 20), (95, 0.4, 0)):
            self.assertTrue(math.isnan(F.rox_index(S(spo2), S(fio2), S(rr))[0]), (spo2, fio2, rr))


class NEWS2(unittest.TestCase):
    BASE = dict(rr=16, spo2=97, on_oxygen=False, sbp=120, hr=70, acvpu="A", temp_c=37.0)

    def score(self, **kw):
        d = dict(self.BASE); d.update(kw)
        return F.news2_score(**d)

    def test_all_normal_is_zero(self):
        self.assertEqual(self.score()["news2"], 0)

    def test_every_chart_boundary(self):
        # (parameter, value, expected component) at both sides of every RCP 2017 Chart 1 boundary
        cases = [("rr", 8, 3), ("rr", 9, 1), ("rr", 11, 1), ("rr", 12, 0), ("rr", 20, 0), ("rr", 21, 2), ("rr", 24, 2), ("rr", 25, 3),
                 ("spo2", 91, 3), ("spo2", 92, 2), ("spo2", 93, 2), ("spo2", 94, 1), ("spo2", 95, 1), ("spo2", 96, 0),
                 ("sbp", 90, 3), ("sbp", 91, 2), ("sbp", 100, 2), ("sbp", 101, 1), ("sbp", 110, 1), ("sbp", 111, 0),
                 ("sbp", 219, 0), ("sbp", 220, 3),
                 ("hr", 40, 3), ("hr", 41, 1), ("hr", 50, 1), ("hr", 51, 0), ("hr", 90, 0), ("hr", 91, 1), ("hr", 110, 1),
                 ("hr", 111, 2), ("hr", 130, 2), ("hr", 131, 3),
                 ("temp_c", 35.0, 3), ("temp_c", 35.1, 1), ("temp_c", 36.0, 1), ("temp_c", 36.1, 0), ("temp_c", 38.0, 0),
                 ("temp_c", 38.1, 1), ("temp_c", 39.0, 1), ("temp_c", 39.1, 2)]
        for p, v, pts in cases:
            self.assertEqual(self.score(**{p: v})["components"][p], pts, (p, v))
        for a, pts in (("A", 0), ("C", 3), ("V", 3), ("P", 3), ("U", 3)):
            self.assertEqual(self.score(acvpu=a)["components"]["acvpu"], pts)
        self.assertEqual(self.score(on_oxygen=True)["components"]["on_oxygen"], 2)

    def test_scale2(self):
        sc = lambda v, o: F.news2_score(**{**self.BASE, "spo2": v, "on_oxygen": o}, spo2_scale=2)["components"]["spo2"]  # noqa: E731
        for v, o, pts in ((83, False, 3), (84, False, 2), (85, False, 2), (86, False, 1), (87, False, 1), (88, False, 0),
                          (92, False, 0), (97, False, 0), (93, True, 1), (94, True, 1), (95, True, 2), (96, True, 2), (97, True, 3)):
            self.assertEqual(sc(v, o), pts, (v, o))

    def test_half_up_rounding(self):
        self.assertEqual(self.score(rr=24.5)["components"]["rr"], 3)      # charted 25
        self.assertEqual(self.score(temp_c=35.05)["components"]["temp_c"], 1)  # charted 35.1

    def test_incomplete_is_never_a_score(self):
        r = self.score(acvpu=None)
        self.assertIsNone(r["news2"]); self.assertEqual(r["missing"], ["acvpu"])
        r = F.news2_score(rr=16, spo2=97, sbp=120, hr=70, temp_c=37.0)
        self.assertIsNone(r["news2"]); self.assertEqual(sorted(r["missing"]), ["acvpu", "on_oxygen"])
        self.assertIsNone(self.score(hr=float("nan"))["news2"])
        self.assertIsNone(self.score(acvpu="X")["news2"])
        a = F.news2_input_audit(["hr", "spo2", "rr", "sbp", "temp_c"])
        self.assertFalse(a["complete"]); self.assertEqual(a["missing_inputs"], ["on_oxygen", "acvpu"])

    def test_worked_example(self):
        # RR 22 (2) + SpO2 94 (1) + oxygen (2) + SBP 105 (1) + HR 115 (2) + A (0) + 38.5 (1) = 9
        r = F.news2_score(rr=22, spo2=94, on_oxygen=True, sbp=105, hr=115, acvpu="A", temp_c=38.5)
        self.assertEqual(r["news2"], 9)


class TimeSeries(unittest.TestCase):
    def test_hand_values_and_unsorted_time(self):
        # points (0,10) (60,12) (120,14): slope 2 per minute, delta 4, pct 40 %
        s = F.summarise(np.array([120, 0, 60]), np.array([14, 10, 12]), expected_interval_s=60)
        self.assertEqual((s.first, s.last, s.delta), (10.0, 14.0, 4.0))
        self.assertAlmostEqual(s.slope_per_min, 2.0)
        self.assertAlmostEqual(s.pct_change, 40.0)
        self.assertEqual(s.trend, "rising")
        self.assertAlmostEqual(s.coverage, 1.0)

    def test_missing_and_coverage(self):
        s = F.summarise(np.array([0, 60, 120, 180]), np.array([10, np.nan, np.nan, 13]), expected_interval_s=60)
        self.assertEqual(s.n, 2); self.assertAlmostEqual(s.coverage, 0.5); self.assertEqual(s.trend, "insufficient data")
        self.assertEqual(F.summarise(np.array([]), np.array([])).trend, "no data")
        self.assertIsNone(F.summarise(np.array([0, 60]), np.array([0.0, 5.0])).pct_change)  # no division by zero


class HRVAndPeaks(unittest.TestCase):
    def test_hand_hrv(self):
        # NN = 0.8, 0.9, 0.8, 0.9 ... s for 400 beats: mean 850 ms; successive diffs all +-100 ms -> RMSSD 100, pNN50 100 %
        nn = np.tile([0.8, 0.9], 200)
        h = ecg.hrv_time_domain(nn)
        self.assertAlmostEqual(h.mean_nn_ms, 850.0)
        self.assertAlmostEqual(h.rmssd_ms, 100.0)
        self.assertAlmostEqual(h.pnn50_pct, 100.0)
        self.assertAlmostEqual(h.sdnn_ms, np.std(nn * 1000, ddof=1))
        self.assertAlmostEqual(h.mean_hr_bpm, 60000 / 850)

    def test_minimum_duration_and_gaps(self):
        self.assertTrue(ecg.hrv_time_domain(np.full(100, 0.8)).status.startswith("NOT COMPUTED"))  # 80 s < 120 s
        nn = np.tile([0.8, 0.9], 200).astype(float); nn[10] = np.nan
        h = ecg.hrv_time_domain(nn)  # differences across the gap are skipped, not bridged
        self.assertAlmostEqual(h.rmssd_ms, 100.0)

    def test_nn_filter(self):
        fs = 100.0
        peaks = np.cumsum([0, 80, 80, 80, 40, 120, 80, 80])  # one premature beat (0.4 s) then compensatory pause
        nn = ecg.nn_intervals_from_peaks(peaks, fs)
        self.assertTrue(math.isnan(nn[3]))       # 0.4 s: > 20 % change -> excluded
        lab = ["N", "N", "N", "N", "V", "N", "N", "N"]
        nnl = ecg.nn_intervals_from_peaks(peaks, fs, labels=lab)
        self.assertTrue(math.isnan(nnl[3]) and math.isnan(nnl[4]))  # intervals touching the V beat excluded
        self.assertAlmostEqual(nnl[0], 0.8)

    def test_detector_against_reference(self):
        fs = 250.0
        rng = np.random.default_rng(1)
        t = np.arange(0, 60, 1 / fs)
        ref = np.arange(0.5, 59.5, 0.75)
        x = 0.02 * rng.standard_normal(t.size)
        for r in ref:
            x += np.exp(-((t - r) ** 2) / (2 * 0.01 ** 2))
        det = ecg.detect_r_peaks(x, fs)
        m = ecg.match_peaks(det, (ref * fs).astype(int), fs)
        self.assertGreaterEqual(m.sensitivity, 0.99)
        self.assertGreaterEqual(m.positive_predictivity, 0.99)


if __name__ == "__main__":
    unittest.main()
