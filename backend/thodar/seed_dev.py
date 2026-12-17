"""Create SYNTHETIC demo data for local development. Development only.

    set THODAR_ENV=development
    python -m thodar.seed_dev

- Refuses to run unless THODAR_ENV=development, and refuses to seed a
  database that already has users (it never deletes or overwrites anything).
- Passwords are random per run, unless THODAR_DEV_PASSWORD (>= 10 chars) is
  set to share one demo password. They are printed and written to
  backend/var/dev_credentials.txt (git-ignored), never stored in code.
- Accounts are flagged is_dev_account; the app will not start with
  THODAR_ENV=production while any such account exists.

Every person, hospital and value below is invented.
"""
from __future__ import annotations

import os
import secrets
import sys
from datetime import date, timedelta

from sqlalchemy import select

from .config import VAR_DIR, load_settings
from .db import Base, make_engine, make_sessionmaker, utcnow
from .models import (AccessGrant, DataQuality, DataSource, Encounter, EncounterStatus, EncounterType,
                     FollowUp, FollowUpStatus, GrantBasis, GrantRelationship, Hospital, Medication,
                     MedicationEvent, MedicationEventType, MedicationStatus, Observation, Patient, Role,
                     User, Verification)
from .security import MIN_PASSWORD_LENGTH, hash_password


