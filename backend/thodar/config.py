"""Runtime settings, read from THODAR_* environment variables.

THODAR_ENV            development (default) | test | production
THODAR_DB_URL         SQLAlchemy URL; default: SQLite file backend/var/thodar.db
THODAR_SESSION_HOURS  login session lifetime in hours, 0 < h <= 24 (default 8)
THODAR_PUBLIC_BASE_URL  base URL printed in QR codes (default http://127.0.0.1:8770).
                      A phone can only open it if the backend is reachable from
                      the phone's network; the default works on this computer only.
THODAR_REPORTS        on (default) | off: run the hourly report scheduler
THODAR_DOCS_DIR       where uploaded documents are stored (default backend/var/documents)
THODAR_NEMOTRON_URL   local Nemotron for optional Ver text suggestions (default http://127.0.0.1:8080;
                      "off" disables). Loopback addresses only.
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
    public_base_url: str = "http://127.0.0.1:8770"
    reports_enabled: bool = False
    documents_dir: str = str(VAR_DIR / "documents")
    nemotron_url: str | None = None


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
    base = env.get("THODAR_PUBLIC_BASE_URL", "http://127.0.0.1:8770").rstrip("/")
    if not (base.startswith("http://") or base.startswith("https://")) or len(base) > 200:
        raise ValueError("THODAR_PUBLIC_BASE_URL must be an http(s) URL.")
    reports = env.get("THODAR_REPORTS", "on")
    if reports not in ("on", "off"):
        raise ValueError("THODAR_REPORTS must be on or off.")
    docs = env.get("THODAR_DOCS_DIR") or str(VAR_DIR / "documents")
    nemo = env.get("THODAR_NEMOTRON_URL", "http://127.0.0.1:8080").rstrip("/")
    if nemo == "off":
        nemo = None
    elif not (nemo.startswith("http://127.0.0.1:") or nemo.startswith("http://localhost:")):
        raise ValueError("THODAR_NEMOTRON_URL must be a loopback http URL or 'off' (patient text must stay on this computer).")
    return Settings(env=mode, database_url=url, session_hours=hours, public_base_url=base,
                    reports_enabled=reports == "on", documents_dir=docs, nemotron_url=nemo)
