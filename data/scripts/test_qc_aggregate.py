"""Aggregate-only safeguards for the QC reports.

These tests inspect the nested report STRUCTURE (keys, value types, list
contents), not just text. Fixtures are synthetic and built in memory or in a
temporary folder; no test reads the real raw-data folder except
``RegenerateRealReportsTests``, which only checks structure and prints
nothing from the data.

Run:  python -B -m unittest discover -s data\\scripts -p "test_*.py" -v
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qc_aggregate as agg  # noqa: E402
import qc_report as qc  # noqa: E402

SYNTH = "SYNTH"  # every synthetic identifier used below starts with this marker


def synthetic_wfdb_records():
    """Internal per-record structure as qc_report produces it, with synthetic names."""
    def rec(fs, n, desc, units_explicit=True):
        return {
            "header": {"record": f"{SYNTH}_rec", "n_signals": 1, "fs_hz": fs, "n_samples": n,
                       "duration_s": n / fs,
                       "signals": [{"file": f"{SYNTH}.dat", "format": "16", "gain": 200.0, "units": "mV",
                                    "baseline": 0, "adc_resolution_bits": 16, "adc_zero": 0,
                                    "description": desc, "units_explicit": units_explicit}]},
            "integrity": {f"{SYNTH}.dat": {"bytes": 2 * n, "expected_bytes": 2 * n, "size_matches_header": True}},
            "signals": {desc: {"samples": n, "invalid_samples": 1, "invalid_fraction": 1 / n,
                               "at_adc_limit_fraction": 0.0, "physical_min": -1.0, "physical_max": 2.0,
                               "physical_mean": 0.1, "units": "mV"}},
            "annotations": {"atr": {"n_annotations": 3, "by_label": {"N": 2, "V": 1},
                                    "last_annotation_sample": 10, "within_record": True}},
        }
    # Record names deliberately look like real identifiers, to prove they never leak.
    return {"x99": rec(100, 1000, "ECG"), "a77r": rec(100, 2000, "SpO2", units_explicit=False), "999": rec(360, 3600, "MLII")}


class GuardTests(unittest.TestCase):
    """1, 2 and 4: the recursive guard rejects identifiers and record collections."""

    def assertRejected(self, obj):
        self.assertTrue(agg.find_violations(obj), f"expected a violation for structure {list(obj) if isinstance(obj, dict) else type(obj)}")

    def test_identifier_keys_with_values_rejected_at_any_depth(self):
        for key in ("subject_id", "hadm_id", "stay_id", "patientunitstayid", "patient_id", "ecg_id",
                    "uniquepid", "record", "records", "record_name", "filename", "header", "visit_id"):
            self.assertRejected({"qc": {"deep": {"deeper": {key: "SYNTH-1"}}}})

    def test_counts_of_identifier_concepts_allowed(self):
        self.assertEqual(agg.find_violations({"unique_patients": 5, "stays_count": 3, "unit_stays_count": 2}), [])

    def test_count_key_must_hold_an_integer(self):
        self.assertRejected({"unique_patients": ["SYNTH-1", "SYNTH-2"]})
        self.assertRejected({"patient_count": True})
        self.assertRejected({"stays_seen": "SYNTH-1,SYNTH-2"})

    def test_lists_of_objects_rejected(self):
        self.assertRejected({"files": [{"rows": 3}, {"rows": 4}]})
        self.assertRejected({"qc": {"anything": [1, {"x": 1}]}})

    def test_long_lists_rejected(self):
        self.assertRejected({"values": list(range(agg.MAX_LIST_LEN + 1))})

    def test_numeric_and_record_like_keys_rejected(self):
        for key in ("100", "220045", "a01r", "p000001", "00001_lr", "bidmc_01"):
            self.assertRejected({"by_record": {key: 1}})

    def test_identifier_like_strings_rejected(self):
        for value in ("p000123", "p000123.psv", "00042_lr", "c10", "bidmc_07", "x.dat", "y.hea", "123456",
                      "a01r: header has no units", "see record 00007_lr for details"):
            self.assertRejected({"note": value})

    def test_messages_never_contain_the_offending_value(self):
        msgs = agg.find_violations({"qc": {"subject_id": "SYNTH-SECRET-42", "x": ["SYNTH-SECRET-43.psv"]}})
        self.assertTrue(msgs)
        self.assertFalse(any("SYNTH-SECRET" in m for m in msgs))

    def test_ordinary_aggregates_pass(self):
        ok = {"note": "MAP spans -23.0 to 801.0 mmHg (220052)", "rows_count": 10, "missing_fraction": 0.1, "range": [1.5, 9], "pairs": [[1, 973], [2, 3]],
              "flags": ["FiO2 values are all <= 1.0"], "declared_units": {"mV": 2}}
        self.assertEqual(agg.find_violations(ok), [])

    def test_top_level_keys_restricted(self):
        with self.assertRaises(ValueError):
            agg.assert_aggregate_only({"schema": agg.SCHEMA, "rows": [[1]]})


class PublicBuilderTests(unittest.TestCase):
    """2, 3, 4: builders drop per-record metadata but keep dataset-level aggregates."""

    def manifest(self):
        return {"manifest": "data/manifests/x.json", "files_count": 3, "matched_count": 3,
                "mismatched_or_missing_count": 0, "all_hashes_match": True,
                "official_checksum_files_count": 3, "local_hash_only_files_count": 0,
                "version": "1.0.0", "licence": "ODC-By 1.0", "licence_status": "verified", "total_bytes": 9}

    def test_wfdb_report_has_no_record_level_data(self):
        internal = {"kind": "wfdb", "units_source": "WFDB header files", "records": synthetic_wfdb_records(),
                    "flags": ["a77r: header gives no units for SpO2 (WFDB would assume mV)."]}
        rep = agg.build_public_report("mitbih_arrhythmia", "2026-12-10T00:00:00+00:00", self.manifest(), internal)
        text = json.dumps(rep)
        for name in ("x99", "a77r", '"999"', SYNTH):
            self.assertNotIn(name, text)
        def keys(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield k
                    yield from keys(v)
            elif isinstance(o, list):
                for v in o:
                    yield from keys(v)
        self.assertFalse({"header", "headers", "records", "integrity", "signals"} & set(keys(rep)))
        wf = rep["qc"]["wfdb_summary"]
        # Aggregates preserved and correct.
        self.assertEqual(wf["records_checked_count"], 3)
        self.assertEqual(wf["sampling_rates_hz"], [100, 360])
        self.assertEqual(wf["dat_size_matches_header_count"], 3)
        self.assertEqual(wf["channels_without_declared_units_count"], 1)
        self.assertEqual(wf["annotations"]["annotations_total"], 9)
        self.assertEqual(wf["annotations"]["by_label_total"], {"N": 6, "V": 3})
        self.assertEqual(wf["signal_types"]["ECG"]["physical_range"], [-1.0, 2.0])
        self.assertEqual(rep["flags"], ["One or more records: header gives no units for SpO2 (WFDB would assume mV)."])
        self.assertEqual(agg.find_violations(rep), [])

    def test_bidmc_files_pooled(self):
        def f(rows, missing):
            return {"columns": ["Time [s]", "HR"], "rows": rows, "implied_rate_hz": 1.0, "duration_s": rows - 1.0,
                    "non_increasing_time_steps": 0, "time_interval_s": None,
                    "columns_summary": {"Time [s]": {"rows": rows, "present": rows, "non_numeric": 0, "missing_fraction": 0, "min": 0, "max": rows - 1, "mean": 1.0},
                                        "HR": {"rows": rows, "present": rows - missing, "non_numeric": 0, "missing_fraction": 0, "min": 60, "max": 90, "mean": 75.0}}}
        internal = {"kind": "csv", "units_source": "x", "files": {"Numerics": [f(10, 1), f(10, 3)]}, "fixed_parameter_files": 2, "flags": []}
        rep = agg.build_public_report("bidmc", "t", self.manifest(), internal)
        nk = rep["qc"]["file_kinds"]["Numerics"]
        self.assertEqual(nk["files_count"], 2)
        self.assertEqual(nk["columns"]["HR"]["rows_total"], 20)
        self.assertAlmostEqual(nk["columns"]["HR"]["missing_fraction"], 0.2)
        self.assertEqual(nk["columns"]["HR"]["present_in_files_count"], 2)

    def test_eicu_identifier_columns_omitted(self):
        internal = {"kind": "csv.gz", "units_source": "x", "flags": [],
                    "vitalAperiodic": {"rows": 4, "columns": ["vitalaperiodicid", "patientunitstayid", "noninvasivesystolic"],
                                       "columns_summary": {"vitalaperiodicid": {"rows": 4, "present": 4, "missing_fraction": 0.0},
                                                           "patientunitstayid": {"rows": 4, "present": 4, "missing_fraction": 0.0},
                                                           "noninvasivesystolic": {"rows": 4, "present": 3, "missing_fraction": 0.25}}}}
        rep = agg.build_public_report("eicu_crd_demo", "t", self.manifest(), internal)
        va = rep["qc"]["vitalAperiodic"]
        self.assertNotIn("patientunitstayid", json.dumps(rep))
        self.assertEqual(va["identifier_columns_omitted_count"], 2)
        self.assertIn("noninvasivesystolic", va["variables"])

    def test_builder_refuses_unsafe_output(self):
        internal = {"kind": "psv", "units_source": "x", "files": 1, "header_consistent": True, "n_columns": 2,
                    "total_rows_hours": 2, "rows_per_stay": {"min": 2, "median": 2, "max": 2},
                    "iculos_step_hours": {"1.0": 1}, "stays_with_any_sepsis_label": 0,
                    "variables": {"HR": {"rows": 2, "present": 2, "subject_id": "SYNTH-9"}}, "flags": []}
        with self.assertRaises(ValueError):
            agg.build_public_report("challenge2019", "t", self.manifest(), internal)


class FixtureSafetyTests(unittest.TestCase):
    """5: fixtures are synthetic and the tests never touch the real raw folder."""

    def test_fixture_identifiers_are_marked_synthetic(self):
        for rec in synthetic_wfdb_records().values():
            self.assertTrue(rec["header"]["record"].startswith(SYNTH))
            for name in rec["integrity"]:
                self.assertTrue(name.startswith(SYNTH))

    def test_handlers_read_only_the_folder_they_are_given(self):
        real = Path(qc.RAW_DIR).resolve()
        opened = []
        original = Path.open

        def spy(self, *a, **k):
            opened.append(Path(self).resolve())
            return original(self, *a, **k)

        with tempfile.TemporaryDirectory() as d:
            sub = Path(d) / "training" / "training_setA"
            sub.mkdir(parents=True)
            (sub / "SYNTH.psv").write_text("HR|ICULOS|SepsisLabel\n80|1|0\n81|2|0\n")
            Path.open = spy
            try:
                internal = qc.qc_challenge2019(Path(d))
            finally:
                Path.open = original
        self.assertEqual(internal["total_rows_hours"], 2)
        self.assertTrue(opened)
        self.assertFalse(any(str(p).startswith(str(real)) for p in opened))


class RegenerateRealReportsTests(unittest.TestCase):
    """6: regenerate all seven reports from the local pilot data and verify structure.

    Writes to a temporary folder (the committed reports are not touched) and
    prints nothing from the data. Skipped where the raw pilot folder is absent.
    """

    IDS = ["apnea_ecg", "bidmc", "challenge2019", "eicu_crd_demo", "mimic_iv_demo", "mitbih_arrhythmia", "ptbxl"]

    def test_all_seven(self):
        missing = [i for i in self.IDS if not (Path(qc.RAW_DIR) / i).exists()]
        if missing:
            self.skipTest(f"raw pilot data not on this machine ({len(missing)} of 7 folders missing)")
        for ds_id in self.IDS:
            with self.subTest(dataset=ds_id):
                rep = qc.build_report(ds_id, Path(qc.RAW_DIR) / ds_id)
                self.assertEqual(agg.find_violations(rep), [])
                self.assertEqual(set(rep), agg.ALLOWED_TOP_KEYS)
                self.assertEqual(rep["schema"], agg.SCHEMA)
                mc = rep["manifest_check"]
                self.assertTrue(mc["all_hashes_match"])
                self.assertEqual(mc["matched_count"], mc["files_count"])
                self.assertIsInstance(rep["flags"], list)
                self.assertIn("kind", rep["qc"])
                md = qc.write_markdown(ds_id, rep)
                self.assertIn("Dataset-level aggregates only", md)

    def test_committed_reports_are_aggregate_only(self):
        rdir = Path(__file__).resolve().parents[1] / "reports"
        files = sorted(rdir.glob("*_qc.json"))
        if not files:
            self.skipTest("no committed reports")
        self.assertEqual(len(files), 7)
        for f in files:
            with self.subTest(report=f.name):
                rep = json.loads(f.read_text(encoding="utf-8"))
                self.assertEqual(rep.get("schema"), agg.SCHEMA)
                self.assertEqual(agg.find_violations(rep), [])


if __name__ == "__main__":
    unittest.main()
