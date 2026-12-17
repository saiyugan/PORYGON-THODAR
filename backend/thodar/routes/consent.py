"""Patient-controlled sharing (access grants) and the patient's access history."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..db import utcnow
from ..deps import current_user, get_db
from ..models import (AccessGrant, AuditEvent, GrantBasis, GrantRelationship, GrantStatus, Hospital,
                      Role, User)
from ..permissions import Access, require_access
from ..schemas import AccessLogOut, GrantCreateIn, GrantOut, ItemList, as_list

router = APIRouter(tags=["consent and access"])
SELF_ONLY = (Access.SELF,)


@router.post("/patients/{patient_id}/access-grants", response_model=GrantOut, status_code=201)
def create_grant(patient_id: str, body: GrantCreateIn, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    """The patient shares their record with a hospital or a caregiver."""
    require_access(db, user, patient_id, "access.grant", SELF_ONLY)
    if body.expires_at is not None and body.expires_at <= utcnow():
        raise HTTPException(422, "expires_at must be in the future.")
    grant = AccessGrant(patient_id=patient_id, relationship_type=body.relationship_type,
                        basis=GrantBasis.PATIENT_CONSENT, purpose=body.purpose,
                        expires_at=body.expires_at, granted_by_user_id=user.id)
    if body.relationship_type == GrantRelationship.TREATING_HOSPITAL:
        if not body.hospital_id or body.caregiver_login or db.get(Hospital, body.hospital_id) is None:
            raise HTTPException(422, "A hospital grant needs a valid hospital_id (and no caregiver_login).")
        grant.grantee_hospital_id = body.hospital_id
    else:
        caregiver = db.scalar(select(User).where(User.login == body.caregiver_login)) if body.caregiver_login else None
        if body.hospital_id or caregiver is None or caregiver.role != Role.CAREGIVER:
            raise HTTPException(422, "A caregiver grant needs the login of a caregiver account (and no hospital_id).")
        grant.grantee_user_id = caregiver.id
    db.add(grant)
    db.flush()
    audit.record(db, user, "access.grant", patient_id=patient_id, target_type="access_grant", target_id=grant.id)
    db.commit()
    return grant


@router.get("/patients/{patient_id}/access-grants", response_model=ItemList[GrantOut])
def list_grants(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "access.list", SELF_ONLY)
    grants = list(db.scalars(select(AccessGrant).where(AccessGrant.patient_id == patient_id)
                             .order_by(AccessGrant.granted_at.desc())))
    return as_list(grants)


@router.post("/patients/{patient_id}/access-grants/{grant_id}/revoke", response_model=GrantOut)
def revoke_grant(patient_id: str, grant_id: str, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "access.revoke", SELF_ONLY)
    grant = db.get(AccessGrant, grant_id)
    if grant is None or grant.patient_id != patient_id:
        raise HTTPException(404, "Access grant not found.")
    if grant.status != GrantStatus.REVOKED:
        grant.status, grant.revoked_at, grant.revoked_by_user_id = GrantStatus.REVOKED, utcnow(), user.id
        audit.record(db, user, "access.revoke", patient_id=patient_id, target_type="access_grant", target_id=grant.id)
        db.commit()
    return grant


@router.get("/patients/{patient_id}/access-log", response_model=ItemList[AccessLogOut])
def access_log(patient_id: str, limit: int = 200, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    """Who looked at or changed this record, newest first (patient only)."""
    require_access(db, user, patient_id, "access.log", SELF_ONLY)
    limit = max(1, min(limit, 1000))
    rows = db.scalars(select(AuditEvent).where(AuditEvent.patient_id == patient_id)
                      .order_by(AuditEvent.occurred_at.desc()).limit(limit))
    return as_list(list(rows))
