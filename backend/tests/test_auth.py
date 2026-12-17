"""Authentication: login, logout, password storage, sessions, audit."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from thodar.db import utcnow
from thodar.models import AuditEvent, AuditOutcome, AuthSession, User
from thodar.security import hash_password, token_digest, verify_password

from .helpers import PASSWORD, ApiTestCase


class AuthTests(ApiTestCase):
    def test_login_success_returns_token_and_role(self):
        r = self.client.post("/auth/login", json={"login": "clin.a", "password": PASSWORD})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["role"], "clinician")
        self.assertGreater(len(body["access_token"]), 30)
        me = self.client.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
        self.assertEqual(me.json()["login"], "clin.a")
        self.assertNotIn("password_hash", me.json())

    def test_wrong_password_and_unknown_login_give_same_error(self):
        wrong = self.client.post("/auth/login", json={"login": "clin.a", "password": "nope-nope-nope"})
        unknown = self.client.post("/auth/login", json={"login": "nobody", "password": "nope-nope-nope"})
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(unknown.status_code, 401)
        self.assertEqual(wrong.json(), unknown.json())
        denied = self.db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.login",
                                                          AuditEvent.outcome == AuditOutcome.DENIED)).all()
        self.assertEqual(len(denied), 2)

    def test_missing_fields_rejected(self):
        r = self.client.post("/auth/login", json={"login": "clin.a"})
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["fields"][0]["location"], ["body", "password"])

    def test_passwords_not_stored_in_plaintext(self):
        for u in self.db.scalars(select(User)):
            self.assertNotIn(PASSWORD, u.password_hash)
            self.assertTrue(u.password_hash.startswith("scrypt$"))
        h1, h2 = hash_password("same-password-1"), hash_password("same-password-1")
        self.assertNotEqual(h1, h2)  # random salt
        self.assertTrue(verify_password("same-password-1", h1))
        self.assertFalse(verify_password("same-password-2", h1))
        self.assertFalse(verify_password("x", "garbage"))

    def test_only_token_hash_is_stored(self):
        token = self.auth("clin.a")["Authorization"].split()[1]
        stored = self.db.scalars(select(AuthSession.token_hash)).all()
        self.assertNotIn(token, stored)
        self.assertIn(token_digest(token), stored)

    def test_logout_revokes_session(self):
        headers = self.auth("clin.a")
        self.assertEqual(self.client.post("/auth/logout", headers=headers).status_code, 204)
        self.assertEqual(self.client.get("/auth/me", headers=headers).status_code, 401)

    def test_expired_session_rejected(self):
        headers = self.auth("clin.a")
        s = self.db.scalar(select(AuthSession))
        s.expires_at = utcnow() - timedelta(seconds=1)
        self.db.commit()
        self.assertEqual(self.client.get("/auth/me", headers=headers).status_code, 401)

    def test_disabled_account_cannot_log_in_or_use_session(self):
        headers = self.auth("clin.a")
        u = self.db.scalar(select(User).where(User.login == "clin.a"))
        u.status = "disabled"
        self.db.commit()
        self.assertEqual(self.client.get("/auth/me", headers=headers).status_code, 401)
        r = self.client.post("/auth/login", json={"login": "clin.a", "password": PASSWORD})
        self.assertEqual(r.status_code, 401)

    def test_garbage_token_rejected(self):
        r = self.client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.headers.get("www-authenticate"), "Bearer")


class AdminUserTests(ApiTestCase):
    def test_admin_creates_clinician_at_own_hospital(self):
        r = self.post("/admin/users", "admin.a", {"login": "clin.new", "display_name": "New",
                                                  "password": "long-enough-pw", "role": "clinician"})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["hospital_id"], self.h_a.id)
        self.assertNotIn("password", r.text)

    def test_admin_cannot_create_patient_accounts_or_short_passwords(self):
        r = self.post("/admin/users", "admin.a", {"login": "x.y", "display_name": "X",
                                                  "password": "long-enough-pw", "role": "patient"})
        self.assertEqual(r.status_code, 422)
        r = self.post("/admin/users", "admin.a", {"login": "x.z", "display_name": "X",
                                                  "password": "short", "role": "clinician"})
        self.assertEqual(r.status_code, 422)

    def test_duplicate_login_rejected(self):
        r = self.post("/admin/users", "admin.a", {"login": "clin.a", "display_name": "Dup",
                                                  "password": "long-enough-pw", "role": "clinician"})
        self.assertEqual(r.status_code, 409)

    def test_non_admin_cannot_manage_users(self):
        r = self.post("/admin/users", "clin.a", {"login": "q.q", "display_name": "Q",
                                                 "password": "long-enough-pw", "role": "clinician"})
        self.assertEqual(r.status_code, 403)
