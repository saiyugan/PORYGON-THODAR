"""Who may see or change a patient's record. Enforced on every request.

Access levels:
  SELF       the patient's own account
  CAREGIVER  a caregiver with an active, unexpired grant from the patient
  CLINICIAN  an active clinician whose hospital has an active, unexpired grant

Nobody has access by default: hospital admins see no clinical records, and a
clinician at another hospital sees nothing until the patient shares the record
with that hospital. The patient id in a URL is only a lookup key, never proof
of permission.

Requests about a record the user may not see get 404 (the same answer as for
a record that does not exist), so ids cannot be probed. The denial is audited.
"""
from __future__ import annotations

from enum import StrEnum

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import audit
from .db import utcnow
from .models import (AccessGrant, AccountStatus, DataSource, GrantRelationship, GrantStatus,
                     Patient, Role, User)


class Access(StrEnum):
    SELF = "self"
    CAREGIVER = "caregiver"
    CLINICIAN = "clinician"
    HEALTH_WORKER = "health_worker"   # ASHA / community health worker


NOT_FOUND = "Patient record not found."


def _active_grants(now):
    return (AccessGrant.status == GrantStatus.ACTIVE) & or_(
        AccessGrant.expires_at.is_(None), AccessGrant.expires_at > now)


def access_level(db: Session, user: User, patient_id: str) -> Access | None:
    if user.status != AccountStatus.ACTIVE:
        return None
    if user.role == Role.PATIENT:
        return Access.SELF if user.patient_id == patient_id else None
    now = utcnow()
    if user.role == Role.CAREGIVER:
        q = select(AccessGrant.id).where(
            AccessGrant.patient_id == patient_id, _active_grants(now),
            AccessGrant.relationship_type == GrantRelationship.CAREGIVER,
            AccessGrant.grantee_user_id == user.id)
        return Access.CAREGIVER if db.scalar(q.limit(1)) else None
    if user.role in (Role.CLINICIAN, Role.COMMUNITY_HEALTH_WORKER) and user.hospital_id:
        q = select(AccessGrant.id).where(
            AccessGrant.patient_id == patient_id, _active_grants(now),
            AccessGrant.relationship_type == GrantRelationship.TREATING_HOSPITAL,
            AccessGrant.grantee_hospital_id == user.hospital_id)
        if not db.scalar(q.limit(1)):
            return None
        return Access.CLINICIAN if user.role == Role.CLINICIAN else Access.HEALTH_WORKER
    return None  # hospital_admin and anything else: no record access


def visible_patient_ids(db: Session, user: User) -> list[str]:
    """Ids of every patient record this user may see (used for listing)."""
    if user.status != AccountStatus.ACTIVE:
        return []
    if user.role == Role.PATIENT:
        return [user.patient_id] if user.patient_id else []
    now = utcnow()
    if user.role == Role.CAREGIVER:
        cond = (AccessGrant.relationship_type == GrantRelationship.CAREGIVER) & (
            AccessGrant.grantee_user_id == user.id)
    elif user.role in (Role.CLINICIAN, Role.COMMUNITY_HEALTH_WORKER) and user.hospital_id:
        cond = (AccessGrant.relationship_type == GrantRelationship.TREATING_HOSPITAL) & (
            AccessGrant.grantee_hospital_id == user.hospital_id)
    else:
        return []
    return list(db.scalars(select(AccessGrant.patient_id).where(cond, _active_grants(now)).distinct()))


def require_access(db: Session, user: User, patient_id: str, action: str,
                   allowed: tuple[Access, ...] = tuple(Access)) -> Access:
    """Return the user's access level or raise 404 (and audit the denial)."""
    level = access_level(db, user, patient_id)
    if level is None or db.get(Patient, patient_id) is None:
        audit.record_denied(db, user, action, patient_id=patient_id, target_type="patient")
        raise HTTPException(404, NOT_FOUND)
    if level not in allowed:
        audit.record_denied(db, user, action, patient_id=patient_id, target_type="patient")
        raise HTTPException(403, "Your role may not perform this action on this record.")
    return level


def reporter_source(level: Access) -> DataSource:
    """Source label forced on data entered by non-clinicians."""
    if level == Access.HEALTH_WORKER:
        return DataSource.HEALTH_WORKER_RECORDED
    return DataSource.PATIENT_REPORTED if level == Access.SELF else DataSource.CAREGIVER_REPORTED
