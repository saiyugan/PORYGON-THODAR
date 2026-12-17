"""Validator for data/dataset_registry.json and data/derived_parameter_registry.json.

Run from the project root:  python -m unittest data/scripts/test_registry.py -v
"""

import json
import unittest
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
REG = json.loads((DATA / "dataset_registry.json").read_text(encoding="utf-8"))
DREG = json.loads((DATA / "derived_parameter_registry.json").read_text(encoding="utf-8"))

STATUSES = {"RESEARCHED", "SOURCE_VERIFIED", "LICENSE_VERIFIED", "PILOT_READY", "PREPARED",
            "RESTRICTED", "NOT_SUITABLE", "NEEDS_FURTHER_RESEARCH"}
REQUIRED = {"id", "name", "version", "category", "population", "setting", "access", "licence",
            "official_urls", "doi", "size", "subjects", "signals", "has", "status", "pilot",
            "unknowns", "restrictions", "use_in_project", "last_checked"}


class DatasetRegistryTests(unittest.TestCase):
    def test_status_vocabulary_matches_brief(self):
        self.assertEqual(set(REG["statuses"]), STATUSES)

    def test_entries_complete_and_unique(self):
        ids = [d["id"] for d in REG["datasets"]]
        self.assertEqual(len(ids), len(set(ids)), "duplicate ids")
        for d in REG["datasets"]:
            self.assertTrue(REQUIRED <= set(d), f"{d['id']} missing {REQUIRED - set(d)}")
            self.assertIn(d["status"], STATUSES, d["id"])

    def test_urls_are_https(self):
        for d in REG["datasets"]:
            self.assertTrue(d["official_urls"], d["id"])
            for u in d["official_urls"] + [d["licence"]["source"]]:
                self.assertTrue(u.startswith("https://"), f"{d['id']}: {u}")

    def test_licence_only_when_verified(self):
        for d in REG["datasets"]:
            lic = d["licence"]
            if lic["verified"]:
                self.assertNotIn(lic["name"], (None, "", "UNKNOWN", "UNRESOLVED"), d["id"])
                self.assertFalse(lic.get("conflict", False), d["id"])
            elif lic["name"] == "UNRESOLVED":
                self.assertTrue(lic.get("conflict"), d["id"])
                self.assertGreaterEqual(len(lic.get("candidates", [])), 2, d["id"])
                self.assertTrue(lic.get("note"), d["id"])
            else:
                self.assertEqual(lic["name"], "UNKNOWN", d["id"])
                self.assertIn(d["status"], {"RESEARCHED", "SOURCE_VERIFIED", "NEEDS_FURTHER_RESEARCH"}, d["id"])

    def test_challenge2019_licence_not_marked_verified(self):
        d = {x["id"]: x for x in REG["datasets"]}["challenge2019"]
        self.assertFalse(d["licence"]["verified"])
        self.assertEqual(d["licence"]["name"], "UNRESOLVED")
        text = " ".join(d["licence"]["candidates"])
        self.assertIn("CC BY 4.0", text)
        self.assertIn("ODbL", text)
        man = json.loads((DATA / "manifests" / "challenge2019.json").read_text(encoding="utf-8"))
        self.assertTrue(man["licence"].startswith("UNRESOLVED"))
        plan = json.loads((DATA / "scripts" / "pilot_plan.json").read_text(encoding="utf-8"))
        cplan = {x["id"]: x for x in plan["datasets"]}["challenge2019"]
        self.assertTrue(cplan["licence"].startswith("UNRESOLVED"))

    def test_docs_do_not_claim_challenge_licence_resolved(self):
        root = DATA.parent / "docs"
        todo = (root / "TODO.md").read_text(encoding="utf-8")
        self.assertNotIn("Challenge 2019: CC BY 4.0", todo)
        self.assertIn("UNRESOLVED", todo)
        for name in ("clinical_dataset_portfolio.md", "real_clinical_data_research.md"):
            self.assertIn("UNRESOLVED", (root / name).read_text(encoding="utf-8"), name)

    def test_unknowns_explicit(self):
        for d in REG["datasets"]:
            for key in ("version", "doi"):
                self.assertTrue(d[key], f"{d['id']}.{key} empty: use 'UNKNOWN'")
            if d["size"]["value"] == "UNKNOWN":
                self.assertFalse(d["size"]["verified"], d["id"])

    def test_prepared_has_manifest_and_report(self):
        for d in REG["datasets"]:
            done = d["pilot"]["done"]
            self.assertEqual(done, d["status"] == "PREPARED", d["id"])
            if done:
                self.assertTrue((DATA / "manifests" / f"{d['id']}.json").exists(), f"{d['id']} manifest")
                self.assertTrue((DATA / "reports" / f"{d['id']}_qc.json").exists(), f"{d['id']} QC report")
            else:
                self.assertTrue(d["pilot"].get("reason"), f"{d['id']} needs a reason for no pilot")

    def test_restricted_means_credentialed(self):
        for d in REG["datasets"]:
            self.assertEqual(d["status"] == "RESTRICTED", d["access"] == "credentialed", d["id"])

    def test_healthy_volunteers_flagged(self):
        for d in REG["datasets"]:
            self.assertIn(d["population"], {"patients", "healthy_volunteers"}, d["id"])
            if d["population"] == "healthy_volunteers":
                self.assertTrue(any("NOT patient data" in r for r in d["restrictions"]), d["id"])

    def test_manifests_consistent(self):
        for d in REG["datasets"]:
            m = DATA / "manifests" / f"{d['id']}.json"
            if not m.exists():
                continue
            man = json.loads(m.read_text(encoding="utf-8"))
            self.assertEqual(man["version"], d["version"], d["id"])
            if d["licence"]["name"] == "UNRESOLVED":
                self.assertTrue(man["licence"].startswith("UNRESOLVED"), d["id"])
            else:
                self.assertEqual(man["licence"], d["licence"]["name"], d["id"])
            self.assertLessEqual(man["total_bytes"], 500 * 1024 * 1024, d["id"])
            for f in man["files"]:
                self.assertEqual(len(f["sha256"]), 64)
                self.assertTrue(f["url"].startswith("https://physionet.org/files/"))
                if f["upstream_sha256"] is not None:
                    self.assertTrue(f["match"])


