"""Patients, encounters, observations, medications and follow-ups:
relationships, provenance rules, validation and history endpoints."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from thodar.models import AuditEvent, Encounter, Observation, Patient, User

from .helpers import WHEN, ApiTestCase


class PatientRecordTests(ApiTestCase):
    def test_create_and_retrieve_patient(self):
        r = self.post("/patients", "clin.a", {"given_name": "New", "family_name": "Person",
                                              "date_of_birth": "1990-01-02", "sex": "female"})
        self.assertEqual(r.status_code, 201, r.text)
        pid = r.json()["id"]
        self.assertTrue(r.json()["is_synthetic"])
        got = self.get(f"/patients/{pid}", "clin.a").json()
        self.assertEqual((got["given_name"], got["date_of_birth"]), ("New", "1990-01-02"))
        actions = self.db.scalars(select(AuditEvent.action).where(AuditEvent.patient_id == pid)).all()
        self.assertIn("patient.create", actions)
        self.assertIn("patient.view", actions)

    def test_new_patient_visible_to_registering_hospital_only(self):
        pid = self.post("/patients", "clin.b", {"given_name": "Bee"}).json()["id"]
        self.assertEqual(self.get(f"/patients/{pid}", "clin.b").status_code, 200)
        self.assertEqual(self.get(f"/patients/{pid}", "clin.a").status_code, 404)

    def test_invalid_patient_input_rejected(self):
        for body in ({}, {"given_name": ""}, {"given_name": "X", "sex": "robot"},
                     {"given_name": "X", "date_of_birth": (date.today() + timedelta(days=1)).isoformat()},
                     {"given_name": "X", "is_synthetic": False}):
            self.assertEqual(self.post("/patients", "clin.a", body).status_code, 422, body)

    def test_clinician_without_hospital_cannot_register_patients(self):
        u = self.db.get(User, self.clin_a.id)
        u.hospital_id = None
        self.db.commit()
        self.assertEqual(self.post("/patients", "clin.a", {"given_name": "Orphan"}).status_code, 403)
        self.assertIsNone(self.db.scalar(select(Patient.id).where(Patient.given_name == "Orphan")))

    def test_unknown_patient_is_404(self):
        self.assertEqual(self.get("/patients/does-not-exist", "clin.a").status_code, 404)


class EncounterTests(ApiTestCase):
    def test_encounter_linked_to_patient_and_server_sets_hospital_and_clinician(self):
        enc = self.make_encounter(self.p1.id)
        self.assertEqual(enc["hospital_id"], self.h_a.id)
        self.assertEqual(enc["hospital_name"], "Hospital A")
        self.assertEqual(enc["responsible_user_id"], self.clin_a.id)
        row = self.db.get(Encounter, enc["id"])
        self.assertEqual(row.patient_id, self.p1.id)
        self.assertEqual(row.started_at, self.utc(WHEN))

    def test_encounter_history_is_per_patient_newest_first(self):
        self.make_encounter(self.p1.id)
        self.post(f"/patients/{self.p1.id}/encounters", "clin.a",
                  {"encounter_type": "inpatient", "started_at": "2026-12-05T09:00:00Z"})
        self.make_encounter(self.p2.id)
        items = self.get(f"/patients/{self.p1.id}/encounters", "clin.a").json()["items"]
        self.assertEqual([e["encounter_type"] for e in items], ["inpatient", "outpatient"])
        self.assertTrue(all(e["patient_id"] == self.p1.id for e in items))

    def test_encounter_validation(self):
        bad = ({"encounter_type": "outpatient"},                                       # no start
               {"encounter_type": "spa_day", "started_at": WHEN},                     # bad type
               {"encounter_type": "outpatient", "started_at": "2026-12-01T10:00:00"},  # naive time
               {"encounter_type": "outpatient", "started_at": WHEN, "ended_at": "2026-11-01T00:00:00Z"},
               {"encounter_type": "outpatient", "started_at": WHEN, "hospital_id": "x"})  # server-set
        for body in bad:
            r = self.post(f"/patients/{self.p1.id}/encounters", "clin.a", body)
            self.assertEqual(r.status_code, 422, body)


class ObservationTests(ApiTestCase):
    def obs(self, login, **extra):
        body = {"code": "heart_rate", "value_number": 72, "unit": "bpm", "observed_at": WHEN, **extra}
        return self.post(f"/patients/{self.p1.id}/observations", login, body)

    def test_clinician_observation_linked_and_verified(self):
        enc = self.make_encounter(self.p1.id)
        r = self.obs("clin.a", encounter_id=enc["id"])
        self.assertEqual(r.status_code, 201, r.text)
        o = r.json()
        self.assertEqual((o["source"], o["verification"], o["encounter_id"]),
                         ("clinician_entered", "verified", enc["id"]))
        self.assertEqual(self.db.get(Observation, o["id"]).patient_id, self.p1.id)

    def test_simulated_source_is_kept_and_unverified(self):
        o = self.obs("clin.a", source="simulated").json()
        self.assertEqual((o["source"], o["verification"]), ("simulated", "unverified"))

    def test_patient_report_forced_to_patient_reported_unverified(self):
        o = self.post(f"/patients/{self.p1.id}/observations", "pat.1",
                      {"code": "symptom", "value_text": "Headache since morning", "observed_at": WHEN}).json()
        self.assertEqual((o["source"], o["verification"]), ("patient_reported", "unverified"))
        r = self.obs("pat.1", source="clinician_entered")
        self.assertEqual(r.status_code, 422)

    def test_clinician_cannot_claim_patient_reported(self):
        self.assertEqual(self.obs("clin.a", source="patient_reported").status_code, 422)

    def test_value_and_unit_validation(self):
        cases = ({"unit": "kg"}, {"value_number": None}, {"code": "made_up"},
                 {"code": "symptom"}, {"value_number": "NaN"})
        for extra in cases:
            self.assertEqual(self.obs("clin.a", **extra).status_code, 422, extra)

    def test_encounter_must_belong_to_same_patient(self):
        other = self.make_encounter(self.p2.id)
        self.assertEqual(self.obs("clin.a", encounter_id=other["id"]).status_code, 422)

    def test_history_filters_by_code_and_patient(self):
        self.obs("clin.a")
        self.obs("clin.a", code="spo2", value_number=97, unit="%")
        self.post(f"/patients/{self.p2.id}/observations", "clin.a",
                  {"code": "heart_rate", "value_number": 90, "unit": "bpm", "observed_at": WHEN})
        all_p1 = self.get(f"/patients/{self.p1.id}/observations", "clin.a").json()
        self.assertEqual(all_p1["count"], 2)
        hr = self.get(f"/patients/{self.p1.id}/observations?code=heart_rate", "clin.a").json()
        self.assertEqual([o["value_number"] for o in hr["items"]], [72])


class MedicationTests(ApiTestCase):
    def prescribe(self, **extra):
        body = {"name": "Testamine", "dose": "5 mg", "frequency": "once daily", "status": "active", **extra}
        r = self.post(f"/patients/{self.p1.id}/medications", "clin.a", body)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_prescription_records_prescriber_and_prescribed_event(self):
        enc = self.make_encounter(self.p1.id)
        m = self.prescribe(prescribing_encounter_id=enc["id"])
        self.assertEqual((m["prescriber_user_id"], m["hospital_id"]), (self.clin_a.id, self.h_a.id))
        self.assertEqual([e["event_type"] for e in m["events"]], ["prescribed"])

    def test_prescription_is_not_intake_and_reports_stay_unverified(self):
        m = self.prescribe()
        self.assertNotIn("patient_reported_taken", [e["event_type"] for e in m["events"]])
        r = self.post(f"/patients/{self.p1.id}/medications/{m['id']}/events", "pat.1",
                      {"event_type": "patient_reported_taken", "occurred_at": WHEN})
        self.assertEqual(r.status_code, 201, r.text)
        # events are ordered by occurred_at, so look the report up by type
        ev = next(e for e in r.json()["events"] if e["event_type"] == "patient_reported_taken")
        self.assertEqual((ev["event_type"], ev["source"], ev["verification"]),
                         ("patient_reported_taken", "patient_reported", "unverified"))

    def test_role_specific_event_types(self):
        m = self.prescribe()
        url = f"/patients/{self.p1.id}/medications/{m['id']}/events"
        self.assertEqual(self.post(url, "pat.1", {"event_type": "administered", "occurred_at": WHEN}).status_code, 403)
        self.assertEqual(self.post(url, "clin.a", {"event_type": "patient_reported_missed",
                                                   "occurred_at": WHEN}).status_code, 422)
        r = self.post(url, "clin.a", {"event_type": "administered", "occurred_at": WHEN})
        given = next(e for e in r.json()["events"] if e["event_type"] == "administered")
        self.assertEqual(given["verification"], "verified")

    def test_discontinuation_updates_status(self):
        m = self.prescribe()
        r = self.post(f"/patients/{self.p1.id}/medications/{m['id']}/events", "clin.a",
                      {"event_type": "discontinued", "occurred_at": WHEN})
        self.assertEqual(r.json()["status"], "discontinued")
        self.assertEqual(r.json()["end_date"], "2026-12-01")

    def test_patient_reported_medication_is_unverified_without_prescribed_event(self):
        r = self.post(f"/patients/{self.p1.id}/medications", "pat.1",
                      {"name": "Village clinic tablet", "prescriber_name_text": "Dr at PHC"})
        self.assertEqual(r.status_code, 201, r.text)
        m = r.json()
        self.assertEqual((m["source"], m["verification"], m["events"]), ("patient_reported", "unverified", []))
        self.assertIsNone(m["prescriber_user_id"])

    def test_medication_validation_and_ownership(self):
        r = self.post(f"/patients/{self.p1.id}/medications", "clin.a",
                      {"name": "X", "start_date": "2026-12-10", "end_date": "2026-12-01"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.post(f"/patients/{self.p1.id}/medications", "clin.a", {}).status_code, 422)
        m = self.prescribe()
        r = self.post(f"/patients/{self.p2.id}/medications/{m['id']}/events", "clin.a",
                      {"event_type": "administered", "occurred_at": WHEN})
        self.assertEqual(r.status_code, 404)

    def test_history_returns_only_this_patients_medications(self):
        self.prescribe()
        self.post(f"/patients/{self.p2.id}/medications", "clin.a", {"name": "Other"})
        items = self.get(f"/patients/{self.p1.id}/medications", "pat.1").json()["items"]
        self.assertEqual([m["name"] for m in items], ["Testamine"])


class FollowUpTests(ApiTestCase):
    def test_follow_up_created_listed_and_overdue_computed(self):
        enc = self.make_encounter(self.p1.id)
        past = (date.today() - timedelta(days=3)).isoformat()
        r = self.post(f"/patients/{self.p1.id}/follow-ups", "clin.a",
                      {"description": "Repeat BP", "encounter_id": enc["id"], "due_date": past})
        self.assertEqual(r.status_code, 201, r.text)
        f = r.json()
        self.assertEqual((f["status"], f["is_overdue"], f["responsible_hospital_id"]),
                         ("requested", True, self.h_a.id))
        items = self.get(f"/patients/{self.p1.id}/follow-ups", "pat.1").json()["items"]
        self.assertEqual([x["id"] for x in items], [f["id"]])

    def test_resolution_and_audit(self):
        f = self.post(f"/patients/{self.p1.id}/follow-ups", "clin.a",
                      {"description": "Repeat BP", "due_date": "2000-01-01"}).json()
        r = self.client.patch(f"/patients/{self.p1.id}/follow-ups/{f['id']}", headers=self.auth("clin.a"),
                              json={"status": "completed", "resolution_note": "Rechecked"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["is_overdue"], r.json()["resolution_note"]), (False, "Rechecked"))
        self.assertIsNotNone(r.json()["resolved_at"])
        self.assertIn("follow_up.update",
                      self.db.scalars(select(AuditEvent.action).where(AuditEvent.target_id == f["id"])).all())

    def test_follow_up_validation(self):
        url = f"/patients/{self.p1.id}/follow-ups"
        self.assertEqual(self.post(url, "clin.a", {}).status_code, 422)
        self.assertEqual(self.post(url, "clin.a", {"description": "x", "status": "maybe"}).status_code, 422)
        r = self.client.patch(f"{url}/nope", headers=self.auth("clin.a"), json={"status": "completed"})
        self.assertEqual(r.status_code, 404)
