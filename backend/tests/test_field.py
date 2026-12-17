"""ASHA worker role, traceable referrals and the worklist."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from thodar.models import AccessGrant, AuditEvent, Hospital, Role, User
from thodar.security import hash_password

from .helpers import PASSWORD, WHEN, ApiTestCase


class FieldBase(ApiTestCase):
    def setUp(self):
        super().setUp()
        db = self.db
        self.h_sc = Hospital(name="Sub-centre")
        db.add(self.h_sc)
        db.flush()
        self.asha = User(login="asha.1", display_name="ASHA One", role=Role.COMMUNITY_HEALTH_WORKER,
                         password_hash=hash_password(PASSWORD), hospital_id=self.h_sc.id)
        db.add(self.asha)
        db.flush()
        # p1 shared with the sub-centre (as the patient's consent would record) and Hospital B
        for h in (self.h_sc, self.h_b):
            db.add(AccessGrant(patient_id=self.p1.id, relationship_type="treating_hospital", grantee_hospital_id=h.id,
                               basis="patient_consent", granted_by_user_id=self.pat1.id))
        db.commit()


class HealthWorkerRoleTests(FieldBase):
    def test_sees_only_shared_caseload(self):
        ids = [p["id"] for p in self.get("/patients", "asha.1").json()["items"]]
        self.assertEqual(ids, [self.p1.id])
        self.assertEqual(self.get(f"/patients/{self.p2.id}", "asha.1").status_code, 404)

    def test_records_community_visit_and_reported_data(self):
        enc = self.post(f"/patients/{self.p1.id}/encounters", "asha.1",
                        {"encounter_type": "community_visit", "status": "finished", "started_at": WHEN,
                         "reason": "Home visit: patient reports headache"})
        self.assertEqual(enc.status_code, 201, enc.text)
        self.assertEqual(enc.json()["hospital_id"], self.h_sc.id)
        o = self.post(f"/patients/{self.p1.id}/observations", "asha.1",
                      {"code": "symptom", "value_text": "Headache", "observed_at": WHEN, "encounter_id": enc.json()["id"]})
        self.assertEqual((o.json()["source"], o.json()["verification"]), ("health_worker_recorded", "unverified"))
        fu = self.post(f"/patients/{self.p1.id}/follow-ups", "asha.1", {"description": "Revisit in 3 days"})
        self.assertEqual(fu.status_code, 201)

    def test_cannot_diagnose_prescribe_or_write_clinical_notes(self):
        self.assertEqual(self.post(f"/patients/{self.p1.id}/conditions", "asha.1", {"name": "Pre-eclampsia"}).status_code, 403)
        self.assertEqual(self.post(f"/patients/{self.p1.id}/encounters", "asha.1",
                                   {"encounter_type": "outpatient", "started_at": WHEN}).status_code, 403)
        self.assertEqual(self.post(f"/patients/{self.p1.id}/encounters", "asha.1",
                                   {"encounter_type": "community_visit", "started_at": WHEN, "clinical_notes": "x"}).status_code, 403)
        m = self.post(f"/patients/{self.p1.id}/medications", "asha.1", {"name": "Iron tablets (as told by patient)"}).json()
        self.assertEqual((m["source"], m["verification"], m["events"]), ("health_worker_recorded", "unverified", []))

    def test_does_not_see_clinician_notes(self):
        self.make_encounter(self.p1.id)
        enc = self.get(f"/patients/{self.p1.id}/encounters", "asha.1").json()["items"][0]
        self.assertIsNone(enc["clinical_notes"])
        self.assertTrue(enc["clinical_notes_restricted"])


class ReferralTests(FieldBase):
    def refer(self):
        r = self.post(f"/patients/{self.p1.id}/referrals", "asha.1",
                      {"to_hospital_id": self.h_b.id, "reason": "Headache and swollen feet reported; PHC asked to see her"})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def patch(self, rid, login, body):
        return self.client.patch(f"/patients/{self.p1.id}/referrals/{rid}", headers=self.auth(login), json=body)

    def test_full_referral_journey_stays_traceable(self):
        ref = self.refer()
        self.assertEqual((ref["status"], ref["direction"], ref["to_hospital"]), ("sent", "outgoing", "Hospital B"))
        wl_b = self.get("/worklist", "clin.b").json()
        self.assertEqual([r["direction"] for r in wl_b["referrals"]], ["incoming"])
        self.assertEqual(self.patch(ref["id"], "asha.1", {"status": "received"}).status_code, 403)   # only receiver
        self.assertEqual(self.patch(ref["id"], "clin.b", {"status": "received"}).json()["status"], "received")
        self.assertEqual(self.patch(ref["id"], "clin.b", {"status": "seen"}).status_code, 422)       # outcome required
        seen = self.patch(ref["id"], "clin.b", {"status": "seen", "outcome_note": "Reviewed; follow-up at PHC in 1 week"}).json()
        self.assertEqual((seen["status"], seen["updated_by"]), ("seen", "clin.b"))
        wl_a = self.get("/worklist", "asha.1").json()
        self.assertEqual(wl_a["referrals"][0]["outcome_note"], "Reviewed; follow-up at PHC in 1 week")
        self.assertEqual(self.patch(ref["id"], "clin.b", {"status": "closed"}).status_code, 403)    # only referrer
        self.assertEqual(self.patch(ref["id"], "asha.1", {"status": "closed"}).json()["status"], "closed")
        self.assertEqual(self.get("/worklist", "asha.1").json()["referrals"], [])                   # closed leaves worklist
        listed = self.get(f"/patients/{self.p1.id}/referrals", "asha.1").json()["items"]
        self.assertEqual(listed[0]["status"], "closed")                                              # history kept
        acts = self.db.scalars(select(AuditEvent.action).where(AuditEvent.target_id == ref["id"])).all()
        self.assertEqual(acts.count("referral.update"), 3)

    def test_referral_validation_and_access(self):
        bad = self.post(f"/patients/{self.p1.id}/referrals", "asha.1", {"to_hospital_id": self.h_sc.id, "reason": "x"})
        self.assertEqual(bad.status_code, 422)  # cannot refer to own facility
        self.assertEqual(self.post(f"/patients/{self.p2.id}/referrals", "asha.1",
                                   {"to_hospital_id": self.h_b.id, "reason": "x"}).status_code, 404)
        self.assertEqual(self.post(f"/patients/{self.p1.id}/referrals", "pat.1",
                                   {"to_hospital_id": self.h_b.id, "reason": "x"}).status_code, 403)

    def test_referral_on_qr_page(self):
        self.refer()
        url = self.post(f"/patients/{self.p1.id}/qr", "pat.1", {}).json()["url"].replace("http://127.0.0.1:8770", "")
        html = self.client.get(url).text
        self.assertIn("Sub-centre → Hospital B", html)
        self.assertIn("Headache and swollen feet reported", html)


class WorklistTests(FieldBase):
    def test_worklist_groups_recorded_items_only(self):
        today = date.today()
        self.post(f"/patients/{self.p1.id}/follow-ups", "asha.1", {"description": "Overdue", "due_date": (today - timedelta(days=2)).isoformat()})
        self.post(f"/patients/{self.p1.id}/follow-ups", "asha.1", {"description": "Soon", "due_date": (today + timedelta(days=3)).isoformat()})
        self.post(f"/patients/{self.p1.id}/follow-ups", "asha.1", {"description": "Undated"})
        wl = self.get("/worklist", "asha.1").json()
        self.assertEqual([f["description"] for f in wl["overdue_follow_ups"]], ["Overdue"])
        self.assertEqual([f["description"] for f in wl["due_this_week"]], ["Soon"])
        self.assertEqual([f["description"] for f in wl["other_open_follow_ups"]], ["Undated"])
        self.assertEqual(wl["caseload_count"], 1)
        self.assertIn("does not assess medical urgency", wl["note"])
        self.assertEqual(self.get("/worklist", "pat.1").status_code, 403)


class FileDatabaseTests(ApiTestCase):
    """The in-memory test database keeps one connection open; a file database
    (as in real use) closes cursors on commit. List endpoints must read rows
    before committing their audit entry."""

    def test_referral_and_worklist_lists_on_a_file_database(self):
        import tempfile
        from pathlib import Path
        from fastapi.testclient import TestClient
        from thodar.config import Settings
        from thodar.main import create_app
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Settings("test", f"sqlite:///{Path(tmp, 'f.db').as_posix()}", 8))
            self.addCleanup(app.state.engine.dispose)
            c = TestClient(app)
            with app.state.sessionmaker() as db:
                h1, h2 = Hospital(name="SC"), Hospital(name="PHC")
                db.add_all([h1, h2])
                db.flush()
                from thodar.models import Patient
                p = Patient(given_name="F")
                db.add(p)
                db.flush()
                w = User(login="w", display_name="w", role=Role.COMMUNITY_HEALTH_WORKER, password_hash=hash_password(PASSWORD), hospital_id=h1.id)
                db.add(w)
                db.flush()
                db.add(AccessGrant(patient_id=p.id, relationship_type="treating_hospital", grantee_hospital_id=h1.id, basis="registration", granted_by_user_id=w.id))
                db.commit()
                pid, h2id = p.id, h2.id
            hdr = {"Authorization": "Bearer " + c.post("/auth/login", json={"login": "w", "password": PASSWORD}).json()["access_token"]}
            self.assertEqual(c.post(f"/patients/{pid}/referrals", headers=hdr, json={"to_hospital_id": h2id, "reason": "r"}).status_code, 201)
            r = c.get(f"/patients/{pid}/referrals", headers=hdr)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(len(r.json()["items"]), 1)
            self.assertEqual(c.get("/worklist", headers=hdr).status_code, 200)
            app.state.engine.dispose()
