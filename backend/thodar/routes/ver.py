"""Vēr endpoints: medication reasons, findings, draft review, AI suggestions.

Access follows the record's existing grants (permissions.require_access).
Clinicians record verified reasons and review findings; patients and
caregivers may add reported (unverified) reasons such as "I don't know what
this is for" or "this started after the new tablet". Findings are produced
only by the deterministic detectors.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import audit
from ..db import utcnow
from ..deps import current_user, get_db
from ..models import (DataSource, FindingStatus, MedicalCondition, Medication, MedicationEvent, MedicationReason,
                      Observation, ReasonCategory, ReasonOrigin, ReasonRelation, User, Verification, VerFinding)
from ..permissions import Access, reporter_source, require_access
from ..schemas import In, Str
from ..ver import detectors as D
from ..ver import knowledge as kb
from ..ver import service
from ..ver.service import _v

router = APIRouter(tags=["Vēr medication reasons"])
CLINICIAN = (Access.CLINICIAN,)
PATIENT_RELATIONS = {ReasonRelation.REASON_UNKNOWN, ReasonRelation.TRIGGERED_BY, ReasonRelation.STOPPED_BECAUSE}


class ReasonIn(In):
    relation: ReasonRelation
    category: ReasonCategory | None = None
    medication_event_id: str | None = None
    condition_id: str | None = None
    observation_id: str | None = None
    related_medication_id: str | None = None
    reason_text: Str(500) | None = None


class ReviewIn(In):
    note: Str(500) | None = None


class DraftIn(In):
    medication_name: Str(200)
    intent: Annotated[str, StringConstraints(pattern=r"^(new|increase_dose|add_on)$")] = "new"
    for_medication_id: str | None = None


class SuggestIn(In):
    observation_id: str


def _names(db: Session) -> dict:
    return dict(db.execute(select(User.id, User.display_name)).all())


def reason_view(r: MedicationReason, names: dict) -> dict:
    return {"id": r.id, "medication_id": r.medication_id, "medication_event_id": r.medication_event_id,
            "relation": _v(r.relation), "category": _v(r.category) if r.category else None,
            "condition_id": r.condition_id, "observation_id": r.observation_id, "related_medication_id": r.related_medication_id,
            "reason_text": r.reason_text, "source": _v(r.source), "verification": _v(r.verification), "origin": _v(r.origin),
            "hospital_id": r.hospital_id, "recorded_by": names.get(r.recorded_by_user_id), "recorded_at": r.recorded_at,
            "confirmed_by": names.get(r.confirmed_by_user_id) if r.confirmed_by_user_id else None, "confirmed_at": r.confirmed_at}


def overview(db: Session, patient_id: str) -> dict:
    """Medications with events and reasons, plus evaluated findings."""
    names = _names(db)
    findings = service.evaluate(db, patient_id)
    conds = {c.id: c for c in db.scalars(select(MedicalCondition).where(MedicalCondition.patient_id == patient_id))}
    obs = {o.id: o for o in db.scalars(select(Observation).where(Observation.patient_id == patient_id,
                                                                 Observation.code.in_(("symptom", "clinical_observation"))))}
    reasons = list(db.scalars(select(MedicationReason).where(MedicationReason.patient_id == patient_id).order_by(MedicationReason.recorded_at)))
    meds = []
    for m in db.scalars(select(Medication).where(Medication.patient_id == patient_id).options(selectinload(Medication.events))
                        .order_by(Medication.created_at)):
        rs = []
        for r in reasons:
            if r.medication_id != m.id:
                continue
            v = reason_view(r, names)
            target = conds.get(r.condition_id) or obs.get(r.observation_id)
            v["target_label"] = (target.name if isinstance(target, MedicalCondition) else target.value_text) if target else None
            v["target_status"] = target.status.value if isinstance(target, MedicalCondition) else None
            rs.append(v)
        meds.append({"id": m.id, "name": m.name, "ingredient": kb.ingredient(m.name), "drug_class": kb.drug_class(m.name),
                     "dose": m.dose, "frequency": m.frequency, "status": _v(m.status), "hospital_id": m.hospital_id,
                     "prescriber": names.get(m.prescriber_user_id) or m.prescriber_name_text, "source": _v(m.source),
                     "verification": _v(m.verification), "start_date": m.start_date, "end_date": m.end_date,
                     "events": [{"id": e.id, "event_type": _v(e.event_type), "occurred_at": e.occurred_at, "source": _v(e.source),
                                 "verification": _v(e.verification), "note": e.note, "recorded_by": names.get(e.recorded_by_user_id)}
                                for e in sorted(m.events, key=lambda e: e.occurred_at)],
                     "reasons": rs})
    return {"medications": meds, "findings": [service.finding_view(f, names) for f in findings if f.active],
            "inactive_findings": [service.finding_view(f, names) for f in findings if not f.active],
            "rule_version": D.RULE_VERSION, "rules": D.RULES, "kb_version": kb.KB_VERSION, "disclaimer": service.DISCLAIMER}


@router.get("/patients/{patient_id}/ver")
def get_ver(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "ver.view")
    data = overview(db, patient_id)
    audit.record(db, user, "ver.view", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return data


def _check_refs(db: Session, patient_id: str, body: ReasonIn, med: Medication) -> None:
    def belongs(model, rid, attr="patient_id"):
        row = db.get(model, rid) if rid else None
        return rid is None or (row is not None and getattr(row, attr) == patient_id)
    if body.medication_event_id:
        ev = db.get(MedicationEvent, body.medication_event_id)
        if ev is None or ev.medication_id != med.id:
            raise HTTPException(422, "medication_event_id must be an event of this medication.")
    if not (belongs(MedicalCondition, body.condition_id) and belongs(Observation, body.observation_id)
            and belongs(Medication, body.related_medication_id)):
        raise HTTPException(422, "Linked records must belong to this patient.")
    if body.relation in (ReasonRelation.TREATS, ReasonRelation.TRIGGERED_BY) and not (body.condition_id or body.observation_id or body.reason_text):
        raise HTTPException(422, "Say what it treats or what was observed (condition_id, observation_id or reason_text).")


@router.post("/patients/{patient_id}/medications/{medication_id}/reasons", status_code=201)
def add_reason(patient_id: str, medication_id: str, body: ReasonIn, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "ver.reason_create")
    med = db.get(Medication, medication_id)
    if med is None or med.patient_id != patient_id:
        raise HTTPException(404, "Medication not found for this patient.")
    _check_refs(db, patient_id, body, med)
    if level == Access.CLINICIAN:
        source, verification, hospital = DataSource.CLINICIAN_ENTERED, Verification.VERIFIED, user.hospital_id
    else:
        if body.relation not in PATIENT_RELATIONS:
            raise HTTPException(403, "Patients and caregivers can record: purpose not known, a symptom after a medicine, or why they stopped.")
        source, verification, hospital = reporter_source(level), Verification.UNVERIFIED, None
    r = MedicationReason(patient_id=patient_id, medication_id=med.id, source=source, verification=verification,
                         hospital_id=hospital, recorded_by_user_id=user.id, origin=ReasonOrigin.RECORDED, **body.model_dump())
    db.add(r)
    db.flush()
    audit.record(db, user, "ver.reason_create", patient_id=patient_id, target_type="medication_reason", target_id=r.id)
    db.commit()
    return reason_view(r, _names(db))


def _reason_for(db, patient_id, reason_id) -> MedicationReason:
    r = db.get(MedicationReason, reason_id)
    if r is None or r.patient_id != patient_id:
        raise HTTPException(404, "Reason not found for this patient.")
    return r


@router.post("/patients/{patient_id}/ver/reasons/{reason_id}/confirm")
def confirm_reason(patient_id: str, reason_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A clinician confirms an AI suggestion; only then can detectors use it."""
    require_access(db, user, patient_id, "ver.reason_confirm", CLINICIAN)
    r = _reason_for(db, patient_id, reason_id)
    if r.origin != ReasonOrigin.AI_SUGGESTED or r.verification == Verification.ENTERED_IN_ERROR:
        raise HTTPException(409, "Only pending AI suggestions can be confirmed.")
    r.origin, r.verification, r.confirmed_by_user_id, r.confirmed_at = ReasonOrigin.RECORDED, Verification.VERIFIED, user.id, utcnow()
    r.hospital_id = r.hospital_id or user.hospital_id
    audit.record(db, user, "ver.reason_confirm", patient_id=patient_id, target_type="medication_reason", target_id=r.id)
    db.commit()
    return reason_view(r, _names(db))


