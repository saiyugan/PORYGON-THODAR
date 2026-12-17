"""THODAR backend application.

Run (from backend/):
    python -m uvicorn thodar.main:app --host 127.0.0.1 --port 8770
API documentation: http://127.0.0.1:8770/docs
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from starlette.exceptions import HTTPException  # base class: also covers unknown-route 404s

from . import __version__, migrate, reports
from .config import Settings, load_settings
from .db import Base, make_engine, make_sessionmaker, utcnow
from .models import User
from .routes import ROUTERS


REPORT_TICK_SECONDS = 60
STATIC_DIR = Path(__file__).resolve().parent / "static"
APP_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; "
           "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


def _error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": {"status": status, "message": message, **extra}}, status_code=status)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    migrate.upgrade(engine)  # add-only: new columns on tables created by earlier versions
    sessionmaker = make_sessionmaker(engine)

    if settings.env == "production":
        with sessionmaker() as db:
            if db.scalar(select(User.id).where(User.is_dev_account.is_(True)).limit(1)):
                db.close()
                engine.dispose()
                raise RuntimeError("Development seed accounts exist in this database; "
                                   "refusing to start with THODAR_ENV=production.")

    async def report_scheduler():
        """Generates hourly reports. All progress is in the database, so a
        restart simply catches up on the next tick (see reports.py)."""
        log = logging.getLogger("thodar.reports")
        while True:
            try:
                def job():
                    with sessionmaker() as db:
                        return reports.run(db)
                stats = await asyncio.to_thread(job)
                if stats["created"] or stats["refreshed"]:
                    log.info("hourly reports: %s", stats)
            except Exception:  # keep the scheduler alive; the next tick retries
                log.exception("hourly report run failed; will retry")
            await asyncio.sleep(REPORT_TICK_SECONDS)

    @asynccontextmanager
    async def lifespan(_app):
        task = asyncio.create_task(report_scheduler()) if settings.reports_enabled else None
        yield
        if task:
            task.cancel()
        engine.dispose()

    app = FastAPI(
        title="THODAR patient-record API",
        version=__version__,
        description="THODAR backend. Synthetic data only; not a medical device; local use only. "
                    "No ABDM, ABHA, DigiLocker or FHIR integration exists yet.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = sessionmaker

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException):
        resp = _error(exc.status_code, str(exc.detail))
        for k, v in (exc.headers or {}).items():
            resp.headers[k] = v
        return resp

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError):
        # Report where and what is wrong, but never echo the submitted values
        # back (they may contain personal or clinical data).
        fields = [{"location": [str(p) for p in e.get("loc", ())], "problem": e.get("msg", "invalid")}
                  for e in exc.errors()]
        return _error(422, "Request validation failed.", fields=fields)

    @app.middleware("http")
    async def app_security_headers(request: Request, call_next):
        resp = await call_next(request)
        if request.url.path.startswith("/app"):
            resp.headers["Content-Security-Policy"] = APP_CSP
            resp.headers["X-Content-Type-Options"] = "nosniff"
            resp.headers["Referrer-Policy"] = "no-referrer"
            resp.headers["X-Frame-Options"] = "DENY"
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/health", tags=["health"])
    def health():
        return {"status": "ok", "service": "thodar-backend", "version": __version__,
                "environment": settings.env, "time_utc": utcnow().isoformat()}

    for router in ROUTERS:
        app.include_router(router)
    # Patient web app (static files; talks to this API on the same origin).
    app.mount("/app", StaticFiles(directory=STATIC_DIR / "app", html=True), name="patient-app")

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/app/")
    return app


def __getattr__(name: str):
    # `uvicorn thodar.main:app` builds the app on first access, so importing
    # this module (e.g. in tests) does not create the default database file.
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
