"""Sign-in, sign-out, current user, hospital list and hospital-admin user management."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import utcnow
from ..deps import current_session, current_user, get_db, require_role
from ..models import AccountStatus, AuditOutcome, AuthSession, Hospital, Role, User
from ..schemas import (HospitalOut, ItemList, LoginIn, TokenOut, UserCreateIn, UserOut, as_list)
from ..security import burn_password_check, hash_password, new_session_token, token_digest, verify_password

router = APIRouter(tags=["auth"])


@router.post("/auth/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.login == body.login))
    if user is None:
        burn_password_check(body.password)
    ok = user is not None and verify_password(body.password, user.password_hash) \
        and user.status == AccountStatus.ACTIVE
    if not ok:
        audit.record(db, user, "auth.login", outcome=AuditOutcome.DENIED)
        db.commit()
        raise HTTPException(401, "Login name or password is incorrect.")
    token = new_session_token()
    expires = utcnow() + timedelta(hours=request.app.state.settings.session_hours)
    db.add(AuthSession(token_hash=token_digest(token), user_id=user.id, expires_at=expires))
    audit.record(db, user, "auth.login")
    db.commit()
    return TokenOut(access_token=token, expires_at=expires, role=user.role)


@router.post("/auth/logout", status_code=204)
def logout(session: AuthSession = Depends(current_session), db: Session = Depends(get_db)):
    s = db.get(AuthSession, session.id)
    s.revoked_at = utcnow()
    audit.record(db, s.user, "auth.logout")
    db.commit()


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.get("/hospitals", response_model=ItemList[HospitalOut])
def list_hospitals(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return as_list(list(db.scalars(select(Hospital).order_by(Hospital.name))))


@router.post("/admin/users", response_model=UserOut, status_code=201)
def create_hospital_user(body: UserCreateIn, admin: User = Depends(require_role(Role.HOSPITAL_ADMIN)),
                         db: Session = Depends(get_db)):
    if db.scalar(select(User.id).where(User.login == body.login)):
        raise HTTPException(409, "That login name is already in use.")
    user = User(login=body.login, display_name=body.display_name, role=body.role,
                password_hash=hash_password(body.password), hospital_id=admin.hospital_id)
    db.add(user)
    db.flush()
    audit.record(db, admin, "user.create", target_type="user", target_id=user.id)
    db.commit()
    return user


@router.get("/admin/users", response_model=ItemList[UserOut])
def list_hospital_users(admin: User = Depends(require_role(Role.HOSPITAL_ADMIN)),
                        db: Session = Depends(get_db)):
    users = db.scalars(select(User).where(User.hospital_id == admin.hospital_id).order_by(User.login))
    return as_list(list(users))
