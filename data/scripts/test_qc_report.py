"""Self-tests for qc_report.py using small SYNTHETIC files (no real data).

Run:  python -m unittest data/scripts/test_qc_report.py -v   (from project root)
"""

import array
import csv
import gzip
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qc_report as qc  # noqa: E402


def write_fmt16(path, channels):
    a = array.array("h")
    for frame in zip(*channels):
        a.extend(frame)
    if sys.byteorder != "little":
        a.byteswap()
    path.write_bytes(a.tobytes())


def write_fmt212(path, ch0, ch1):
    out = bytearray()
    for s1, s2 in zip(ch0, ch1):
        s1 &= 0xFFF
        s2 &= 0xFFF
        out += bytes([s1 & 0xFF, ((s1 >> 8) & 0x0F) | ((s2 >> 4) & 0xF0), s2 & 0xFF])
    path.write_bytes(bytes(out))


def write_ann(path, items):
    """items: list of (code, interval). Adds a SKIP for big intervals."""
    out = bytearray()
    for code, interval in items:
        if interval > 1023:
            out += (59 << 10).to_bytes(2, "little")
            out += ((interval >> 16) & 0xFFFF).to_bytes(2, "little")
            out += (interval & 0xFFFF).to_bytes(2, "little")
            interval = 0
        out += ((code << 10) | interval).to_bytes(2, "little")
    out += b"\x00\x00"
    path.write_bytes(bytes(out))


