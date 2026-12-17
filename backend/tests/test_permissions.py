"""Access control: nobody sees a record without a reason recorded in the database."""
from __future__ import annotations

from sqlalchemy import select

from thodar.models import AuditEvent, AuditOutcome

from .helpers import WHEN, ApiTestCase

RECORD_PATHS = ("", "/encounters", "/observations", "/medications", "/follow-ups")


class UnauthenticatedTests(ApiTestCase):
    def test_protected_endpoints_need_login(self):
        self.assertEqual(self.client.get("/patients").status_code, 401)
        for suffix in RECORD_PATHS:
            r = self.client.get(f"/patients/{self.p1.id}{suffix}")
            self.assertEqual(r.status_code, 401, suffix)
        r = self.client.post("/patients", json={"given_name": "X"})
        self.assertEqual(r.status_code, 401)

    def test_health_is_public(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")


class PatientIsolationTests(ApiTestCase):
    def test_patient_sees_only_own_record(self):
        listed = self.get("/patients", "pat.1").json()
        self.assertEqual([p["id"] for p in listed["items"]], [self.p1.id])
        self.assertEqual(self.get(f"/patients/{self.p1.id}", "pat.1").status_code, 200)

    def test_patient_cannot_access_another_patient(self):
        for suffix in RECORD_PATHS:
            r = self.get(f"/patients/{self.p2.id}{suffix}", "pat.1")
            self.assertEqual(r.status_code, 404, suffix)

    def test_denied_access_is_audited(self):
        self.get(f"/patients/{self.p2.id}", "pat.1")
        denied = self.db.scalars(select(AuditEvent).where(AuditEvent.outcome == AuditOutcome.DENIED,
                                                          AuditEvent.patient_id == self.p2.id)).all()
        self.assertEqual(len(denied), 1)
        self.assertEqual(denied[0].actor_user_id, self.pat1.id)

    def test_patient_cannot_create_encounters_or_follow_ups(self):
        r = self.post(f"/patients/{self.p1.id}/encounters", "pat.1",
                      {"encounter_type": "outpatient", "started_at": WHEN})
        self.assertEqual(r.status_code, 403)
        r = self.post(f"/patients/{self.p1.id}/follow-ups", "pat.1", {"description": "x"})
        self.assertEqual(r.status_code, 403)

    def test_patient_cannot_register_patients(self):
        self.assertEqual(self.post("/patients", "pat.1", {"given_name": "X"}).status_code, 403)


class ClinicianScopeTests(ApiTestCase):
    def test_clinician_without_grant_cannot_access(self):
        self.assertEqual(self.get("/patients", "clin.b").json()["count"], 0)
        for suffix in RECORD_PATHS:
            self.assertEqual(self.get(f"/patients/{self.p1.id}{suffix}", "clin.b").status_code, 404, suffix)

    def test_registering_hospital_clinician_has_access(self):
        self.assertEqual(self.get("/patients", "clin.a").json()["count"], 2)

    def test_patient_consent_gives_and_revocation_removes_hospital_access(self):
        r = self.post(f"/patients/{self.p1.id}/access-grants", "pat.1",
                      {"relationship_type": "treating_hospital", "hospital_id": self.h_b.id})
        self.assertEqual(r.status_code, 201, r.text)
        grant_id = r.json()["id"]
        self.assertEqual(self.get(f"/patients/{self.p1.id}", "clin.b").status_code, 200)
        self.assertEqual(self.get(f"/patients/{self.p2.id}", "clin.b").status_code, 404)  # only the shared one
        r = self.post(f"/patients/{self.p1.id}/access-grants/{grant_id}/revoke", "pat.1", {})
        self.assertEqual(r.json()["status"], "revoked")
        self.assertEqual(self.get(f"/patients/{self.p1.id}", "clin.b").status_code, 404)

    def test_expired_grant_gives_no_access(self):
        r = self.post(f"/patients/{self.p1.id}/access-grants", "pat.1",
                      {"relationship_type": "treating_hospital", "hospital_id": self.h_b.id,
                       "expires_at": "2000-01-01T00:00:00Z"})
        self.assertEqual(r.status_code, 422)  # cannot create an already-expired grant
        self.assertEqual(self.get(f"/patients/{self.p1.id}", "clin.b").status_code, 404)

    def test_hospital_admin_has_no_clinical_access(self):
        self.assertEqual(self.get("/patients", "admin.a").json()["count"], 0)
        self.assertEqual(self.get(f"/patients/{self.p1.id}", "admin.a").status_code, 404)

    def test_clinician_cannot_add_data_to_other_hospitals_encounter(self):
        enc = self.make_encounter(self.p1.id, "clin.a")
        self.post(f"/patients/{self.p1.id}/access-grants", "pat.1",
                  {"relationship_type": "treating_hospital", "hospital_id": self.h_b.id})
        r = self.post(f"/patients/{self.p1.id}/observations", "clin.b",
                      {"code": "heart_rate", "value_number": 70, "unit": "bpm", "observed_at": WHEN,
                       "encounter_id": enc["id"]})
        self.assertEqual(r.status_code, 403)

    def test_only_patient_manages_sharing(self):
        for login in ("clin.a", "carer.1"):
            r = self.post(f"/patients/{self.p1.id}/access-grants", login,
                          {"relationship_type": "treating_hospital", "hospital_id": self.h_b.id})
            self.assertIn(r.status_code, (403, 404), login)


class CaregiverTests(ApiTestCase):
    def grant_carer(self):
        r = self.post(f"/patients/{self.p1.id}/access-grants", "pat.1",
                      {"relationship_type": "caregiver", "caregiver_login": "carer.1"})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def test_caregiver_needs_authorisation(self):
        self.assertEqual(self.get(f"/patients/{self.p1.id}", "carer.1").status_code, 404)
        self.assertEqual(self.get("/patients", "carer.1").json()["count"], 0)

    def test_authorised_caregiver_sees_only_that_patient(self):
        self.grant_carer()
        self.assertEqual(self.get(f"/patients/{self.p1.id}", "carer.1").status_code, 200)
        self.assertEqual(self.get(f"/patients/{self.p2.id}", "carer.1").status_code, 404)

    def test_caregiver_does_not_see_internal_clinical_notes(self):
        self.make_encounter(self.p1.id)
        self.grant_carer()
        enc = self.get(f"/patients/{self.p1.id}/encounters", "carer.1").json()["items"][0]
        self.assertIsNone(enc["clinical_notes"])
        self.assertTrue(enc["clinical_notes_restricted"])
        self.assertEqual(enc["reason"], "Review")
        clin = self.get(f"/patients/{self.p1.id}/encounters", "clin.a").json()["items"][0]
        self.assertEqual(clin["clinical_notes"], "Internal note")

    def test_caregiver_grant_requires_caregiver_account(self):
        r = self.post(f"/patients/{self.p1.id}/access-grants", "pat.1",
                      {"relationship_type": "caregiver", "caregiver_login": "clin.b"})
        self.assertEqual(r.status_code, 422)

    def test_access_log_visible_to_patient_only(self):
        self.grant_carer()
        self.get(f"/patients/{self.p1.id}", "carer.1")
        log = self.get(f"/patients/{self.p1.id}/access-log", "pat.1").json()["items"]
        self.assertIn(("patient.view", "caregiver"), [(e["action"], e["actor_role"]) for e in log])
        self.assertEqual(self.get(f"/patients/{self.p1.id}/access-log", "carer.1").status_code, 403)
