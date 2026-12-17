"""Tests for analysis/features_v2.py and analysis/ecg.py (synthetic data only)."""
import math
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import derived_features as v1  # noqa: E402
import features_v2 as v2  # noqa: E402
import ecg  # noqa: E402


class FormulaAgreement(unittest.TestCase):
    """Vectorised v2 must equal the scalar v1 reference on every row."""

    def setUp(self):
        rng = np.random.default_rng(1)
        n = 400
        self.df = pd.DataFrame({
            "hr": rng.uniform(10, 320, n), "sbp": rng.uniform(30, 310, n),
            "dbp": rng.uniform(5, 210, n), "map": rng.uniform(10, 260, n)})
        self.df.loc[::17, "sbp"] = np.nan
        self.df.loc[::23, "hr"] = np.nan

    def _cmp(self, vec, scalar_fn):
        for i, row in self.df.iterrows():
            ref = scalar_fn(row)
            a, b = vec.iloc[i], ref.value
            if b is None:
                self.assertTrue(math.isnan(a), (i, a, ref.flags))
            else:
                self.assertAlmostEqual(a, b, places=10)

    def test_pp(self):
        d = self.df
        self._cmp(v2.pulse_pressure(d.sbp, d.dbp), lambda r: v1.pulse_pressure(_f(r.sbp), _f(r.dbp)))

    def test_map(self):
        d = self.df
        self._cmp(v2.estimated_map(d.sbp, d.dbp), lambda r: v1.estimated_map(_f(r.sbp), _f(r.dbp)))

    def test_si(self):
        d = self.df
        self._cmp(v2.shock_index(d.hr, d.sbp), lambda r: v1.shock_index(_f(r.hr), _f(r.sbp)))

    def test_msi(self):
        d = self.df
        self._cmp(v2.msi_measured(d.hr, d["map"]), lambda r: v1.modified_shock_index(_f(r.hr), map_measured=_f(r["map"])))
        self._cmp(v2.msi_estimated(d.hr, d.sbp, d.dbp),
                  lambda r: v1.modified_shock_index(_f(r.hr), sbp=_f(r.sbp), dbp=_f(r.dbp)))

    def test_hand_values(self):
        self.assertEqual(v2.pulse_pressure(pd.Series([120.0]), pd.Series([80.0]))[0], 40.0)
        self.assertAlmostEqual(v2.estimated_map(pd.Series([120.0]), pd.Series([80.0]))[0], 93.3333333333)
        self.assertAlmostEqual(v2.shock_index(pd.Series([90.0]), pd.Series([120.0]))[0], 0.75)


def _f(x):
    return None if pd.isna(x) else float(x)


class RoxAndFio2(unittest.TestCase):
    def test_rox(self):
        self.assertAlmostEqual(v2.rox_index(pd.Series([94.0]), pd.Series([0.5]), pd.Series([25.0]))[0], 7.52)

    def test_rox_requires_all(self):
        r = v2.rox_index(pd.Series([94.0, np.nan]), pd.Series([np.nan, 0.5]), pd.Series([20.0, 20.0]))
        self.assertTrue(r.isna().all())

    def test_fio2_percent_declared(self):
        f, a = v2.fio2_to_fraction(pd.Series([21, 40, 0.5, 100, 150]), "percent")
        self.assertEqual(list(f.round(2).fillna(-1)), [0.21, 0.4, -1, 1.0, -1])
        self.assertEqual(a["contradicting_declared_unit"], 1)
        self.assertEqual(a["out_of_range_after_conversion"], 1)

    def test_fio2_fraction_declared(self):
        f, a = v2.fio2_to_fraction(pd.Series([0.21, 0.6, 40.0]), "fraction")
        self.assertEqual(a["contradicting_declared_unit"], 1)
        self.assertEqual(int(f.notna().sum()), 2)


