"""Encounters, observations, medications and follow-ups for one patient.

Rules enforced here (not trusted from the client):
  - the acting user, hospital and recorded time come from the session;
  - patients and caregivers can only add patient/caregiver-reported data,
    always marked unverified;
  - a linked encounter must belong to the same patient, and clinicians may
    only attach data to encounters at their own hospital.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import audit
from ..db import utcnow
from ..deps import current_user, get_db
from ..models import (DataSource, Encounter, FollowUp, FollowUpStatus, Medication, MedicationEvent,
                      MedicationEventType, MedicationStatus, Observation, User, Verification)
from ..observation_codes import NUMERIC, OBSERVATION_CODES
from ..permissions import Access, reporter_source, require_access
from ..schemas import (EncounterCreateIn, EncounterOut, FollowUpCreateIn, FollowUpOut, FollowUpUpdateIn,
                       ItemList, MedicationCreateIn, MedicationEventIn, MedicationOut, ObservationCreateIn,
                       ObservationOut, as_list)

router = APIRouter(tags=["clinical record"])

CLINICIAN_ONLY = (Access.CLINICIAN,)
CARE_TEAM = (Access.CLINICIAN, Access.HEALTH_WORKER)
CLINICIAN_SOURCES = {DataSource.CLINICIAN_ENTERED, DataSource.DEVICE_MEASURED, DataSource.SIMULATED,
                     DataSource.RECORDED_REPLAY, DataSource.IMPORTED_DOCUMENT}
REPORTED_EVENTS = {MedicationEventType.PATIENT_REPORTED_TAKEN, MedicationEventType.PATIENT_REPORTED_MISSED}
OPEN_FOLLOW_UP = {FollowUpStatus.REQUESTED, FollowUpStatus.SCHEDULED}


def _encounter_for(db: Session, user: User, level: Access, patient_id: str, encounter_id: str | None):
    """Check that a referenced encounter exists, belongs to this patient and
    (for clinicians) to the clinician's hospital."""
    if encounter_id is None:
        return None
    enc = db.get(Encounter, encounter_id)
    if enc is None or enc.patient_id != patient_id:
        raise HTTPException(422, "encounter_id does not refer to an encounter of this patient.")
    if level in CARE_TEAM and enc.hospital_id != user.hospital_id:
        raise HTTPException(403, "You can only add data to encounters at your own hospital.")
    if level not in CARE_TEAM:
        raise HTTPException(422, "Patient- or caregiver-reported data cannot be attached to a hospital encounter.")
    return enc


# ------------------------------------------------------------------ encounters

def _encounter_out(enc: Encounter, level: Access) -> EncounterOut:
    restricted = level != Access.CLINICIAN
    return EncounterOut(
        id=enc.id, patient_id=enc.patient_id, hospital_id=enc.hospital_id, hospital_name=enc.hospital.name,
        encounter_type=enc.encounter_type, status=enc.status, started_at=enc.started_at,
        ended_at=enc.ended_at, responsible_user_id=enc.responsible_user_id,
        responsible_user_name=enc.responsible_user.display_name, reason=enc.reason,
        clinical_notes=None if restricted else enc.clinical_notes,
        clinical_notes_restricted=restricted and enc.clinical_notes is not None)


@router.post("/patients/{patient_id}/encounters", response_model=EncounterOut, status_code=201)
def create_encounter(patient_id: str, body: EncounterCreateIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "encounter.create", CARE_TEAM)
    if level == Access.HEALTH_WORKER and (body.encounter_type != "community_visit" or body.clinical_notes):
        raise HTTPException(403, "Health workers record community visits (reason/notes in 'reason'); clinical notes are for clinicians.")
    enc = Encounter(patient_id=patient_id, hospital_id=user.hospital_id, responsible_user_id=user.id,
                    **body.model_dump())
    db.add(enc)
    db.flush()
    audit.record(db, user, "encounter.create", patient_id=patient_id, target_type="encounter", target_id=enc.id)
    db.commit()
    db.refresh(enc)
    return _encounter_out(enc, level)


