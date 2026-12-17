"""Runtime settings, read from THODAR_* environment variables.

THODAR_ENV            development (default) | test | production
THODAR_DB_URL         SQLAlchemy URL; default: SQLite file backend/var/thodar.db
THODAR_SESSION_HOURS  login session lifetime in hours, 0 < h <= 24 (default 8)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
VAR_DIR = BACKEND_DIR / "var"
ENVIRONMENTS = ("development", "test", "production")


@dataclass(frozen=True)
class Settings:
    env: str
    database_url: str
    session_hours: float


def load_settings(environ: dict | None = None) -> Settings:
    env = os.environ if environ is None else environ
    mode = env.get("THODAR_ENV", "development")
    if mode not in ENVIRONMENTS:
        raise ValueError(f"THODAR_ENV must be one of {', '.join(ENVIRONMENTS)} (got {mode!r}).")
    url = env.get("THODAR_DB_URL") or f"sqlite:///{(VAR_DIR / 'thodar.db').as_posix()}"
    try:
        hours = float(env.get("THODAR_SESSION_HOURS", "8"))
    except ValueError:
        raise ValueError("THODAR_SESSION_HOURS must be a number.") from None
    if not 0 < hours <= 24:
        raise ValueError("THODAR_SESSION_HOURS must be greater than 0 and at most 24.")
    return Settings(env=mode, database_url=url, session_hours=hours)