class DerivedRegistryTests(unittest.TestCase):
    def test_entries(self):
        allowed = {"IMPLEMENTED", "RESEARCH_ONLY_NOT_IMPLEMENTED", "NOT_SUPPORTED"}
        ids = [p["id"] for p in DREG["parameters"]]
        self.assertEqual(len(ids), len(set(ids)))
        for p in DREG["parameters"]:
            self.assertIn(p["status"], allowed, p["id"])
            self.assertTrue(p["unit"], p["id"])
            if p["status"] == "IMPLEMENTED":
                self.assertTrue(p["function"].startswith("analysis/derived_features.py:"), p["id"])

    def test_estimates_labelled(self):
        by_id = {p["id"]: p for p in DREG["parameters"]}
        self.assertTrue(by_id["map_estimated"]["is_estimate"])
        self.assertTrue(by_id["msi_estimated_map"]["is_estimate"])
        self.assertFalse(by_id["msi_measured_map"]["is_estimate"])

    def test_scores_and_hrv_not_implemented(self):
        by_id = {p["id"]: p for p in DREG["parameters"]}
        for s in ("news2", "mews", "qsofa", "sofa"):
            self.assertEqual(by_id[s]["status"], "RESEARCH_ONLY_NOT_IMPLEMENTED")
        self.assertEqual(by_id["hrv_from_coarse_data"]["status"], "NOT_SUPPORTED")


if __name__ == "__main__":
    unittest.main()