@router.get("/patients/{patient_id}/encounters", response_model=ItemList[EncounterOut])
def list_encounters(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "encounter.list")
    rows = db.scalars(select(Encounter).where(Encounter.patient_id == patient_id)
                      .order_by(Encounter.started_at.desc()))
    items = [_encounter_out(e, level) for e in rows]
    audit.record(db, user, "encounter.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return as_list(items)


# ---------------------------------------------------------------- observations

@router.post("/patients/{patient_id}/observations", response_model=ObservationOut, status_code=201)
def create_observation(patient_id: str, body: ObservationCreateIn, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "observation.create")
    spec = OBSERVATION_CODES.get(body.code)
    if spec is None:
        raise HTTPException(422, f"Unknown observation code. Use one of: {', '.join(OBSERVATION_CODES)}.")
    kind, units = spec
    if kind == NUMERIC:
        if body.value_number is None or body.value_text is not None:
            raise HTTPException(422, f"'{body.code}' needs value_number (and no value_text).")
        if body.unit not in units:
            raise HTTPException(422, f"'{body.code}' needs unit {' or '.join(units)}.")
    elif body.value_text is None or body.value_number is not None or body.unit is not None:
        raise HTTPException(422, f"'{body.code}' needs value_text only.")
    _encounter_for(db, user, level, patient_id, body.encounter_id)

    if level == Access.CLINICIAN:
        source = body.source or DataSource.CLINICIAN_ENTERED
        if source not in CLINICIAN_SOURCES:
            raise HTTPException(422, "Clinicians cannot label data as patient- or caregiver-reported.")
        verification = Verification.VERIFIED if source == DataSource.CLINICIAN_ENTERED else Verification.UNVERIFIED
    else:
        if body.source is not None and body.source != reporter_source(level):
            raise HTTPException(422, "The source of data you report is set by the server.")
        source, verification = reporter_source(level), Verification.UNVERIFIED

    obs = Observation(patient_id=patient_id, encounter_id=body.encounter_id, code=body.code,
                      value_number=body.value_number, value_text=body.value_text, unit=body.unit,
                      observed_at=body.observed_at, source=source, quality=body.quality,
                      verification=verification, recorded_by_user_id=user.id)
    db.add(obs)
    db.flush()
    audit.record(db, user, "observation.create", patient_id=patient_id, target_type="observation", target_id=obs.id)
    db.commit()
    return obs


@router.get("/patients/{patient_id}/observations", response_model=ItemList[ObservationOut])
def list_observations(patient_id: str, code: str | None = None, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "observation.list")
    q = select(Observation).where(Observation.patient_id == patient_id)
    if code is not None:
        q = q.where(Observation.code == code)
    items = list(db.scalars(q.order_by(Observation.observed_at.desc())))
    audit.record(db, user, "observation.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return as_list(items)


# ----------------------------------------------------------------- medications

@router.post("/patients/{patient_id}/medications", response_model=MedicationOut, status_code=201)
def create_medication(patient_id: str, body: MedicationCreateIn, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    """Clinicians record a prescription (a 'prescribed' event is added).
    Patients and caregivers may record a medication they were given elsewhere;
    it stays unverified and no 'prescribed' event is created for it."""
    level = require_access(db, user, patient_id, "medication.create")
    _encounter_for(db, user, level, patient_id, body.prescribing_encounter_id)
    data = body.model_dump()
    med = Medication(patient_id=patient_id, created_by_user_id=user.id, **data)
    if level == Access.CLINICIAN:
        med.prescriber_user_id, med.hospital_id = user.id, user.hospital_id
        med.source, med.verification = DataSource.CLINICIAN_ENTERED, Verification.VERIFIED
    else:
        med.source, med.verification = reporter_source(level), Verification.UNVERIFIED
    db.add(med)
    db.flush()
    if level == Access.CLINICIAN:
        db.add(MedicationEvent(medication_id=med.id, patient_id=patient_id,
                               event_type=MedicationEventType.PRESCRIBED, occurred_at=utcnow(),
                               recorded_by_user_id=user.id, source=DataSource.CLINICIAN_ENTERED,
                               verification=Verification.VERIFIED))
    audit.record(db, user, "medication.create", patient_id=patient_id, target_type="medication", target_id=med.id)
    db.commit()
    db.refresh(med)
    return med


@router.get("/patients/{patient_id}/medications", response_model=ItemList[MedicationOut])
def list_medications(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "medication.list")
    meds = list(db.scalars(select(Medication).where(Medication.patient_id == patient_id)
                           .options(selectinload(Medication.events))
                           .order_by(Medication.created_at.desc())))
    audit.record(db, user, "medication.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return as_list(meds)


@router.post("/patients/{patient_id}/medications/{medication_id}/events", response_model=MedicationOut,
             status_code=201)
def add_medication_event(patient_id: str, medication_id: str, body: MedicationEventIn,
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Patients/caregivers may only report taken or missed (unverified).
    Clinicians record the clinical events and cannot file self-reports."""
    level = require_access(db, user, patient_id, "medication.event")
    med = db.get(Medication, medication_id)
    if med is None or med.patient_id != patient_id:
        raise HTTPException(404, "Medication not found for this patient.")
    if level == Access.CLINICIAN:
        if body.event_type in REPORTED_EVENTS:
            raise HTTPException(422, "Taken/missed reports come from the patient or caregiver; "
                                     "use 'administered' for doses given by staff.")
        source, verification = DataSource.CLINICIAN_ENTERED, Verification.VERIFIED
    else:
        if body.event_type not in REPORTED_EVENTS:
            raise HTTPException(403, "Patients and caregivers can only report a dose as taken or missed.")
        source, verification = reporter_source(level), Verification.UNVERIFIED
    db.add(MedicationEvent(medication_id=med.id, patient_id=patient_id, event_type=body.event_type,
                           occurred_at=body.occurred_at, note=body.note, recorded_by_user_id=user.id,
                           source=source, verification=verification))
    if body.event_type == MedicationEventType.DISCONTINUED:
        med.status = MedicationStatus.DISCONTINUED
        med.end_date = med.end_date or body.occurred_at.date()
        audit.record(db, user, "medication.update", patient_id=patient_id, target_type="medication", target_id=med.id)
    audit.record(db, user, "medication.event", patient_id=patient_id, target_type="medication", target_id=med.id)
    db.commit()
    db.refresh(med)
    return med


# ------------------------------------------------------------------ follow-ups

def _follow_up_out(f: FollowUp, today: date) -> FollowUpOut:
    overdue = f.status in OPEN_FOLLOW_UP and f.due_date is not None and f.due_date < today
    return FollowUpOut.model_validate({**{c: getattr(f, c) for c in FollowUpOut.model_fields if c != "is_overdue"},
                                       "is_overdue": overdue})


@router.post("/patients/{patient_id}/follow-ups", response_model=FollowUpOut, status_code=201)
def create_follow_up(patient_id: str, body: FollowUpCreateIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "follow_up.create", CARE_TEAM)
    _encounter_for(db, user, level, patient_id, body.encounter_id)
    f = FollowUp(patient_id=patient_id, responsible_hospital_id=user.hospital_id, responsible_user_id=user.id,
                 created_by_user_id=user.id, **body.model_dump())
    db.add(f)
    db.flush()
    audit.record(db, user, "follow_up.create", patient_id=patient_id, target_type="follow_up", target_id=f.id)
    db.commit()
    return _follow_up_out(f, utcnow().date())


@router.get("/patients/{patient_id}/follow-ups", response_model=ItemList[FollowUpOut])
def list_follow_ups(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "follow_up.list")
    today = utcnow().date()
    rows = db.scalars(select(FollowUp).where(FollowUp.patient_id == patient_id)
                      .order_by(FollowUp.created_at.desc()))
    items = [_follow_up_out(f, today) for f in rows]
    audit.record(db, user, "follow_up.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return as_list(items)


@router.patch("/patients/{patient_id}/follow-ups/{follow_up_id}", response_model=FollowUpOut)
def update_follow_up(patient_id: str, follow_up_id: str, body: FollowUpUpdateIn,
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "follow_up.update", CARE_TEAM)
    f = db.get(FollowUp, follow_up_id)
    if f is None or f.patient_id != patient_id:
        raise HTTPException(404, "Follow-up not found for this patient.")
    f.status = body.status
    if body.resolution_note is not None:
        f.resolution_note = body.resolution_note
    if body.status in OPEN_FOLLOW_UP:
        f.resolved_at = f.resolved_by_user_id = None
    else:
        f.resolved_at, f.resolved_by_user_id = utcnow(), user.id
    audit.record(db, user, "follow_up.update", patient_id=patient_id, target_type="follow_up", target_id=f.id)
    db.commit()
    return _follow_up_out(f, utcnow().date())