class News2(unittest.TestCase):
    def test_all_normal_is_zero(self):
        r = v2.news2_score(rr=16, spo2=98, on_oxygen=False, sbp=125, hr=72, acvpu="A", temp_c=37.0)
        self.assertEqual(r["news2"], 0)

    def test_band_edges(self):
        r = v2.news2_score(rr=8, spo2=91, on_oxygen=True, sbp=90, hr=40, acvpu="V", temp_c=35.0)
        self.assertEqual(r["news2"], 3 + 3 + 2 + 3 + 3 + 3 + 3)
        r = v2.news2_score(rr=25, spo2=96, on_oxygen=False, sbp=220, hr=131, acvpu="A", temp_c=39.1)
        self.assertEqual(r["components"], {"rr": 3, "spo2": 0, "on_oxygen": 0, "sbp": 3, "hr": 3, "acvpu": 0, "temp_c": 2})
        r = v2.news2_score(rr=21, spo2=94, on_oxygen=False, sbp=101, hr=91, acvpu="A", temp_c=38.1)
        self.assertEqual(r["components"], {"rr": 2, "spo2": 1, "on_oxygen": 0, "sbp": 1, "hr": 1, "acvpu": 0, "temp_c": 1})

    def test_scale2(self):
        base = dict(rr=16, sbp=125, hr=72, acvpu="A", temp_c=37.0, spo2_scale=2)
        self.assertEqual(v2.news2_score(spo2=95, on_oxygen=False, **base)["components"]["spo2"], 0)
        self.assertEqual(v2.news2_score(spo2=95, on_oxygen=True, **base)["components"]["spo2"], 2)
        self.assertEqual(v2.news2_score(spo2=85, on_oxygen=True, **base)["components"]["spo2"], 2)

    def test_partial_is_not_news2(self):
        r = v2.news2_score(rr=16, spo2=98, sbp=125, hr=72, temp_c=37.0)
        self.assertIsNone(r["news2"])
        self.assertEqual(sorted(r["missing"]), ["acvpu", "on_oxygen"])
        self.assertFalse(v2.news2_input_audit(["rr", "spo2", "hr"])["complete"])


class Summaries(unittest.TestCase):
    def test_summary(self):
        t = np.arange(0, 600, 1.0)
        v = 60 + t / 60.0
        s = v2.summarise(t, v, expected_interval_s=1.0)
        self.assertAlmostEqual(s.slope_per_min, 1.0, places=6)
        self.assertEqual(s.trend, "rising")
        self.assertAlmostEqual(s.coverage, 1.0)
        self.assertEqual(s.first, 60.0)

    def test_empty(self):
        s = v2.summarise(np.array([]), np.array([]))
        self.assertEqual(s.n, 0)

    def test_distribution(self):
        d = v2.aggregate_distribution(pd.Series([1, 2, 3, 4, np.nan]))
        self.assertEqual(d["count"], 4)
        self.assertEqual(d["median"], 2.5)


def synthetic_ecg(fs=250, dur=300, hr=60, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(int(dur * fs)) / fs
    rr = 60.0 / hr + rng.normal(0, 0.03, int(dur * hr / 60) + 5)
    beats = np.cumsum(rr)
    beats = beats[beats < dur - 0.5]
    x = np.zeros_like(t)
    for b in beats:
        x += 1.0 * np.exp(-((t - b) ** 2) / (2 * 0.008 ** 2))         # QRS
        x += 0.25 * np.exp(-((t - b - 0.25) ** 2) / (2 * 0.04 ** 2))  # T wave
    x += 0.05 * rng.normal(size=t.size) + 0.2 * np.sin(2 * np.pi * 0.3 * t)
    return x, np.round(beats * fs).astype(int)


class EcgTests(unittest.TestCase):
    def test_detector_on_synthetic(self):
        for fs in (100, 250, 360):
            x, ref = synthetic_ecg(fs=fs)
            det = ecg.detect_r_peaks(x, fs)
            m = ecg.match_peaks(det, ref, fs)
            self.assertGreater(m.sensitivity, 0.99, fs)
            self.assertGreater(m.positive_predictivity, 0.99, fs)

    def test_match_counts(self):
        m = ecg.match_peaks(np.array([100, 300, 900]), np.array([102, 500, 905]), fs=100)
        self.assertEqual((m.true_positive, m.false_positive, m.false_negative), (2, 1, 1))

    def test_hrv_known(self):
        nn = np.array([1.0, 1.05] * 150)
        h = ecg.hrv_time_domain(nn)
        self.assertAlmostEqual(h.rmssd_ms, 50.0, places=6)
        self.assertAlmostEqual(h.mean_nn_ms, 1025.0, places=6)
        self.assertTrue(h.status.startswith("OK"))

    def test_hrv_too_short(self):
        h = ecg.hrv_time_domain(np.full(20, 0.8))
        self.assertIsNone(h.sdnn_ms)
        self.assertIn("NOT COMPUTED", h.status)

    def test_nn_labels(self):
        nn = ecg.nn_intervals_from_peaks(np.array([0, 100, 200, 300]), 100, labels=["N", "V", "N", "N"])
        self.assertTrue(np.isnan(nn[0]) and np.isnan(nn[1]))
        self.assertAlmostEqual(nn[2], 1.0)

    def test_low_fs_rejected(self):
        with self.assertRaises(ValueError):
            ecg.detect_r_peaks(np.zeros(1000), 50)


if __name__ == "__main__":
    unittest.main()
