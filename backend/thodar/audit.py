"""Audit logging helpers.

Allowed actions are added to the caller's transaction, so the audit row is
committed together with the change it describes. Denied actions are
committed immediately, because the request is about to fail.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AuditEvent, AuditOutcome, User


def record(db: Session, actor: User | None, action: str, *, patient_id: str | None = None,
           target_type: str | None = None, target_id: str | None = None,
           outcome: AuditOutcome = AuditOutcome.ALLOWED, actor_role: str | None = None) -> None:
    """actor_role labels actions without a signed-in user (e.g. "qr_link")."""
    db.add(AuditEvent(
        actor_user_id=actor.id if actor else None,
        actor_role=actor.role.value if actor else actor_role,
        action=action, outcome=outcome, patient_id=patient_id,
        target_type=target_type, target_id=target_id,
    ))


def record_denied(db: Session, actor: User | None, action: str, **kwargs) -> None:
    db.rollback()
    record(db, actor, action, outcome=AuditOutcome.DENIED, **kwargs)
    db.commit()
