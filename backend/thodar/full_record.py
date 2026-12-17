"""Assemble one patient's complete THODAR record from the shared tables.

Used by the public QR page and the patient app, so both show the same record
from the same database (no second copy of patient data).

Hospital encounter `clinical_notes` are NOT included: Phase 1 made them
clinician-only, and the revised brief does not lift that rule. Everything
else in the record is included. See docs/thodar_revised_architecture.md.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .models import (AccessGrant, Allergy, Device, Document, Encounter, FollowUp, Hospital, HourlyReport,
                     MedicalCondition, Medication, Observation, Patient, User)
from .reports import WEARABLE_SOURCES
from .models import MedicationReason, ReasonOrigin, Referral
from .ver import service as ver_service

MAX_READINGS = 500   # newest wearable readings shown inline; older ones stay in hourly reports


def build(db: Session, patient: Patient) -> dict:
    pid = patient.id
    hospitals = {h.id: h.name for h in db.scalars(select(Hospital))}
    names = dict(db.execute(select(User.id, User.display_name)).all())

    def who(uid):
        return names.get(uid) if uid else None

    encounters = list(db.scalars(select(Encounter).where(Encounter.patient_id == pid).order_by(Encounter.started_at.desc())))
    meds = list(db.scalars(select(Medication).where(Medication.patient_id == pid)
                           .options(selectinload(Medication.events)).order_by(Medication.created_at.desc())))
    obs = list(db.scalars(select(Observation).where(Observation.patient_id == pid).order_by(Observation.observed_at.desc())))
    wearable = [o for o in obs if o.source in WEARABLE_SOURCES]
    other_obs = [o for o in obs if o.source not in WEARABLE_SOURCES]
    conds_by_id = {c.id: c.name for c in db.scalars(select(MedicalCondition).where(MedicalCondition.patient_id == pid))}
    obs_by_id = {o.id: o.value_text for o in obs}
    reasons_by_med: dict = {}
    for r in db.scalars(select(MedicationReason).where(MedicationReason.patient_id == pid).order_by(MedicationReason.recorded_at)):
        if r.origin != ReasonOrigin.RECORDED or r.verification == "entered_in_error":
            continue  # AI suggestions and rejected links are not part of the record
        reasons_by_med.setdefault(r.medication_id, []).append({
            "relation": ver_service._v(r.relation), "category": ver_service._v(r.category) if r.category else None,
            "about": conds_by_id.get(r.condition_id) or obs_by_id.get(r.observation_id) or r.reason_text,
            "text": r.reason_text, "source": ver_service._v(r.source), "verification": ver_service._v(r.verification),
            "hospital": hospitals.get(r.hospital_id), "recorded_by": who(r.recorded_by_user_id), "recorded_at": r.recorded_at})
    findings = [ver_service.finding_view(f) for f in ver_service.evaluate(db, pid) if f.active]
    reports = list(db.scalars(select(HourlyReport).where(HourlyReport.patient_id == pid).order_by(HourlyReport.window_start.desc())))
    latest_times = [t for t in [patient.updated_at] + [e.created_at for e in encounters] + [o.recorded_at for o in obs]
                    + [m.updated_at for m in meds] + [r.generated_at for r in reports[:1]] if t]

    return {
        "patient": {
            "id": pid, "given_name": patient.given_name, "family_name": patient.family_name,
            "date_of_birth": patient.date_of_birth, "sex": patient.sex, "record_status": patient.record_status.value,
            "is_synthetic": patient.is_synthetic, "utc_offset_minutes": patient.utc_offset_minutes,
            "created_at": patient.created_at,
        },
        "last_updated": max(latest_times) if latest_times else None,
        "allergies": [{
            "substance": a.substance, "reaction": a.reaction, "severity": a.severity.value, "notes": a.notes,
            "source": a.source.value, "verification": a.verification.value, "recorded_at": a.recorded_at,
            "recorded_by": who(a.recorded_by_user_id),
        } for a in db.scalars(select(Allergy).where(Allergy.patient_id == pid).order_by(Allergy.recorded_at.desc()))],
        "conditions": [{
            "name": c.name, "status": c.status.value, "onset_date": c.onset_date, "notes": c.notes,
            "source": c.source.value, "verification": c.verification.value, "recorded_at": c.recorded_at,
            "recorded_by": who(c.recorded_by_user_id),
        } for c in db.scalars(select(MedicalCondition).where(MedicalCondition.patient_id == pid)
                              .order_by(MedicalCondition.recorded_at.desc()))],
        "medications": [{
            "id": m.id, "name": m.name, "dose": m.dose, "frequency": m.frequency, "route": m.route, "status": m.status.value,
            "start_date": m.start_date, "end_date": m.end_date, "source": m.source.value,
            "verification": m.verification.value, "prescriber": who(m.prescriber_user_id) or m.prescriber_name_text,
            "hospital": hospitals.get(m.hospital_id),
            "events": [{"event_type": e.event_type.value, "occurred_at": e.occurred_at, "source": e.source.value,
                        "verification": e.verification.value, "note": e.note, "recorded_by": who(e.recorded_by_user_id)}
                       for e in sorted(m.events, key=lambda e: e.occurred_at)],
            "reasons": reasons_by_med.get(m.id, []),
        } for m in meds],
        "referrals": [{
            "from": hospitals.get(r.from_hospital_id), "to": hospitals.get(r.to_hospital_id), "reason": r.reason,
            "status": ver_service._v(r.status), "created_at": r.created_at, "created_by": who(r.created_by_user_id),
            "updated_at": r.updated_at, "outcome_note": r.outcome_note,
        } for r in db.scalars(select(Referral).where(Referral.patient_id == pid).order_by(Referral.created_at.desc()))],
        "ver_findings": [{k: f[k] for k in ("detector", "title", "explanation", "status", "review_note", "rule_version",
                                              "first_generated_at")} | {"chain": f["evidence"]["chain"],
                                                                       "unverified": f["evidence"]["unverified"]}
                         for f in findings],
        "encounters": [{
            "hospital": hospitals.get(e.hospital_id), "encounter_type": e.encounter_type.value, "status": e.status.value,
            "started_at": e.started_at, "ended_at": e.ended_at, "responsible_clinician": who(e.responsible_user_id),
            "reason": e.reason, "has_clinician_only_notes": e.clinical_notes is not None,
        } for e in encounters],
        "follow_ups": [{
            "description": f.description, "status": f.status.value, "due_date": f.due_date,
            "requested_by_hospital": hospitals.get(f.responsible_hospital_id), "resolution_note": f.resolution_note,
            "resolved_at": f.resolved_at, "created_at": f.created_at,
        } for f in db.scalars(select(FollowUp).where(FollowUp.patient_id == pid).order_by(FollowUp.created_at.desc()))],
        "documents": [{
            "id": d.id, "title": d.title, "category": d.category.value, "document_date": d.document_date,
            "content_type": d.content_type, "size_bytes": d.size_bytes, "source": d.source.value,
            "verification": d.verification.value, "uploaded_at": d.uploaded_at,
        } for d in db.scalars(select(Document).where(Document.patient_id == pid).order_by(Document.uploaded_at.desc()))],
        "observations": [{
            "code": o.code, "value_number": o.value_number, "value_text": o.value_text, "unit": o.unit,
            "observed_at": o.observed_at, "source": o.source.value, "verification": o.verification.value,
        } for o in other_obs],
        "wearable_readings": [{
            "code": o.code, "value": o.value_number, "unit": o.unit, "observed_at": o.observed_at,
            "quality": o.quality.value, "source": o.source.value,
        } for o in wearable[:MAX_READINGS]],
        "wearable_readings_total": len(wearable),
        "devices": [{
            "serial": d.serial, "kind": d.kind.value, "label": d.label, "status": d.status.value,
            "registered_at": d.registered_at, "deregistered_at": d.deregistered_at, "last_seen_at": d.last_seen_at,
            "last_status": d.last_status,
        } for d in db.scalars(select(Device).where(Device.patient_id == pid).order_by(Device.registered_at.desc()))],
        "hourly_reports": [{
            "id": r.id, "window_start": r.window_start, "window_end": r.window_end, "generated_at": r.generated_at,
            "status": r.status.value, "revision": r.revision, "measurement_count": r.measurement_count,
        } for r in reports],
        "shared_with_hospitals": sorted({hospitals.get(g.grantee_hospital_id) for g in db.scalars(
            select(AccessGrant).where(AccessGrant.patient_id == pid, AccessGrant.status == "active",
                                      AccessGrant.grantee_hospital_id.is_not(None))) if hospitals.get(g.grantee_hospital_id)}),
    }
