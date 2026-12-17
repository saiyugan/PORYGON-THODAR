"""THODAR backend application.

Run (from backend/):
    python -m uvicorn thodar.main:app --host 127.0.0.1 --port 8770
API documentation: http://127.0.0.1:8770/docs
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from starlette.exceptions import HTTPException  # base class: also covers unknown-route 404s

from . import __version__
from .config import Settings, load_settings
from .db import Base, make_engine, make_sessionmaker, utcnow
from .models import User
from .routes import ROUTERS


def _error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": {"status": status, "message": message, **extra}}, status_code=status)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    sessionmaker = make_sessionmaker(engine)

    if settings.env == "production":
        with sessionmaker() as db:
            if db.scalar(select(User.id).where(User.is_dev_account.is_(True)).limit(1)):
                db.close()
                engine.dispose()
                raise RuntimeError("Development seed accounts exist in this database; "
                                   "refusing to start with THODAR_ENV=production.")

    @asynccontextmanager
    async def lifespan(_app):
        yield
        engine.dispose()

    app = FastAPI(
        title="THODAR patient-record API",
        version=__version__,
        description="Phase 1 backend. Synthetic data only; not a medical device; local use only. "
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

    @app.get("/health", tags=["health"])
    def health():
        return {"status": "ok", "service": "thodar-backend", "version": __version__,
                "environment": settings.env, "time_utc": utcnow().isoformat()}

    for router in ROUTERS:
        app.include_router(router)
    return app


def __getattr__(name: str):
    # `uvicorn thodar.main:app` builds the app on first access, so importing
    # this module (e.g. in tests) does not create the default database file.
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
