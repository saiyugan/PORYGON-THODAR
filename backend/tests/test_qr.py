"""QR full-record link: management, public page contents, revocation, isolation."""
from __future__ import annotations

import base64
import tempfile
from datetime import timedelta

from sqlalchemy import select

from thodar.config import Settings
from thodar.main import create_app
from thodar.models import AuditEvent

from .helpers import WHEN, ApiTestCase
from .test_reports import T0, WearableBase

PDF = b"%PDF-1.4 synthetic test document"


class QrTests(WearableBase):
    def setUp(self):
        super().setUp()
        self._docs = tempfile.TemporaryDirectory()
        self.addCleanup(self._docs.cleanup)
        # documents go to a temp dir, never backend/var
        self.app.state.settings = Settings("test", "sqlite://", 8, documents_dir=self._docs.name)

    def full_record_fixture(self):
        enc = self.make_encounter(self.p1.id)
        self.post(f"/patients/{self.p1.id}/allergies", "clin.a", {"substance": "Penicillin", "reaction": "Rash", "severity": "severe"})
        self.post(f"/patients/{self.p1.id}/conditions", "clin.a", {"name": "Hypertension", "status": "active"})
        self.post(f"/patients/{self.p1.id}/conditions", "pat.1", {"name": "Migraine (self-reported)"})
        m = self.post(f"/patients/{self.p1.id}/medications", "clin.a", {"name": "Testamine", "dose": "5 mg", "status": "active"}).json()
        self.post(f"/patients/{self.p1.id}/medications/{m['id']}/events", "pat.1", {"event_type": "patient_reported_taken", "occurred_at": WHEN})
        self.post(f"/patients/{self.p1.id}/follow-ups", "clin.a", {"description": "Repeat BP", "encounter_id": enc["id"], "due_date": "2000-01-01"})
        self.post(f"/patients/{self.p1.id}/observations", "pat.1", {"code": "symptom", "value_text": "Headache", "observed_at": WHEN})
        doc = self.post(f"/patients/{self.p1.id}/documents", "clin.a", {"title": "Lipid panel", "category": "lab_report",
                                                                      "content_type": "application/pdf",
                                                                      "content_base64": base64.b64encode(PDF).decode()})
        self.assertEqual(doc.status_code, 201, doc.text)
        self.register()
        self.run_reports(T0 + timedelta(hours=2, minutes=5))
        return doc.json()

    def make_qr(self):
        r = self.post(f"/patients/{self.p1.id}/qr", "pat.1", {})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def test_patient_creates_qr_with_opaque_link_and_svg(self):
        q = self.make_qr()
        self.assertTrue(q["url"].startswith("http://127.0.0.1:8770/r/"))
        token = q["url"].rsplit("/", 1)[1]
        self.assertGreaterEqual(len(token), 40)
        self.assertNotIn(self.p1.id, q["url"])
        self.assertTrue(q["svg"].lstrip().startswith("<svg"))
        self.assertIn("without signing in", q["warning"])
        self.assertEqual(self.get(f"/patients/{self.p1.id}/qr", "pat.1").json()["url"], q["url"])

    def test_only_the_patient_manages_the_qr(self):
        for login in ("clin.a", "carer.1", "pat.2"):
            self.assertIn(self.post(f"/patients/{self.p1.id}/qr", login, {}).status_code, (403, 404), login)

    def test_public_page_needs_no_login_and_shows_the_complete_record(self):
        doc = self.full_record_fixture()
        q = self.make_qr()
        path = q["url"].replace("http://127.0.0.1:8770", "")
        r = self.client.get(path)  # no Authorization header at all
        self.assertEqual(r.status_code, 200)
        html = r.text
        for expected in ("Pat One", "Penicillin", "Rash", "Hypertension", "Migraine (self-reported)", "Testamine",
                         "Reported taken (unverified)", "Prescribed (not proof of intake)", "Repeat BP", "overdue",
                         "Hospital A", "Headache", "Lipid panel", "Hourly health reports", "THD-001", "no data"):
            self.assertIn(expected, html, expected)
        self.assertNotIn("Internal note", html)  # clinician-only notes stay out
        self.assertIn("clinician-only notes exist", html)
        self.assertEqual(r.headers["cache-control"], "no-store")
        self.assertIn("noindex", r.headers["x-robots-tag"])
        # document link works and returns the right bytes
        d = self.client.get(f"{path}/documents/{doc['id']}")
        self.assertEqual((d.status_code, d.content, d.headers["content-type"]), (200, PDF, "application/pdf"))
        # report links work
        rid = self.get(f"/patients/{self.p1.id}/hourly-reports", "pat.1").json()["items"][0]["id"]
        self.assertIn(f"{path}/reports/{rid}", html)
        rep = self.client.get(f"{path}/reports/{rid}")
        self.assertEqual(rep.status_code, 200)
        self.assertIn("No wearable readings were received in this hour", rep.text)

    def test_visits_are_in_the_patients_access_history(self):
        q = self.make_qr()
        self.client.get(q["url"].replace("http://127.0.0.1:8770", ""))
        roles = [e["actor_role"] for e in self.get(f"/patients/{self.p1.id}/access-log", "pat.1").json()["items"]]
        self.assertIn("qr_link", roles)

    def test_regeneration_invalidates_the_old_link_and_revocation_disables_it(self):
        old = self.make_qr()["url"].replace("http://127.0.0.1:8770", "")
        new = self.make_qr()["url"].replace("http://127.0.0.1:8770", "")
        self.assertNotEqual(old, new)
        self.assertEqual(self.client.get(old).status_code, 404)
        self.assertNotIn("Pat One", self.client.get(old).text)
        self.assertEqual(self.client.get(new).status_code, 200)
        self.assertEqual(self.client.post(f"/patients/{self.p1.id}/qr/revoke", headers=self.auth("pat.1")).status_code, 204)
        self.assertEqual(self.client.get(new).status_code, 404)
        self.assertEqual(self.get(f"/patients/{self.p1.id}/qr", "pat.1").status_code, 404)

    def test_invalid_tokens_and_cross_patient_ids_reveal_nothing(self):
        self.assertEqual(self.client.get("/r/" + "x" * 43).status_code, 404)
        self.assertEqual(self.client.get("/r/short").status_code, 404)
        doc = self.full_record_fixture()
        q2 = self.post(f"/patients/{self.p2.id}/qr", "pat.2", {}).json()["url"].replace("http://127.0.0.1:8770", "")
        page = self.client.get(q2).text
        self.assertIn("Pat Two", page)
        self.assertNotIn("Penicillin", page)
        self.assertEqual(self.client.get(f"{q2}/documents/{doc['id']}").status_code, 404)  # p1's document via p2's link
        rid = self.get(f"/patients/{self.p1.id}/hourly-reports", "pat.1").json()["items"][0]["id"]
        self.assertEqual(self.client.get(f"{q2}/reports/{rid}").status_code, 404)

    def test_empty_record_shows_unavailable_information_honestly(self):
        q = self.post(f"/patients/{self.p2.id}/qr", "pat.2", {}).json()["url"].replace("http://127.0.0.1:8770", "")
        html = self.client.get(q).text
        self.assertIn("No allergies recorded. This does not mean the patient has none.", html)
        self.assertIn("No wearable registered.", html)
        self.assertIn("No hourly reports yet", html)


class DocumentAndHistoryTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self._docs = tempfile.TemporaryDirectory()
        self.addCleanup(self._docs.cleanup)
        self.app.state.settings = Settings("test", "sqlite://", 8, documents_dir=self._docs.name)

    def test_provenance_for_conditions_allergies_documents(self):
        a = self.post(f"/patients/{self.p1.id}/allergies", "pat.1", {"substance": "Peanuts"}).json()
        self.assertEqual((a["source"], a["verification"]), ("patient_reported", "unverified"))
        c = self.post(f"/patients/{self.p1.id}/conditions", "clin.a", {"name": "Asthma"}).json()
        self.assertEqual((c["source"], c["verification"]), ("clinician_entered", "verified"))
        bad = self.post(f"/patients/{self.p1.id}/documents", "pat.1", {"title": "x", "category": "other",
                                                                   "content_type": "text/html", "content_base64": "aGVsbG8="})
        self.assertEqual(bad.status_code, 422)  # only pdf/png/jpeg/text accepted
        self.assertEqual(self.post(f"/patients/{self.p1.id}/allergies", "clin.b", {"substance": "x"}).status_code, 404)

    def test_patient_full_record_endpoint_matches_qr_builder(self):
        self.post(f"/patients/{self.p1.id}/allergies", "clin.a", {"substance": "Latex"})
        r = self.get(f"/patients/{self.p1.id}/full-record", "pat.1").json()
        self.assertEqual(r["allergies"][0]["substance"], "Latex")
        self.assertEqual(self.get(f"/patients/{self.p1.id}/full-record", "clin.a").status_code, 403)
        actions = self.db.scalars(select(AuditEvent.action).where(AuditEvent.patient_id == self.p1.id)).all()
        self.assertIn("full_record.view", actions)

    def test_migration_adds_columns_to_old_database(self):
        import sqlite3
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp, "old.db")
            c = sqlite3.connect(p)
            c.execute("create table patients (id varchar(36) primary key, given_name varchar(100))")
            c.execute("create table observations (id varchar(36) primary key, patient_id varchar(36))")
            c.execute("insert into patients values ('p1','Old')")
            c.commit()
            c.close()
            app = create_app(Settings("test", f"sqlite:///{p.as_posix()}", 8))
            app.state.engine.dispose()
            c = sqlite3.connect(p)
            self.assertEqual(c.execute("select given_name, utc_offset_minutes from patients").fetchall(), [("Old", 330)])
            self.assertIn("ingest_key", [r[1] for r in c.execute("pragma table_info(observations)")])
            c.close()
