"""Patient records: create, list (only what the user may see), retrieve."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..deps import current_user, get_db, require_role
from ..models import AccessGrant, GrantBasis, GrantRelationship, Patient, Role, User
from ..permissions import require_access, visible_patient_ids
from ..schemas import ItemList, PatientCreateIn, PatientOut, as_list

router = APIRouter(tags=["patients"])


@router.post("/patients", response_model=PatientOut, status_code=201)
def create_patient(body: PatientCreateIn, user: User = Depends(require_role(Role.CLINICIAN)),
                   db: Session = Depends(get_db)):
    """Register a patient. The registering hospital gets access automatically
    (basis: registration); other hospitals need the patient's consent."""
    if not user.hospital_id:
        # The registration grant would point at no hospital and orphan the record.
        raise HTTPException(403, "Your account is not linked to a hospital, so it cannot register patients.")
    patient = Patient(**body.model_dump(), created_by_user_id=user.id)
    db.add(patient)
    db.flush()
    db.add(AccessGrant(patient_id=patient.id, relationship_type=GrantRelationship.TREATING_HOSPITAL,
                       grantee_hospital_id=user.hospital_id, basis=GrantBasis.REGISTRATION,
                       granted_by_user_id=user.id, purpose="Registering hospital"))
    audit.record(db, user, "patient.create", patient_id=patient.id, target_type="patient", target_id=patient.id)
    db.commit()
    return patient


@router.get("/patients", response_model=ItemList[PatientOut])
def list_patients(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = visible_patient_ids(db, user)
    patients = list(db.scalars(select(Patient).where(Patient.id.in_(ids))
                               .order_by(Patient.family_name, Patient.given_name))) if ids else []
    audit.record(db, user, "patient.list")
    db.commit()
    return as_list(patients)


@router.get("/patients/{patient_id}", response_model=PatientOut)
def get_patient(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "patient.view")
    audit.record(db, user, "patient.view", patient_id=patient_id, target_type="patient", target_id=patient_id)
    db.commit()
    return db.get(Patient, patient_id)
