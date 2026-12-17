"""End-to-end test of analysis/pipeline/process_physio.py on SYNTHETIC
fixtures that mimic each dataset's file layout (no real data involved)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "analysis" / "pipeline"))
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "analysis" / "tests"))
import process_physio as pp  # noqa: E402
from test_features_v2 import synthetic_ecg  # noqa: E402

try:
    import wfdb
except ImportError:  # pragma: no cover
    wfdb = None


def make_fixtures(raw: Path) -> None:
    rng = np.random.default_rng(0)
    # BIDMC-like
    b = raw / "bidmc_full" / "bidmc_csv"
    b.mkdir(parents=True)
    for rec in ("01", "02"):
        n = 481
        pd.DataFrame({"Time [s]": np.arange(n), " HR": 80 + rng.normal(0, 2, n), " PULSE": 80.0,
                      " RESP": 16 + rng.normal(0, 1, n), " SpO2": 97.0}).to_csv(b / f"bidmc_{rec}_Numerics.csv", index=False)
        x, _ = synthetic_ecg(fs=125, dur=480, hr=80, seed=int(rec))
        pd.DataFrame({"Time [s]": np.round(np.arange(x.size) / 125, 2), " RESP": 0.0, " PLETH": 0.0, " V": 0.0,
                      " AVR": 0.0, " II": x}).to_csv(b / f"bidmc_{rec}_Signals.csv", index=False)
    # MIMIC-IV demo-like
    m = raw / "mimic_iv_demo" / "icu"
    m.mkdir(parents=True)
    rows = []
    for stay in (1, 2):
        for h in range(30):
            t = pd.Timestamp("2150-01-01") + pd.Timedelta(hours=h)
            for item, val, u in [(220045, 90 + h, "bpm"), (220277, 95, "%"), (220210, 20, "insp/min"),
                                 (223762, 37.0 if h != 5 else 99.0, "°C"), (223761, 98.6, "°F"),
                                 (220179, 120, "mmHg"), (220180, 80, "mmHg"), (220181, 93, "mmHg"),
                                 (223835, 40 if h != 7 else 0.4, "%")]:
                rows.append({"stay_id": stay, "charttime": str(t), "itemid": item, "valuenum": val, "valueuom": u})
    pd.DataFrame(rows).to_csv(m / "chartevents.csv.gz", index=False)
    # eICU demo-like
    e = raw / "eicu_crd_demo"
    e.mkdir(parents=True)
    n = 100
    pd.DataFrame({"patientunitstayid": np.repeat([10, 11], n // 2), "observationoffset": np.tile(np.arange(0, 250, 5), 2),
                  "temperature": np.where(np.arange(n) == 3, 98.0, 37.0), "sao2": 96.0, "heartrate": 85.0,
                  "respiration": 18.0, "systemicsystolic": np.where(np.arange(n) == 4, -5.0, 115.0),
                  "systemicdiastolic": 70.0, "systemicmean": 85.0}).to_csv(e / "vitalPeriodic.csv.gz", index=False)
    pd.DataFrame({"patientunitstayid": [10, 11], "observationoffset": [7, 9], "noninvasivesystolic": [130, 125],
                  "noninvasivediastolic": [75, 70], "noninvasivemean": [93, 88]}).to_csv(e / "vitalAperiodic.csv.gz", index=False)
    # VitalDB-like
    v = raw / "vitaldb_subset"
    v.mkdir(parents=True)
    k = 600
    c = pd.DataFrame({"t_s": np.arange(k) * 2.0, "hr": 70.0, "spo2": 99.0, "temp": 36.4, "rr": 12.0,
                      "nibp_sbp": np.where(np.arange(k) % 150 == 0, 118.0, np.nan),
                      "nibp_dbp": np.where(np.arange(k) % 150 == 0, 70.0, np.nan),
                      "nibp_mbp": np.where(np.arange(k) % 150 == 0, 86.0, np.nan), "fio2": 50.0})
    c.to_parquet(v / "case_0001.parquet")
    if wfdb is None:
        return
    # MIT-BIH-like
    mb = raw / "mitbih_arrhythmia_full"
    mb.mkdir(parents=True)
    for r in ("100", "101"):
        x, beats = synthetic_ecg(fs=360, dur=300, hr=75, seed=int(r))
        wfdb.wrsamp(r, fs=360, units=["mV"], sig_name=["MLII"], p_signal=x.reshape(-1, 1), fmt=["212"],
                    write_dir=str(mb))
        sym = ["N"] * len(beats)
        sym[10] = "V"
        wfdb.wrann(r, "atr", beats, symbol=sym, write_dir=str(mb))
    # Apnea-ECG-like
    ap = raw / "apnea_ecg_full"
    ap.mkdir(parents=True)
    x, _ = synthetic_ecg(fs=100, dur=900, hr=65, seed=7)
    wfdb.wrsamp("a01", fs=100, units=["mV"], sig_name=["ECG"], p_signal=x.reshape(-1, 1), fmt=["16"], write_dir=str(ap))
    wfdb.wrann("a01", "apn", np.arange(0, 900 * 100, 6000), symbol=["A", "N"] * 7 + ["A"], write_dir=str(ap))


@unittest.skipIf(wfdb is None, "wfdb not installed")
class PipelineSynthetic(unittest.TestCase):
    def test_all_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw, out = Path(tmp) / "raw", Path(tmp) / "processed"
            make_fixtures(raw)
            pp.RAW, pp.OUT = raw, out
            names = ["bidmc_full", "mitbih_arrhythmia_full", "apnea_ecg_full", "mimic_iv_demo", "eicu_crd_demo",
                     "vitaldb_subset", "challenge2019"]
            try:
                rc = pp.main(names)
            finally:
                # release the pipeline's log file so Windows can delete the temporary folder
                import logging
                for h in logging.getLogger().handlers[:]:
                    h.close()
                    logging.getLogger().removeHandler(h)
            st = json.loads((out / "processing_status.json").read_text())
            for n in names:
                self.assertIn(st[n]["processing_status"], ("PROCESSED", "LEGAL HOLD"), (n, st[n]))
            self.assertEqual(rc, 0)
            # derived values exist and match hand calculation
            mim = pd.read_parquet(out / "feature_tables" / "mimic_iv_demo_derived.parquet")
            self.assertAlmostEqual(mim.pulse_pressure.dropna().iloc[0], 40.0)
            self.assertAlmostEqual(mim.map_estimated.dropna().iloc[0], 80 + 40 / 3)
            self.assertTrue(mim.rox_index.notna().any())
            self.assertAlmostEqual(mim.rox_index.dropna().iloc[0], (95 / 0.4) / 20)
            audit = json.loads((out / "qc" / "mimic_iv_demo_unit_audit.json").read_text())
            self.assertEqual(audit["checks"]["temperature"]["celsius_item_values_above_45_flagged"], 2)
            self.assertEqual(audit["checks"]["fio2"]["contradicting_declared_unit"], 2)
            ei = json.loads((out / "qc" / "eicu_crd_demo_unit_audit.json").read_text())
            self.assertEqual(ei["checks"]["temperature"]["above_45_flagged_likely_fahrenheit"], 1)
            vdb = pd.read_parquet(out / "feature_tables" / "vitaldb_subset_derived.parquet")
            self.assertAlmostEqual(vdb.shock_index.dropna().iloc[0], 70 / 118)
            mb = json.loads((out / "summaries" / "mitbih_arrhythmia_full_aggregate.json").read_text())
            self.assertGreater(mb["detector_validation_pooled"]["sensitivity"], 0.99)
            self.assertEqual(st["challenge2019"]["outputs"], [])
            # aggregate files never carry the original ids
            for f in (out / "summaries").glob("*.json"):
                txt = f.read_text()
                self.assertNotIn('"stay_id"', txt)
                self.assertNotIn("patientunitstayid", txt)


if __name__ == "__main__":
    unittest.main()