def main() -> int:
    settings = load_settings()
    if settings.env != "development":
        print("seed_dev only runs with THODAR_ENV=development.", file=sys.stderr)
        return 2
    shared = os.environ.get("THODAR_DEV_PASSWORD")
    if shared is not None and len(shared) < MIN_PASSWORD_LENGTH:
        print(f"THODAR_DEV_PASSWORD must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 2

    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    db = make_sessionmaker(engine)()
    if db.scalar(select(User.id).limit(1)):
        print("This database already has users; nothing was changed. "
              f"Existing demo credentials: {VAR_DIR / 'dev_credentials.txt'}", file=sys.stderr)
        return 1

    now, today = utcnow(), date.today()
    creds: list[tuple[str, str, str]] = []

    def user(login, name, role, hospital=None, patient=None):
        pw = shared or secrets.token_urlsafe(12)
        creds.append((login, pw, role.value))
        u = User(login=login, display_name=name, role=role, password_hash=hash_password(pw),
                 hospital_id=hospital.id if hospital else None, patient_id=patient.id if patient else None,
                 is_dev_account=True)
        db.add(u)
        db.flush()
        return u

    h_a = Hospital(name="Riverside Demo Hospital (synthetic)", city="Chennai", state="Tamil Nadu")
    h_b = Hospital(name="Hilltop Demo Clinic (synthetic)", city="Coimbatore", state="Tamil Nadu")
    p1 = Patient(given_name="Meera", family_name="Demo", date_of_birth=date(1968, 4, 12), sex="female")
    p2 = Patient(given_name="Ravi", family_name="Demo", date_of_birth=date(1979, 9, 3), sex="male")
    db.add_all([h_a, h_b, p1, p2])
    db.flush()

    dr_a = user("dr.asha", "Dr Asha (synthetic)", Role.CLINICIAN, h_a)
    user("dr.vikram", "Dr Vikram (synthetic)", Role.CLINICIAN, h_b)
    user("admin.riverside", "Riverside admin (synthetic)", Role.HOSPITAL_ADMIN, h_a)
    u_p1 = user("patient.meera", "Meera Demo (synthetic)", Role.PATIENT, patient=p1)
    user("patient.ravi", "Ravi Demo (synthetic)", Role.PATIENT, patient=p2)
    carer = user("carer.lakshmi", "Lakshmi (synthetic caregiver)", Role.CAREGIVER)
    p1.created_by_user_id = p2.created_by_user_id = dr_a.id

    # Hospital A registered both patients. Meera has shared her record with
    # Hospital B and with her caregiver; Ravi has shared with nobody.
    for p in (p1, p2):
        db.add(AccessGrant(patient_id=p.id, relationship_type=GrantRelationship.TREATING_HOSPITAL,
                           grantee_hospital_id=h_a.id, basis=GrantBasis.REGISTRATION,
                           granted_by_user_id=dr_a.id, purpose="Registering hospital"))
    db.add(AccessGrant(patient_id=p1.id, relationship_type=GrantRelationship.TREATING_HOSPITAL,
                       grantee_hospital_id=h_b.id, basis=GrantBasis.PATIENT_CONSENT,
                       granted_by_user_id=u_p1.id, purpose="Continuing care at Hilltop"))
    db.add(AccessGrant(patient_id=p1.id, relationship_type=GrantRelationship.CAREGIVER,
                       grantee_user_id=carer.id, basis=GrantBasis.PATIENT_CONSENT,
                       granted_by_user_id=u_p1.id, purpose="Daughter helps with medicines"))

    visit = Encounter(patient_id=p1.id, hospital_id=h_a.id, encounter_type=EncounterType.OUTPATIENT,
                      status=EncounterStatus.FINISHED, started_at=now - timedelta(days=30),
                      ended_at=now - timedelta(days=30, hours=-1), responsible_user_id=dr_a.id,
                      reason="Routine review (synthetic)",
                      clinical_notes="Synthetic note: BP above target at this visit; recheck requested.")
    db.add(visit)
    db.flush()
    for code, value in (("bp_systolic", 152.0), ("bp_diastolic", 96.0), ("heart_rate", 78.0)):
        db.add(Observation(patient_id=p1.id, encounter_id=visit.id, code=code, value_number=value,
                           unit="bpm" if code == "heart_rate" else "mmHg", observed_at=visit.started_at,
                           source=DataSource.CLINICIAN_ENTERED, quality=DataQuality.VALID,
                           verification=Verification.VERIFIED, recorded_by_user_id=dr_a.id))
    med = Medication(patient_id=p1.id, name="Amlodipine (synthetic record)", dose="5 mg", frequency="once daily",
                     route="oral", prescribing_encounter_id=visit.id, prescriber_user_id=dr_a.id,
                     hospital_id=h_a.id, start_date=(now - timedelta(days=30)).date(),
                     status=MedicationStatus.ACTIVE, source=DataSource.CLINICIAN_ENTERED,
                     verification=Verification.VERIFIED, created_by_user_id=dr_a.id)
    db.add(med)
    db.flush()
    db.add(MedicationEvent(medication_id=med.id, patient_id=p1.id, event_type=MedicationEventType.PRESCRIBED,
                           occurred_at=visit.started_at, recorded_by_user_id=dr_a.id,
                           source=DataSource.CLINICIAN_ENTERED, verification=Verification.VERIFIED))
    for days_ago, kind in ((3, MedicationEventType.PATIENT_REPORTED_TAKEN),
                           (2, MedicationEventType.PATIENT_REPORTED_MISSED),
                           (1, MedicationEventType.PATIENT_REPORTED_TAKEN)):
        db.add(MedicationEvent(medication_id=med.id, patient_id=p1.id, event_type=kind,
                               occurred_at=now - timedelta(days=days_ago), recorded_by_user_id=u_p1.id,
                               source=DataSource.PATIENT_REPORTED, verification=Verification.UNVERIFIED))
    db.add(FollowUp(patient_id=p1.id, encounter_id=visit.id, description="Repeat blood pressure measurement",
                    responsible_hospital_id=h_a.id, responsible_user_id=dr_a.id,
                    due_date=today - timedelta(days=14), status=FollowUpStatus.REQUESTED,
                    created_by_user_id=dr_a.id))
    db.commit()

    VAR_DIR.mkdir(parents=True, exist_ok=True)
    lines = ["# THODAR development credentials (SYNTHETIC demo accounts; local only; do not share or commit)",
             "# login, password, role"] + [f"{l}, {p}, {r}" for l, p, r in creds]
    (VAR_DIR / "dev_credentials.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nSaved to {VAR_DIR / 'dev_credentials.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
