"""Shared test fixture: an app on a fresh in-memory database with two
hospitals, users of every role and two patients. All data is synthetic."""
from __future__ import annotations

import unittest
import warnings
from datetime import datetime, timezone

warnings.filterwarnings("ignore", message=".*httpx2.*")
from fastapi.testclient import TestClient  # noqa: E402

from thodar.config import Settings  # noqa: E402
from thodar.main import create_app  # noqa: E402
from thodar.models import (AccessGrant, GrantBasis, GrantRelationship, Hospital, Patient, Role,  # noqa: E402
                           User)
from thodar.security import hash_password  # noqa: E402

PASSWORD = "test-password-123"
WHEN = "2026-12-01T10:00:00+05:30"


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(Settings(env="test", database_url="sqlite://", session_hours=8))
        self.client = TestClient(self.app)
        self.db = self.app.state.sessionmaker()
        self.addCleanup(self.db.close)
        db = self.db
        self.h_a, self.h_b = Hospital(name="Hospital A"), Hospital(name="Hospital B")
        self.p1, self.p2 = Patient(given_name="Pat", family_name="One"), Patient(given_name="Pat", family_name="Two")
        db.add_all([self.h_a, self.h_b, self.p1, self.p2])
        db.flush()
        pw = hash_password(PASSWORD)

        def user(login, role, hospital=None, patient=None):
            u = User(login=login, display_name=login, role=role, password_hash=pw,
                     hospital_id=hospital.id if hospital else None, patient_id=patient.id if patient else None)
            db.add(u)
            db.flush()
            return u

        self.clin_a = user("clin.a", Role.CLINICIAN, self.h_a)
        self.clin_b = user("clin.b", Role.CLINICIAN, self.h_b)
        self.admin_a = user("admin.a", Role.HOSPITAL_ADMIN, self.h_a)
        self.pat1 = user("pat.1", Role.PATIENT, patient=self.p1)
        self.pat2 = user("pat.2", Role.PATIENT, patient=self.p2)
        self.carer = user("carer.1", Role.CAREGIVER)
        for p in (self.p1, self.p2):  # both registered at Hospital A
            db.add(AccessGrant(patient_id=p.id, relationship_type=GrantRelationship.TREATING_HOSPITAL,
                               grantee_hospital_id=self.h_a.id, basis=GrantBasis.REGISTRATION,
                               granted_by_user_id=self.clin_a.id))
        db.commit()
        self._tokens: dict[str, str] = {}

    def auth(self, login: str) -> dict:
        if login not in self._tokens:
            r = self.client.post("/auth/login", json={"login": login, "password": PASSWORD})
            self.assertEqual(r.status_code, 200, r.text)
            self._tokens[login] = r.json()["access_token"]
        return {"Authorization": f"Bearer {self._tokens[login]}"}

    def get(self, path, login):
        return self.client.get(path, headers=self.auth(login))

    def post(self, path, login, body):
        return self.client.post(path, headers=self.auth(login), json=body)

    def make_encounter(self, patient_id, login="clin.a"):
        r = self.post(f"/patients/{patient_id}/encounters", login,
                      {"encounter_type": "outpatient", "started_at": WHEN, "reason": "Review",
                       "clinical_notes": "Internal note"})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    @staticmethod
    def utc(s: str) -> datetime:
        return datetime.fromisoformat(s).astimezone(timezone.utc)