@router.post("/patients/{patient_id}/ver/reasons/{reason_id}/reject")
def reject_reason(patient_id: str, reason_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "ver.reason_reject", CLINICIAN)
    r = _reason_for(db, patient_id, reason_id)
    r.verification, r.confirmed_by_user_id, r.confirmed_at = Verification.ENTERED_IN_ERROR, user.id, utcnow()
    audit.record(db, user, "ver.reason_reject", patient_id=patient_id, target_type="medication_reason", target_id=r.id)
    db.commit()
    return reason_view(r, _names(db))


def _review(db, user, patient_id, finding_id, status, note):
    f = db.get(VerFinding, finding_id)
    if f is None or f.patient_id != patient_id:
        raise HTTPException(404, "Finding not found for this patient.")
    f.status, f.reviewed_by_user_id, f.reviewed_at, f.review_note = status, user.id, utcnow(), note
    audit.record(db, user, f"ver.finding_{status.value}", patient_id=patient_id, target_type="ver_finding", target_id=f.id)
    db.commit()
    return service.finding_view(f, _names(db))


@router.post("/patients/{patient_id}/ver/findings/{finding_id}/acknowledge")
def acknowledge(patient_id: str, finding_id: str, body: ReviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "ver.finding_review", CLINICIAN)
    return _review(db, user, patient_id, finding_id, FindingStatus.ACKNOWLEDGED, body.note)