class WfdbTests(unittest.TestCase):
    def test_fmt212_roundtrip_and_annotations(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            ch0 = [0, 100, -100, 2047, -2047, 5]
            ch1 = [10, -10, 200, -200, 0, -2048]  # last is the invalid marker
            write_fmt212(d / "r1.dat", ch0, ch1)
            (d / "r1.hea").write_text(
                "r1 2 360 6\nr1.dat 212 200 11 1024 0 0 0 MLII\nr1.dat 212 200 11 1024 0 0 0 V5\n")
            write_ann(d / "r1.atr", [(1, 1), (1, 2), (5, 1), (28, 0)])
            res = qc.qc_wfdb_records(d, ["r1"], ["atr"])["r1"]
            self.assertTrue(res["integrity"]["r1.dat"]["size_matches_header"])
            self.assertEqual(res["header"]["fs_hz"], 360)
            self.assertEqual(qc.read_dat(d / "r1.dat", "212", 2), [ch0, ch1])
            v5 = res["signals"]["V5"]
            self.assertEqual(v5["invalid_samples"], 1)
            mlii = res["signals"]["MLII"]
            self.assertAlmostEqual(mlii["physical_max"], (2047 - 1024) / 200, places=4)
            ann = res["annotations"]["atr"]
            self.assertEqual(ann["by_label"], {"N": 2, "V": 1, "+": 1})
            self.assertEqual(ann["last_annotation_sample"], 4)
            self.assertTrue(ann["within_record"])

    def test_fmt16_units_baseline_and_skip(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            write_fmt16(d / "x.dat", [[0, 1000, -1000, -32768], [5, 5, 5, 5]])
            (d / "x.hea").write_text(
                "x 2 100 4\nx.dat 16 1000.0(0)/mV 16 0 0 0 0 I\nx.dat 16 200 12 0 0 0 0 SpO2\n")
            write_ann(d / "x.apn", [(1, 2000), (8, 1)])
            res = qc.qc_wfdb_records(d, ["x"], ["apn"])["x"]
            self.assertEqual(res["signals"]["I"]["units"], "mV")
            self.assertIn("not stated", res["signals"]["SpO2"]["units"])
            self.assertEqual(res["signals"]["I"]["physical_max"], 1.0)
            self.assertEqual(res["signals"]["I"]["invalid_samples"], 1)
            self.assertEqual(res["annotations"]["apn"]["by_label"], {"N": 1, "A": 1})
            self.assertEqual(res["annotations"]["apn"]["last_annotation_sample"], 2001)
            self.assertFalse(res["annotations"]["apn"]["within_record"])

    def test_size_mismatch_detected(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            write_fmt16(d / "y.dat", [[1, 2, 3]])
            (d / "y.hea").write_text("y 1 100 5\ny.dat 16 200 16 0 0 0 0 ECG\n")
            res = qc.qc_wfdb_records(d, ["y"], [])["y"]
            self.assertFalse(res["integrity"]["y.dat"]["size_matches_header"])


class TabularTests(unittest.TestCase):
    def test_challenge_psv_aggregates_and_fio2_flag(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            sub = d / "training" / "training_setA"
            sub.mkdir(parents=True)
            hdr = ["HR", "Temp", "FiO2", "ICULOS", "SepsisLabel"]
            rows = [[80, "NaN", 0.4, 1, 0], ["NaN", 37.0, "NaN", 2, 0], [90, 37.5, 0.5, 3, 1]]
            (sub / "p1.psv").write_text("|".join(hdr) + "\n" + "\n".join("|".join(map(str, r)) for r in rows) + "\n")
            res = qc.qc_challenge2019(d)
            self.assertEqual(res["total_rows_hours"], 3)
            self.assertEqual(res["iculos_step_hours"], {"1.0": 2})
            self.assertEqual(res["stays_with_any_sepsis_label"], 1)
            self.assertAlmostEqual(res["variables"]["HR"]["missing_fraction"], round(1 / 3, 4))
            self.assertEqual(res["variables"]["HR"]["documented_unit"], "beats per minute")
            self.assertTrue(any("FiO2" in f for f in res["flags"]))

    def test_bidmc_time_interval(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            sub = d / "bidmc_csv"
            sub.mkdir()
            with (sub / "bidmc_01_Numerics.csv").open("w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["Time [s]", " HR", " SpO2"])
                for t in range(5):
                    w.writerow([t, 80 + t, "NaN" if t == 2 else 97])
            res = qc.qc_bidmc(d)
            f = res["files"]["Numerics"][0]
            self.assertEqual(f["implied_rate_hz"], 1.0)
            self.assertEqual(f["columns"], ["Time [s]", "HR", "SpO2"])
            self.assertAlmostEqual(f["columns_summary"]["SpO2"]["missing_fraction"], 0.2)

    def test_bidmc_rounded_time_column(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            sub = d / "bidmc_csv"
            sub.mkdir()
            with (sub / "bidmc_09_Signals.csv").open("w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["Time [s]", " PLETH"])
                for i in range(126):  # 125 Hz, time rounded to 2 decimals
                    w.writerow([round(i / 125, 2), 0.5])
            res = qc.qc_bidmc(d)
            f = res["files"]["Signals"][0]
            self.assertEqual(f["implied_rate_hz"], 125.0)
            self.assertGreater(f["non_increasing_time_steps"], 0)
            self.assertTrue(any("rounded" in x for x in res["flags"]))

    def test_eicu_and_mimic_gz(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            with gzip.open(d / "vitalPeriodic.csv.gz", "wt", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["vitalperiodicid", "patientunitstayid", "observationoffset", "heartrate", "temperature"])
                for i, off in enumerate([0, 5, 10, 20]):
                    w.writerow([i, 1, off, 80, ""])
            res = qc.qc_eicu_demo(d)["vitalPeriodic"]
            self.assertEqual(res["offset_step_minutes_top5"][0], [5, 2])
            self.assertEqual(res["variables"]["temperature"]["missing_fraction"], 1.0)

            (d / "icu").mkdir()
            with gzip.open(d / "icu" / "d_items.csv.gz", "wt", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["itemid", "label", "unitname"])
                w.writerow([220045, "Heart Rate", "bpm"])
                w.writerow([999, "Something else", ""])
            with gzip.open(d / "icu" / "chartevents.csv.gz", "wt", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["subject_id", "stay_id", "itemid", "valuenum", "valueuom"])
                w.writerow([1, 10, 220045, 80, "bpm"])
                w.writerow([1, 10, 220045, 90, "bpm"])
                w.writerow([1, 10, 999, 1, ""])
            m = qc.qc_mimic_demo(d)["chartevents"]
            self.assertEqual(m["rows"], 3)
            self.assertEqual(list(m["vital_sign_items"]), ["220045"])
            self.assertEqual(m["vital_sign_items"]["220045"]["valuenum_max"], 90)


if __name__ == "__main__":
    unittest.main()
