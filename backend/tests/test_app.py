"""Configuration, the production guard against dev accounts, and the seed script's guard."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from thodar import seed_dev
from thodar.config import load_settings
from thodar.main import create_app
from thodar.config import Settings
from thodar.models import Role, User
from thodar.security import hash_password


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        s = load_settings({})
        self.assertEqual((s.env, s.session_hours), ("development", 8.0))
        self.assertTrue(s.database_url.startswith("sqlite:///") and s.database_url.endswith("var/thodar.db"))

    def test_invalid_values_rejected(self):
        for env in ({"THODAR_ENV": "prod"}, {"THODAR_SESSION_HOURS": "0"},
                    {"THODAR_SESSION_HOURS": "48"}, {"THODAR_SESSION_HOURS": "x"}):
            with self.assertRaises(ValueError, msg=env):
                load_settings(env)


class DevAccountGuardTests(unittest.TestCase):
    def test_production_refuses_database_with_dev_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            url = f"sqlite:///{Path(tmp, 't.db').as_posix()}"
            app = create_app(Settings("test", url, 8))
            with app.state.sessionmaker() as db:
                db.add(User(login="dev", display_name="dev", role=Role.CLINICIAN,
                            password_hash=hash_password("x" * 12), is_dev_account=True))
                db.commit()
            app.state.engine.dispose()  # release the file so Windows can delete the folder
            with self.assertRaises(RuntimeError):
                create_app(Settings("production", url, 8))

    def test_seed_refuses_outside_development(self):
        with mock.patch.dict(os.environ, {"THODAR_ENV": "production"}):
            self.assertEqual(seed_dev.main(), 2)
