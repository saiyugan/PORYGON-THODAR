"""Field workflow for ASHA workers and nurses: referrals and a worklist.

Referrals are traceable: they stay visible to the referring facility until
closed. Status changes are recorded with who and when. THODAR does not decide
whether to refer or what the outcome means; people record that.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import StringConstraints
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import audit
from ..db import utcnow
from ..deps import current_user, get_db
from ..models import (Encounter, FollowUp, FollowUpStatus, Hospital, Patient, Referral, ReferralStatus, Role, User)
from ..permissions import Access, require_access, visible_patient_ids
from ..schemas import In, Str

router = APIRouter(tags=["field workflow: referrals and worklist"])
CARE_TEAM = (Access.CLINICIAN, Access.HEALTH_WORKER)
OPEN_REFERRAL = (ReferralStatus.SENT, ReferralStatus.RECEIVED, ReferralStatus.SEEN)
OPEN_FU = (FollowUpStatus.REQUESTED, FollowUpStatus.SCHEDULED)


class ReferralIn(In):
    to_hospital_id: str
    reason: Str(1000)
    encounter_id: str | None = None


class ReferralUpdateIn(In):
    status: Annotated[str, StringConstraints(pattern=r"^(received|seen|closed|cancelled)$")]
    outcome_note: Str(1000) | None = None
    outcome_encounter_id: str | None = None


def _names(db):
    return dict(db.execute(select(User.id, User.display_name)).all()), dict(db.execute(select(Hospital.id, Hospital.name)).all())


def referral_view(r: Referral, names: dict, hospitals: dict, user: User | None = None) -> dict:
    return {"id": r.id, "patient_id": r.patient_id, "from_hospital_id": r.from_hospital_id, "from_hospital": hospitals.get(r.from_hospital_id),
            "to_hospital_id": r.to_hospital_id, "to_hospital": hospitals.get(r.to_hospital_id), "reason": r.reason,
            "encounter_id": r.encounter_id, "status": r.status.value if hasattr(r.status, "value") else r.status,
            "created_by": names.get(r.created_by_user_id), "created_at": r.created_at, "updated_at": r.updated_at,
            "updated_by": names.get(r.updated_by_user_id), "outcome_note": r.outcome_note,
            "outcome_encounter_id": r.outcome_encounter_id,
            "direction": None if user is None else ("outgoing" if user.hospital_id == r.from_hospital_id else
                                                    "incoming" if user.hospital_id == r.to_hospital_id else "other")}


@router.get("/facilities")
def facilities(_: User = Depends(current_user), db: Session = Depends(get_db)):
    """Facilities a referral can be sent to (all known hospitals / centres)."""
    return {"items": [{"id": h.id, "name": h.name, "city": h.city} for h in db.scalars(select(Hospital).order_by(Hospital.name))]}


@router.post("/patients/{patient_id}/referrals", status_code=201)
def create_referral(patient_id: str, body: ReferralIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "referral.create", CARE_TEAM)
    if db.get(Hospital, body.to_hospital_id) is None or body.to_hospital_id == user.hospital_id:
        raise HTTPException(422, "Choose another facility to refer to.")
    if body.encounter_id:
        enc = db.get(Encounter, body.encounter_id)
        if enc is None or enc.patient_id != patient_id:
            raise HTTPException(422, "encounter_id must be an encounter of this patient.")
    r = Referral(patient_id=patient_id, from_hospital_id=user.hospital_id, to_hospital_id=body.to_hospital_id,
                 reason=body.reason, encounter_id=body.encounter_id, created_by_user_id=user.id)
    db.add(r)
    db.flush()
    audit.record(db, user, "referral.create", patient_id=patient_id, target_type="referral", target_id=r.id)
    db.commit()
    names, hosp = _names(db)
    return referral_view(r, names, hosp, user)


@router.get("/patients/{patient_id}/referrals")
def list_referrals(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "referral.list")
    names, hosp = _names(db)
    rows = list(db.scalars(select(Referral).where(Referral.patient_id == patient_id).order_by(Referral.created_at.desc())))
    items = [referral_view(r, names, hosp, user) for r in rows]  # read fully before the audit commit
    audit.record(db, user, "referral.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return {"items": items}


@router.patch("/patients/{patient_id}/referrals/{referral_id}")
def update_referral(patient_id: str, referral_id: str, body: ReferralUpdateIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """Receiving facility: received / seen (with outcome). Referring facility:
    closed (after noting the outcome) or cancelled."""
    require_access(db, user, patient_id, "referral.update", CARE_TEAM)
    r = db.get(Referral, referral_id)
    if r is None or r.patient_id != patient_id:
        raise HTTPException(404, "Referral not found for this patient.")
    receiving = user.hospital_id == r.to_hospital_id
    referring = user.hospital_id == r.from_hospital_id
    if body.status in ("received", "seen") and not receiving:
        raise HTTPException(403, "Only the receiving facility can mark a referral received or seen.")
    if body.status in ("closed", "cancelled") and not referring:
        raise HTTPException(403, "Only the referring facility can close or cancel a referral.")
    if body.status == "seen" and not body.outcome_note:
        raise HTTPException(422, "Record what happened (outcome_note) when marking the patient as seen.")
    if body.outcome_encounter_id:
        enc = db.get(Encounter, body.outcome_encounter_id)
        if enc is None or enc.patient_id != patient_id:
            raise HTTPException(422, "outcome_encounter_id must be an encounter of this patient.")
        r.outcome_encounter_id = enc.id
    r.status = ReferralStatus(body.status)
    if body.outcome_note:
        r.outcome_note = body.outcome_note
    r.updated_by_user_id, r.updated_at = user.id, utcnow()
    audit.record(db, user, "referral.update", patient_id=patient_id, target_type="referral", target_id=r.id)
    db.commit()
    names, hosp = _names(db)
    return referral_view(r, names, hosp, user)


@router.get("/worklist")
def worklist(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What needs attention for the signed-in ASHA worker or clinician, built
    only from recorded follow-ups and referrals (no risk scores)."""
    if user.role not in (Role.CLINICIAN, Role.COMMUNITY_HEALTH_WORKER):
        raise HTTPException(403, "The worklist is for clinicians and community health workers.")
    ids = visible_patient_ids(db, user)
    names, hosp = _names(db)
    patients = {p.id: p for p in db.scalars(select(Patient).where(Patient.id.in_(ids)))} if ids else {}
    today = date.today()

    def who(pid):
        p = patients.get(pid)
        return {"id": pid, "name": " ".join(x for x in (p.given_name, p.family_name) if x) if p else "?",
                "is_synthetic": bool(p and p.is_synthetic)}

    fus = list(db.scalars(select(FollowUp).where(FollowUp.patient_id.in_(ids), FollowUp.status.in_(OPEN_FU)))) if ids else []
    overdue = [f for f in fus if f.due_date and f.due_date < today]
    soon = [f for f in fus if f.due_date and today <= f.due_date <= today + timedelta(days=7)]
    later = [f for f in fus if f not in overdue and f not in soon]
    refs = list(db.scalars(select(Referral).where(Referral.patient_id.in_(ids), Referral.status.in_(OPEN_REFERRAL),
                                                  or_(Referral.from_hospital_id == user.hospital_id,
                                                      Referral.to_hospital_id == user.hospital_id)))) if ids else []

    def fu(f):
        return {"patient": who(f.patient_id), "id": f.id, "description": f.description, "due_date": f.due_date,
                "status": f.status.value if hasattr(f.status, "value") else f.status,
                "requested_by": hosp.get(f.responsible_hospital_id)}

    recent = sorted(patients.values(), key=lambda p: p.updated_at, reverse=True)[:6]
    audit.record(db, user, "worklist.view")
    db.commit()
    return {
        "user": {"name": user.display_name, "role": user.role.value, "facility": hosp.get(user.hospital_id)},
        "caseload_count": len(patients),
        "overdue_follow_ups": [fu(f) for f in sorted(overdue, key=lambda f: f.due_date)],
        "due_this_week": [fu(f) for f in sorted(soon, key=lambda f: f.due_date)],
        "other_open_follow_ups": [fu(f) for f in later],
        "referrals": [referral_view(r, names, hosp, user) | {"patient": who(r.patient_id)}
                      for r in sorted(refs, key=lambda r: r.created_at, reverse=True)],
        "recently_updated": [who(p.id) | {"updated_at": p.updated_at} for p in recent],
        "note": "Built from recorded follow-ups and referrals only. THODAR does not assess medical urgency.",
    }
