"""Medical history (conditions), allergies, documents, hourly reports and the
patient's own view of their complete record. Same permission rules as the
rest of the record: access via patients.permissions; provenance set here."""
from __future__ import annotations

import base64
import binascii
import hashlib
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, full_record
from ..deps import current_user, get_db
from ..models import (Allergy, DataSource, Document, HourlyReport, MedicalCondition, Patient, User,
                      Verification)
from ..permissions import Access, reporter_source, require_access
from ..reports import report_view
from ..schemas import (AllergyCreateIn, AllergyOut, ConditionCreateIn, ConditionOut, DocumentCreateIn,
                       DocumentOut, ItemList, as_list)
from .clinical import _encounter_for

router = APIRouter(tags=["medical history, documents, hourly reports"])
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024


def _provenance(level: Access) -> tuple[DataSource, Verification]:
    if level == Access.CLINICIAN:
        return DataSource.CLINICIAN_ENTERED, Verification.VERIFIED
    return reporter_source(level), Verification.UNVERIFIED


# ------------------------------------------------------------------ conditions

@router.post("/patients/{patient_id}/conditions", response_model=ConditionOut, status_code=201)
def create_condition(patient_id: str, body: ConditionCreateIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "condition.create", (Access.SELF, Access.CAREGIVER, Access.CLINICIAN))
    _encounter_for(db, user, level, patient_id, body.encounter_id)
    source, verification = _provenance(level)
    c = MedicalCondition(patient_id=patient_id, source=source, verification=verification,
                         recorded_by_user_id=user.id, **body.model_dump())
    db.add(c)
    db.flush()
    audit.record(db, user, "condition.create", patient_id=patient_id, target_type="condition", target_id=c.id)
    db.commit()
    return c


@router.get("/patients/{patient_id}/conditions", response_model=ItemList[ConditionOut])
def list_conditions(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "condition.list")
    items = list(db.scalars(select(MedicalCondition).where(MedicalCondition.patient_id == patient_id)
                            .order_by(MedicalCondition.recorded_at.desc())))
    audit.record(db, user, "condition.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return as_list(items)


# ------------------------------------------------------------------- allergies

@router.post("/patients/{patient_id}/allergies", response_model=AllergyOut, status_code=201)
def create_allergy(patient_id: str, body: AllergyCreateIn, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "allergy.create")
    source, verification = _provenance(level)
    a = Allergy(patient_id=patient_id, source=source, verification=verification, recorded_by_user_id=user.id,
                **body.model_dump())
    db.add(a)
    db.flush()
    audit.record(db, user, "allergy.create", patient_id=patient_id, target_type="allergy", target_id=a.id)
    db.commit()
    return a


@router.get("/patients/{patient_id}/allergies", response_model=ItemList[AllergyOut])
def list_allergies(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "allergy.list")
    items = list(db.scalars(select(Allergy).where(Allergy.patient_id == patient_id).order_by(Allergy.recorded_at.desc())))
    audit.record(db, user, "allergy.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return as_list(items)


# ------------------------------------------------------------------- documents

def document_path(request_or_settings, doc_id: str) -> Path:
    settings = getattr(getattr(request_or_settings, "app", None), "state", None)
    settings = settings.settings if settings is not None else request_or_settings
    return Path(settings.documents_dir) / doc_id


def document_response(path: Path, doc: Document) -> Response:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise HTTPException(404, "The document file is missing on the server.") from None
    if hashlib.sha256(data).hexdigest() != doc.sha256:
        raise HTTPException(409, "The stored document does not match its checksum.")
    return Response(data, media_type=doc.content_type, headers={
        "Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"})


@router.post("/patients/{patient_id}/documents", response_model=DocumentOut, status_code=201)
def upload_document(patient_id: str, body: DocumentCreateIn, request: Request, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    level = require_access(db, user, patient_id, "document.create")
    try:
        data = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "content_base64 is not valid base64.") from None
    if not data or len(data) > MAX_DOCUMENT_BYTES:
        raise HTTPException(422, "Documents must be between 1 byte and 5 MB.")
    source, verification = _provenance(level)
    doc = Document(patient_id=patient_id, title=body.title, category=body.category, document_date=body.document_date,
                   content_type=body.content_type, size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                   source=source, verification=verification, uploaded_by_user_id=user.id)
    db.add(doc)
    db.flush()
    path = document_path(request, doc.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    audit.record(db, user, "document.create", patient_id=patient_id, target_type="document", target_id=doc.id)
    db.commit()
    return doc


@router.get("/patients/{patient_id}/documents", response_model=ItemList[DocumentOut])
def list_documents(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "document.list")
    items = list(db.scalars(select(Document).where(Document.patient_id == patient_id).order_by(Document.uploaded_at.desc())))
    audit.record(db, user, "document.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return as_list(items)


@router.get("/patients/{patient_id}/documents/{document_id}/content")
def get_document(patient_id: str, document_id: str, request: Request, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "document.view")
    doc = db.get(Document, document_id)
    if doc is None or doc.patient_id != patient_id:
        raise HTTPException(404, "Document not found for this patient.")
    audit.record(db, user, "document.view", patient_id=patient_id, target_type="document", target_id=doc.id)
    db.commit()
    return document_response(document_path(request, doc.id), doc)


# -------------------------------------------------------------- hourly reports

@router.get("/patients/{patient_id}/hourly-reports")
def list_reports(patient_id: str, limit: int = 168, before: str | None = None, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    """Newest first. `before` (ISO time) pages back through history."""
    require_access(db, user, patient_id, "hourly_report.list")
    q = select(HourlyReport).where(HourlyReport.patient_id == patient_id)
    if before:
        from datetime import datetime
        try:
            q = q.where(HourlyReport.window_start < datetime.fromisoformat(before.replace("Z", "+00:00")))
        except ValueError:
            raise HTTPException(422, "before must be an ISO 8601 time.") from None
    rows = list(db.scalars(q.order_by(HourlyReport.window_start.desc()).limit(max(1, min(limit, 1000)))))
    audit.record(db, user, "hourly_report.list", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    items = [{k: v for k, v in report_view(r).items() if k != "summary"} | {
        "data_quality_note": report_view(r)["summary"]["data_quality"]["note"]} for r in rows]
    return {"items": items, "count": len(items)}


@router.get("/patients/{patient_id}/hourly-reports/{report_id}")
def get_report(patient_id: str, report_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "hourly_report.view")
    rep = db.get(HourlyReport, report_id)
    if rep is None or rep.patient_id != patient_id:
        raise HTTPException(404, "Hourly report not found for this patient.")
    audit.record(db, user, "hourly_report.view", patient_id=patient_id, target_type="hourly_report", target_id=rep.id)
    db.commit()
    return report_view(rep, db, with_readings=True)


# ------------------------------------------------------- the patient's full record

@router.get("/patients/{patient_id}/full-record")
def get_full_record(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The same complete record the QR page shows. Patient and caregiver only;
    clinicians use the per-section endpoints (which include clinical notes)."""
    require_access(db, user, patient_id, "full_record.view", (Access.SELF, Access.CAREGIVER))
    audit.record(db, user, "full_record.view", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return full_record.build(db, db.get(Patient, patient_id))
