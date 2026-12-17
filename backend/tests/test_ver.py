"""Vēr: reason links, four deterministic detectors, review workflow, access
control, AI-suggestion isolation. All inputs are fixed, so results are
reproducible."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from thodar.models import (AuditEvent, MedicalCondition, Medication, MedicationEvent, MedicationReason, Observation,
                           ReasonOrigin, VerFinding)
from thodar.ver import detectors as D
from thodar.ver import knowledge as kb
from thodar.ver import service

from .helpers import ApiTestCase

DAY0 = datetime(2026, 6, 1, 9, 0, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


def d(n):
    return DAY0 + timedelta(days=n)


class VerBase(ApiTestCase):
    """Builders that write records with explicit times (the API stamps 'now')."""

    def med(self, name, start, hospital=None, status="active", by=None, patient=None):
        p = patient or self.p1
        by = by or self.clin_a
        m = Medication(patient_id=p.id, name=name, status=status, source="clinician_entered", verification="verified",
                       created_by_user_id=by.id, prescriber_user_id=by.id, hospital_id=(hospital or self.h_a).id,
                       created_at=start)
        self.db.add(m)
        self.db.flush()
        self.event(m, "prescribed", start, by=by)
        return m

    def event(self, m, kind, at, by=None, source="clinician_entered", verification="verified"):
        e = MedicationEvent(medication_id=m.id, patient_id=m.patient_id, event_type=kind, occurred_at=at,
                            recorded_by_user_id=(by or self.clin_a).id, source=source, verification=verification)
        self.db.add(e)
        self.db.flush()
        return e

    def symptom(self, text, at, patient=None, by=None, source="patient_reported", verification="unverified"):
        o = Observation(patient_id=(patient or self.p1).id, code="symptom", value_text=text, observed_at=at,
                        source=source, verification=verification, recorded_by_user_id=(by or self.pat1).id)
        self.db.add(o)
        self.db.flush()
        return o

    def condition(self, name, status="active", at=DAY0, patient=None):
        c = MedicalCondition(patient_id=(patient or self.p1).id, name=name, status=status, source="clinician_entered",
                             verification="verified", recorded_by_user_id=self.clin_a.id, recorded_at=at)
        self.db.add(c)
        self.db.flush()
        return c

    def reason(self, m, relation, at, **kw):
        kw.setdefault("source", "clinician_entered")
        kw.setdefault("verification", "verified")
        r = MedicationReason(patient_id=m.patient_id, medication_id=m.id, relation=relation, recorded_at=at,
                             recorded_by_user_id=kw.pop("by", self.clin_a).id, hospital_id=self.h_a.id, **kw)
        self.db.add(r)
        self.db.flush()
        return r

    def findings(self, patient=None, detector=None):
        self.db.commit()
        rows = service.evaluate(self.db, (patient or self.p1).id, NOW)
        return [f for f in rows if f.active and (detector is None or f.detector == detector)]


class KnowledgeTests(VerBase):
    def test_generic_and_brand_matching(self):
        self.assertEqual(kb.ingredient("Amlodipine 5 mg tablet"), "amlodipine")
        self.assertEqual(kb.ingredient("NORVASC"), "amlodipine")
        self.assertEqual(kb.ingredient("Zocor (synthetic record)"), "simvastatin")
        self.assertEqual(kb.drug_class("Lasix 40 mg"), "loop diuretic")
        self.assertIsNone(kb.ingredient("Village clinic tablet"))  # unknown names are never guessed
        self.assertEqual(kb.matching_effects("My ankles have been swollen"), ["peripheral_oedema"])
        self.assertEqual(kb.matching_effects("swelling in both legs"), ["peripheral_oedema"])
        self.assertEqual(kb.matching_effects("headache"), [])
        self.assertTrue(all(e["source"] and e["source_checked"] is False for e in kb.ADVERSE_EFFECTS))


class CascadeTests(VerBase):
    def test_amlodipine_swelling_furosemide_across_hospitals(self):
        a = self.med("Amlodipine 5 mg", d(0), self.h_a)
        s = self.symptom("My ankles have been swollen", d(30))
        f = self.med("Furosemide 40 mg", d(45), self.h_b, by=self.clin_b)
        found = self.findings(detector="cascade")
        self.assertEqual(len(found), 1)
        ev = json.loads(found[0].evidence_json)
        self.assertEqual([e["kind"] for e in ev["chain"]], ["medication_started", "symptom", "medication_started"])
        self.assertEqual([e["hospital"] for e in ev["chain"]][::2], ["Hospital A", "Hospital B"])
        self.assertIn("not proof", found[0].explanation)
        self.assertIn("Possible prescribing cascade", found[0].title)
        self.assertTrue(ev["unverified"])  # the patient's symptom report is unverified and says so
        self.assertEqual(found[0].fingerprint, f"cascade:{a.id}:{s.id}:{f.id}")

    def test_brand_names_also_match(self):
        self.med("Norvasc", d(0))
        self.symptom("ankle swelling", d(10))
        self.med("Lasix", d(20))
        self.assertEqual(len(self.findings(detector="cascade")), 1)

    def test_wrong_chronology_does_not_fire(self):
        self.med("Amlodipine 5 mg", d(0))
        self.symptom("swollen ankles", d(50))
        self.med("Furosemide 40 mg", d(40))   # diuretic BEFORE the swelling
        self.assertEqual(self.findings(detector="cascade"), [])
        self.symptom("swollen feet", d(-5))     # swelling BEFORE amlodipine
        self.assertEqual(self.findings(detector="cascade"), [])

    def test_unrelated_symptom_or_drug_does_not_fire(self):
        self.med("Amlodipine 5 mg", d(0))
        self.symptom("headache", d(10))
        self.med("Furosemide 40 mg", d(20))
        self.assertEqual(self.findings(detector="cascade"), [])

    def test_outside_window_does_not_fire(self):
        self.med("Amlodipine 5 mg", d(0))
        self.symptom("swollen ankles", d(D.RULES["cascade_window_days"] + 10))
        self.med("Furosemide 40 mg", d(D.RULES["cascade_window_days"] + 20))
        self.assertEqual(self.findings(detector="cascade"), [])


class ResurrectionTests(VerBase):
    def test_restart_after_adverse_stop_fires_with_reason(self):
        s1 = self.med("Simvastatin 20 mg", d(0), status="discontinued")
        stop = self.event(s1, "discontinued", d(60))
        self.reason(s1, "stopped_because", d(60), category="adverse_effect", medication_event_id=stop.id, reason_text="muscle pain")
        self.med("Zocor 40 mg", d(120), self.h_b, by=self.clin_b)   # brand of the same ingredient, other hospital
        found = self.findings(detector="resurrection")
        self.assertEqual(len(found), 1)
        self.assertIn("muscle pain", found[0].explanation)
        self.assertIn("does not block", found[0].explanation)

    def test_stop_for_other_reasons_or_different_drug_does_not_fire(self):
        s1 = self.med("Simvastatin 20 mg", d(0), status="discontinued")
        stop = self.event(s1, "discontinued", d(60))
        self.reason(s1, "stopped_because", d(60), category="condition_resolved", medication_event_id=stop.id)
        self.med("Simvastatin 20 mg", d(120))
        self.med("Atorvastatin 10 mg", d(130))
        self.assertEqual(self.findings(detector="resurrection"), [])

    def test_same_medication_prescribed_again_fires(self):
        s1 = self.med("Simvastatin 20 mg", d(0))
        stop = self.event(s1, "discontinued", d(30))
        self.reason(s1, "stopped_because", d(30), category="adverse_effect", medication_event_id=stop.id, reason_text="myalgia")
        self.event(s1, "prescribed", d(90))
        self.assertEqual(len(self.findings(detector="resurrection")), 1)


class OrphanTests(VerBase):
    def test_kinds_are_distinct(self):
        m1 = self.med("Metformin 500 mg", d(0))                 # no reason at all
        m2 = self.med("Telmisartan 40 mg", d(0))
        c = self.condition("Gestational hypertension", status="resolved")
        self.reason(m2, "treats", d(0), condition_id=c.id)       # linked condition resolved
        m3 = self.med("Lisinopril 10 mg", d(0))
        self.reason(m3, "treats", d(0), reason_text="blood pressure", source="patient_reported", verification="unverified")
        m4 = self.med("Amlodipine 5 mg", d(0))
        self.reason(m4, "treats", NOW - timedelta(days=500), reason_text="hypertension")   # old reason
        kinds = {json.loads(f.evidence_json)["kind"]: f for f in self.findings(detector="orphan")}
        self.assertEqual(set(kinds), {"unknown_indication", "condition_resolved", "unverified_indication", "not_reviewed"})
        self.assertIn("does not mean the medicine is unnecessary", kinds["unknown_indication"].explanation)
        self.assertIn("does not by itself mean the medicine should stop", kinds["condition_resolved"].explanation)
        _ = (m1,)

    def test_verified_current_reason_and_inactive_meds_do_not_fire(self):
        m = self.med("Amlodipine 5 mg", d(0))
        c = self.condition("Hypertension")
        self.reason(m, "treats", NOW - timedelta(days=10), condition_id=c.id)
        self.med("Metformin 500 mg", d(0), status="discontinued")
        self.assertEqual(self.findings(detector="orphan"), [])


class FalseFailureTests(VerBase):
    def setup_escalation(self, missed, taken):
        m = self.med("Metformin 500 mg", d(0))
        t0 = d(100)
        for i in range(missed):
            self.event(m, "patient_reported_missed", t0 - timedelta(days=1 + i), by=self.pat1, source="patient_reported", verification="unverified")
        for i in range(taken):
            self.event(m, "patient_reported_taken", t0 - timedelta(days=1 + i, hours=3), by=self.pat1, source="patient_reported", verification="unverified")
        ch = self.event(m, "changed", t0)
        self.reason(m, "changed_because", t0, category="ineffective", medication_event_id=ch.id, reason_text="HbA1c above target")
        return m

    def test_missed_doses_before_escalation_give_context(self):
        self.setup_escalation(missed=9, taken=19)
        found = self.findings(detector="false_failure")
        self.assertEqual(len(found), 1)
        adh = json.loads(found[0].evidence_json)["adherence"]
        self.assertEqual((adh["reported_missed"], adh["reported_taken"]), (9, 19))
        self.assertIn("9 of 28", found[0].explanation)
        self.assertIn("not confirmed missed doses", found[0].explanation)

    def test_few_missed_or_no_reports_do_not_fire(self):
        self.setup_escalation(missed=1, taken=20)
        self.assertEqual(self.findings(detector="false_failure"), [])

    def test_no_reports_is_not_treated_as_missed(self):
        self.setup_escalation(missed=0, taken=0)
        self.assertEqual(self.findings(detector="false_failure"), [])


class FindingLifecycleTests(VerBase):
    def make_cascade(self, patient=None):
        p = patient or self.p1
        self.med("Amlodipine 5 mg", d(0), patient=p)
        self.symptom("swollen ankles", d(10), patient=p)
        f = self.med("Furosemide 40 mg", d(20), patient=p)
        self.db.commit()
        return f

    def test_reproducible_and_no_duplicates(self):
        self.make_cascade()
        first = [(f.fingerprint, f.evidence_json) for f in self.findings()]
        second = [(f.fingerprint, f.evidence_json) for f in self.findings()]
        self.assertEqual(first, second)
        self.assertEqual(len(self.db.scalars(select(VerFinding)).all()), len(first))

    def test_finding_goes_inactive_when_data_changes_and_review_survives(self):
        furo = self.make_cascade()
        f = [x for x in self.get(f"/patients/{self.p1.id}/ver", "clin.a").json()["findings"] if x["detector"] == "cascade"][0]
        r = self.post(f"/patients/{self.p1.id}/ver/findings/{f['id']}/acknowledge", "clin.a", {"note": "Reviewed"})
        self.assertEqual(r.json()["status"], "acknowledged")
        again = [x for x in self.get(f"/patients/{self.p1.id}/ver", "clin.a").json()["findings"] if x["id"] == f["id"]][0]
        self.assertEqual(again["status"], "acknowledged")
        ev = self.db.scalar(select(MedicationEvent).where(MedicationEvent.medication_id == furo.id))
        self.db.delete(ev)
        self.db.delete(self.db.get(Medication, furo.id))
        self.db.commit()
        data = self.get(f"/patients/{self.p1.id}/ver", "clin.a").json()
        self.assertNotIn(f["id"], [x["id"] for x in data["findings"]])
        gone = [x for x in data["inactive_findings"] if x["id"] == f["id"]][0]
        self.assertEqual(gone["status"], "acknowledged")

    def test_dismiss_needs_reason_and_is_audited(self):
        self.make_cascade()
        fid = [x for x in self.get(f"/patients/{self.p1.id}/ver", "clin.a").json()["findings"] if x["detector"] == "cascade"][0]["id"]
        self.assertEqual(self.post(f"/patients/{self.p1.id}/ver/findings/{fid}/dismiss", "clin.a", {}).status_code, 422)
        r = self.post(f"/patients/{self.p1.id}/ver/findings/{fid}/dismiss", "clin.a", {"note": "Swelling explained by injury"})
        self.assertEqual(r.json()["status"], "dismissed")
        acts = self.db.scalars(select(AuditEvent.action).where(AuditEvent.target_id == fid)).all()
        self.assertIn("ver.finding_dismissed", acts)

    def test_access_control_and_isolation(self):
        self.make_cascade()
        self.make_cascade(patient=self.p2)
        self.assertEqual(self.get(f"/patients/{self.p1.id}/ver", "clin.b").status_code, 404)   # no grant
        self.assertEqual(self.get(f"/patients/{self.p1.id}/ver", "pat.2").status_code, 404)
        mine = self.get(f"/patients/{self.p1.id}/ver", "pat.1").json()
        self.assertEqual([f["detector"] for f in mine["findings"]].count("cascade"), 1)
        p2_ids = {f["id"] for f in self.get(f"/patients/{self.p2.id}/ver", "clin.a").json()["findings"]}
        self.assertFalse(p2_ids & {f["id"] for f in mine["findings"]})
        self.assertIn("SYNTHETIC DATA — NOT CLINICALLY VALIDATED", mine["disclaimer"])
        fid_p2 = self.get(f"/patients/{self.p2.id}/ver", "clin.a").json()["findings"][0]["id"]
        self.assertEqual(self.post(f"/patients/{self.p1.id}/ver/findings/{fid_p2}/acknowledge", "clin.a", {}).status_code, 404)
        self.assertEqual(self.post(f"/patients/{self.p1.id}/ver/findings/{fid_p2}/acknowledge", "pat.1", {}).status_code, 403)


class ReasonApiTests(VerBase):
    def test_provenance_and_patient_limits(self):
        m = self.med("Amlodipine 5 mg", d(0))
        self.db.commit()
        url = f"/patients/{self.p1.id}/medications/{m.id}/reasons"
        r = self.post(url, "clin.a", {"relation": "treats", "reason_text": "Hypertension"}).json()
        self.assertEqual((r["source"], r["verification"], r["origin"]), ("clinician_entered", "verified", "recorded"))
        p = self.post(url, "pat.1", {"relation": "reason_unknown", "reason_text": "Not sure what this is for"}).json()
        self.assertEqual((p["source"], p["verification"]), ("patient_reported", "unverified"))
        self.assertEqual(self.post(url, "pat.1", {"relation": "treats", "reason_text": "x"}).status_code, 403)
        self.assertEqual(self.post(url, "clin.a", {"relation": "treats"}).status_code, 422)
        other = self.condition("Asthma", patient=self.p2)
        self.db.commit()
        self.assertEqual(self.post(url, "clin.a", {"relation": "treats", "condition_id": other.id}).status_code, 422)

    def test_ai_suggestions_never_drive_findings_until_confirmed(self):
        self.med("Amlodipine 5 mg", d(0))
        s = self.symptom("my feet look puffy", d(10))       # lexicon does not match "puffy"
        self.med("Furosemide 40 mg", d(20))
        self.assertEqual(self.findings(detector="cascade"), [])
        m = self.db.scalar(select(Medication).where(Medication.name == "Amlodipine 5 mg"))
        sug = self.reason(m, "triggered_by", d(11), observation_id=s.id, origin=ReasonOrigin.AI_SUGGESTED,
                          source="imported_document", verification="unverified")
        self.db.commit()
        self.assertEqual(len(self.findings(detector="cascade")), 0)  # still nothing: suggestions are ignored
        r = self.post(f"/patients/{self.p1.id}/ver/reasons/{sug.id}/confirm", "clin.a", {})
        self.assertEqual((r.json()["origin"], r.json()["verification"]), ("recorded", "verified"))
        self.assertEqual(self.post(f"/patients/{self.p1.id}/ver/reasons/{sug.id}/confirm", "pat.1", {}).status_code, 403)

    def test_suggest_without_nemotron_is_a_clear_503(self):
        o = self.symptom("my ankles have been swollen", d(10))
        self.db.commit()
        r = self.post(f"/patients/{self.p1.id}/ver/suggest", "pat.1", {"observation_id": o.id})
        self.assertEqual(r.status_code, 503)
        self.assertIn("do not depend on it", r.json()["error"]["message"])

    def test_suggest_with_stubbed_model_is_constrained_to_vocabulary(self):
        from unittest import mock
        self.med("Amlodipine 5 mg", d(0))
        o = self.symptom("my ankles have been swollen", d(10))
        self.db.commit()
        with mock.patch.object(service, "suggest_term", return_value="peripheral_oedema"):
            r = self.post(f"/patients/{self.p1.id}/ver/suggest", "pat.1", {"observation_id": o.id}).json()
        self.assertEqual(r["term"], "peripheral_oedema")
        self.assertEqual(r["suggested_links"][0]["origin"], "ai_suggested")
        self.assertIn("unconfirmed", r["status"])


class DraftReviewTests(VerBase):
    def test_draft_review_shows_resurrection_cascade_and_adherence(self):
        s1 = self.med("Simvastatin 20 mg", d(0), status="discontinued")
        stop = self.event(s1, "discontinued", d(60))
        self.reason(s1, "stopped_because", d(60), category="adverse_effect", medication_event_id=stop.id, reason_text="muscle pain")
        self.med("Amlodipine 5 mg", d(70))
        self.symptom("swollen ankles", d(90))
        met = self.med("Metformin 500 mg", d(0))
        for i in range(5):
            self.event(met, "patient_reported_missed", datetime.now(timezone.utc) - timedelta(days=i + 1),
                       by=self.pat1, source="patient_reported", verification="unverified")
        self.db.commit()
        url = f"/patients/{self.p1.id}/ver/review-draft"
        r1 = self.post(url, "clin.b", {"medication_name": "Zocor"})
        self.assertEqual(r1.status_code, 404)  # Hospital B has no access to this patient
        out = self.post(url, "clin.a", {"medication_name": "Zocor 20 mg"}).json()
        self.assertIn("resurrection", [n["detector"] for n in out["notes"]])
        out = self.post(url, "clin.a", {"medication_name": "Furosemide 40 mg"}).json()
        self.assertIn("cascade", [n["detector"] for n in out["notes"]])
        out = self.post(url, "clin.a", {"medication_name": "Metformin 1000 mg", "intent": "increase_dose", "for_medication_id": met.id}).json()
        ff = [n for n in out["notes"] if n["detector"] == "false_failure"][0]
        self.assertEqual(ff["adherence"]["reported_missed"], 5)
        self.assertEqual(self.post(url, "pat.1", {"medication_name": "x"}).status_code, 403)
        self.assertEqual(len(self.db.scalars(select(Medication)).all()), 3)  # nothing was prescribed


class QrAndRecordIntegrationTests(VerBase):
    def test_qr_page_shows_reasons_and_labelled_findings_but_not_ai_suggestions(self):
        a = self.med("Amlodipine 5 mg", d(0))
        c = self.condition("Hypertension (synthetic)")
        self.reason(a, "treats", d(0), condition_id=c.id)
        s = self.symptom("swollen ankles", d(10))
        self.med("Furosemide 40 mg", d(20))
        self.reason(a, "triggered_by", d(11), observation_id=s.id, origin=ReasonOrigin.AI_SUGGESTED,
                    source="imported_document", verification="unverified", reason_text="AI suggestion: SECRET-AI-TEXT")
        self.db.commit()
        url = self.post(f"/patients/{self.p1.id}/qr", "pat.1", {}).json()["url"].replace("http://127.0.0.1:8770", "")
        html = self.client.get(url).text  # no login
        self.assertIn("Vēr medication review (automated)", html)
        self.assertIn("SYNTHETIC DATA — NOT CLINICALLY VALIDATED", html)
        self.assertIn("Possible prescribing cascade", html)
        self.assertIn("automated review", html)
        self.assertIn("Hypertension (synthetic)", html)
        self.assertIn("No reason recorded for this medication.", html)  # furosemide
        self.assertNotIn("SECRET-AI-TEXT", html)
        rec = self.get(f"/patients/{self.p1.id}/full-record", "pat.1").json()
        amlo = [m for m in rec["medications"] if m["name"].startswith("Amlodipine")][0]
        self.assertEqual([r["relation"] for r in amlo["reasons"]], ["treats"])
