"""FastAPI dependencies: database session and the authenticated user."""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import utcnow
from .models import AccountStatus, AuthSession, Role, User
from .security import token_digest

_bearer = HTTPBearer(auto_error=False)
_UNAUTHENTICATED = HTTPException(401, "Not signed in or session expired.",
                                 headers={"WWW-Authenticate": "Bearer"})


def get_db(request: Request) -> Iterator[Session]:
    db = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()


def current_session(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                    db: Session = Depends(get_db)) -> AuthSession:
    if creds is None or not creds.credentials:
        raise _UNAUTHENTICATED
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_digest(creds.credentials)))
    if (session is None or session.revoked_at is not None or session.expires_at <= utcnow()
            or session.user.status != AccountStatus.ACTIVE):
        raise _UNAUTHENTICATED
    return session


def current_user(session: AuthSession = Depends(current_session)) -> User:
    return session.user


def require_role(*roles: Role):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Your role may not perform this action.")
        return user
    return check