@router.post("/patients/{patient_id}/ver/findings/{finding_id}/dismiss")
def dismiss(patient_id: str, finding_id: str, body: ReviewIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "ver.finding_review", CLINICIAN)
    if not body.note:
        raise HTTPException(422, "Give a reason for dismissing the finding.")
    return _review(db, user, patient_id, finding_id, FindingStatus.DISMISSED, body.note)


@router.post("/patients/{patient_id}/ver/review-draft")
def review_draft(patient_id: str, body: DraftIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Context for a draft prescription. Nothing is saved, prescribed or blocked."""
    require_access(db, user, patient_id, "ver.draft_review", CLINICIAN)
    if body.for_medication_id:
        m = db.get(Medication, body.for_medication_id)
        if m is None or m.patient_id != patient_id:
            raise HTTPException(422, "for_medication_id must be a medication of this patient.")
    out = service.review_draft(db, patient_id, body.medication_name, body.intent, body.for_medication_id)
    audit.record(db, user, "ver.draft_review", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return out


@router.post("/patients/{patient_id}/ver/suggest")
def suggest(patient_id: str, body: SuggestIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Ask the local Nemotron to map a symptom text to a structured term and,
    if it matches a known effect of one of the patient's medicines, store an
    UNCONFIRMED link (origin ai_suggested). Detectors ignore it until a
    clinician confirms. Works only when Nemotron is running; Vēr works without it."""
    require_access(db, user, patient_id, "ver.suggest")
    o = db.get(Observation, body.observation_id)
    if o is None or o.patient_id != patient_id or not o.value_text:
        raise HTTPException(422, "observation_id must be a text observation of this patient.")
    try:
        term = service.suggest_term(request.app.state.settings.nemotron_url, o.value_text)
    except ConnectionError as e:
        raise HTTPException(503, f"AI suggestions are unavailable: {e} Vēr findings do not depend on it.") from None
    created = []
    if term and term != "none":
        for m in db.scalars(select(Medication).where(Medication.patient_id == patient_id)):
            if any(e["effect"] == term for e in kb.effects_for(m.name)):
                r = MedicationReason(patient_id=patient_id, medication_id=m.id, relation=ReasonRelation.TRIGGERED_BY,
                                     observation_id=o.id, reason_text=f"AI suggestion: '{o.value_text}' may be {kb.EFFECTS[term]['label']}",
                                     source=DataSource.IMPORTED_DOCUMENT, verification=Verification.UNVERIFIED,
                                     origin=ReasonOrigin.AI_SUGGESTED, recorded_by_user_id=user.id)
                db.add(r)
                db.flush()
                created.append(reason_view(r, _names(db)))
    audit.record(db, user, "ver.suggest", patient_id=patient_id, target_type="observation", target_id=o.id)
    db.commit()
    return {"term": term, "term_label": kb.EFFECTS[term]["label"] if term in kb.EFFECTS else None,
            "suggested_links": created, "status": "unconfirmed — a clinician must confirm before Vēr uses it"}
