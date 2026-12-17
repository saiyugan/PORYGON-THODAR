"""Vēr demonstration patients (development only, SYNTHETIC, adds once).

    set THODAR_ENV=development
    python -m thodar.seed_ver_demo

Adds a third fictional hospital and clinician, and nine synthetic patients
registered at Riverside and shared with Hilltop and the new hospital, so any
demo clinician can open them. Six cases should produce findings, three are
negative controls that must not. Never edits or deletes existing rows; if the
demo hospital already exists, nothing is changed.

Run with the backend STOPPED. New passwords are appended to
backend/var/dev_credentials.txt (git-ignored).
"""
from __future__ import annotations

import os
import secrets
import sys
from datetime import date, timedelta

from sqlalchemy import select

from .config import VAR_DIR, load_settings
from .db import Base, make_engine, make_sessionmaker, utcnow
from .migrate import upgrade
from .models import (AccessGrant, Encounter, Hospital, MedicalCondition, Medication, MedicationEvent,
                     MedicationReason, Observation, Patient, Role, User)
from .security import hash_password

HOSPITAL_C = "Lakeside Demo Medical College (synthetic)"

# (key, given name, expected detector or None for a negative control, what it shows)
CASES = [
    ("kavya", "Kavya", "cascade", "Amlodipine (Riverside) → ankle swelling → furosemide (Hilltop)"),
    ("gopal", "Gopal", "cascade", "Metoclopramide → tremor → levodopa"),
    ("arjun", "Arjun", "resurrection", "Simvastatin stopped for muscle pain (Riverside), Zocor prescribed at Lakeside"),
    ("lakshmi", "Lakshmi", "false_failure", "Metformin escalated as ineffective after 9 of 28 reported doses missed"),
    ("farhan", "Farhan", "orphan", "Active telmisartan with no recorded reason; patient unsure what it is for"),
    ("deepa", "Deepa", "orphan", "Lisinopril recorded for gestational hypertension, now resolved"),
    ("suresh", None, None, "Control: amlodipine with verified reason, ankle swelling, but no diuretic added"),
    ("priya", None, None, "Control: simvastatin stopped for patient preference, atorvastatin later"),
    ("mohan", None, None, "Control: metformin escalated with every reported dose taken"),
]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    settings = load_settings()
    if settings.env != "development":
        print("seed_ver_demo only runs with THODAR_ENV=development.", file=sys.stderr)
        return 2
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    upgrade(engine)
    db = make_sessionmaker(engine)()
    if db.scalar(select(Hospital.id).where(Hospital.name == HOSPITAL_C)):
        print("Vēr demo data already present; nothing changed.", file=sys.stderr)
        return 1
    asha = db.scalar(select(User).where(User.login == "dr.asha"))
    vikram = db.scalar(select(User).where(User.login == "dr.vikram"))
    if asha is None or vikram is None:
        print("Run python -m thodar.seed_dev first.", file=sys.stderr)
        return 1
    h_a, h_b = db.get(Hospital, asha.hospital_id), db.get(Hospital, vikram.hospital_id)
    h_c = Hospital(name=HOSPITAL_C, city="Madurai", state="Tamil Nadu")
    db.add(h_c)
    db.flush()
    shared = os.environ.get("THODAR_DEV_PASSWORD")
    new_creds = []

    def account(login, name, role, hospital=None, patient=None):
        pw = shared or secrets.token_urlsafe(12)
        new_creds.append(f"{login}, {pw}, {role.value}")
        u = User(login=login, display_name=name, role=role, password_hash=hash_password(pw), is_dev_account=True,
                 hospital_id=hospital.id if hospital else None, patient_id=patient.id if patient else None)
        db.add(u)
        db.flush()
        return u

    chitra = account("dr.chitra", "Dr Chitra (synthetic)", Role.CLINICIAN, h_c)
    now = utcnow()
    day = lambda n: now - timedelta(days=n)  # noqa: E731  (n days ago)
    doctor = {h_a.id: asha, h_b.id: vikram, h_c.id: chitra}

    def patient(key, given, born):
        p = Patient(given_name=given, family_name="Ver-Demo", date_of_birth=born, sex="female" if given in ("Kavya", "Lakshmi", "Deepa", "Priya") else "male",
                    created_by_user_id=asha.id)
        db.add(p)
        db.flush()
        for h in (h_a, h_b, h_c):
            db.add(AccessGrant(patient_id=p.id, relationship_type="treating_hospital", grantee_hospital_id=h.id,
                               basis="registration" if h is h_a else "patient_consent", granted_by_user_id=asha.id,
                               purpose="Synthetic Vēr demonstration"))
        account(f"patient.{key}", f"{given} Ver-Demo (synthetic)", Role.PATIENT, patient=p)
        return p

    def visit(p, hosp, at, reason):
        e = Encounter(patient_id=p.id, hospital_id=hosp.id, encounter_type="outpatient", status="finished", started_at=at,
                      ended_at=at + timedelta(minutes=30), responsible_user_id=doctor[hosp.id].id, reason=reason)
        db.add(e)
        db.flush()
        return e

    def med(p, name, hosp, at, dose=None, status="active"):
        doc = doctor[hosp.id]
        m = Medication(patient_id=p.id, name=name + " (synthetic)", dose=dose, frequency="once daily", route="oral", status=status,
                       prescriber_user_id=doc.id, hospital_id=hosp.id, start_date=at.date(), source="clinician_entered",
                       verification="verified", created_by_user_id=doc.id, created_at=at)
        db.add(m)
        db.flush()
        ev(m, "prescribed", at, doc)
        return m

    def ev(m, kind, at, by, reported=False):
        e = MedicationEvent(medication_id=m.id, patient_id=m.patient_id, event_type=kind, occurred_at=at, recorded_by_user_id=by.id,
                            source="patient_reported" if reported else "clinician_entered",
                            verification="unverified" if reported else "verified", recorded_at=at)
        db.add(e)
        db.flush()
        return e

    def cond(p, name, hosp, at, status="active"):
        c = MedicalCondition(patient_id=p.id, name=name, status=status, source="clinician_entered", verification="verified",
                             recorded_by_user_id=doctor[hosp.id].id, recorded_at=at)
        db.add(c)
        db.flush()
        return c

    def reason(m, relation, hosp, at, by=None, **kw):
        kw.setdefault("source", "clinician_entered")
        kw.setdefault("verification", "verified")
        r = MedicationReason(patient_id=m.patient_id, medication_id=m.id, relation=relation, recorded_at=at,
                             hospital_id=hosp.id if hosp else None, recorded_by_user_id=(by or doctor[hosp.id]).id, **kw)
        db.add(r)
        db.flush()
        return r

    def symptom(p, text, at, user):
        o = Observation(patient_id=p.id, code="symptom", value_text=text, observed_at=at, recorded_at=at,
                        source="patient_reported", verification="unverified", recorded_by_user_id=user.id)
        db.add(o)
        db.flush()
        return o

    def puser(p):
        return db.scalar(select(User).where(User.patient_id == p.id))

    # 1 Kavya: cascade across hospitals
    p = patient("kavya", "Kavya", date(1961, 3, 9))
    visit(p, h_a, day(120), "Blood pressure review (synthetic)")
    htn = cond(p, "Hypertension (synthetic)", h_a, day(120))
    a = med(p, "Amlodipine", h_a, day(120), "5 mg")
    reason(a, "treats", h_a, day(120), condition_id=htn.id)
    symptom(p, "My ankles have been swollen for two weeks", day(80), puser(p))
    visit(p, h_b, day(60), "Swollen ankles (synthetic)")
    f = med(p, "Furosemide", h_b, day(60), "20 mg")
    reason(f, "treats", h_b, day(60), reason_text="Ankle swelling")

    # 2 Gopal: metoclopramide -> tremor -> levodopa
    p = patient("gopal", "Gopal", date(1950, 8, 21))
    mc = med(p, "Metoclopramide", h_a, day(200), "10 mg")
    reason(mc, "treats", h_a, day(200), reason_text="Nausea")
    symptom(p, "Shaking hands (tremor) since last month", day(150), puser(p))
    lv = med(p, "Levodopa", h_c, day(120), "100 mg")
    reason(lv, "treats", h_c, day(120), reason_text="Tremor")

    # 3 Arjun: resurrection at another hospital, brand name
    p = patient("arjun", "Arjun", date(1966, 11, 2))
    lip = cond(p, "Raised cholesterol (synthetic)", h_a, day(300))
    s = med(p, "Simvastatin", h_a, day(300), "20 mg", status="discontinued")
    reason(s, "treats", h_a, day(300), condition_id=lip.id)
    stop = ev(s, "discontinued", day(240), asha)
    reason(s, "stopped_because", h_a, day(240), category="adverse_effect", medication_event_id=stop.id, reason_text="muscle pain")
    z = med(p, "Zocor", h_c, day(20), "20 mg")
    reason(z, "treats", h_c, day(20), condition_id=lip.id)

    # 4 Lakshmi: false failure context (9 of 28 reported missed)
    p = patient("lakshmi", "Lakshmi", date(1972, 5, 14))
    dm = cond(p, "Type 2 diabetes (synthetic)", h_a, day(200))
    mf = med(p, "Metformin", h_a, day(200), "500 mg")
    reason(mf, "treats", h_a, day(30), condition_id=dm.id)
    esc = day(5)
    u = puser(p)
    missed_days = {2, 4, 7, 9, 12, 15, 18, 22, 25}
    for i in range(1, 29):
        ev(mf, "patient_reported_missed" if i in missed_days else "patient_reported_taken", esc - timedelta(days=i), u, reported=True)
    ch = ev(mf, "changed", esc, vikram)
    reason(mf, "changed_because", h_b, esc, category="ineffective", medication_event_id=ch.id, reason_text="HbA1c above target")

    # 5 Farhan: orphan, unknown indication
    p = patient("farhan", "Farhan", date(1958, 1, 30))
    t = med(p, "Telmisartan", h_b, day(400), "40 mg")
    reason(t, "reason_unknown", None, day(10), by=puser(p), source="patient_reported", verification="unverified",
           reason_text="Patient is not sure what this medicine is for")

    # 6 Deepa: orphan, linked condition resolved
    p = patient("deepa", "Deepa", date(1990, 7, 7))
    gh = cond(p, "Gestational hypertension (synthetic)", h_a, day(500), status="resolved")
    li = med(p, "Lisinopril", h_a, day(500), "10 mg")
    reason(li, "treats", h_a, day(30), condition_id=gh.id)

    # 7 Suresh (control): swelling but no diuretic, reason verified and recent
    p = patient("suresh", "Suresh", date(1963, 2, 18))
    h7 = cond(p, "Hypertension (synthetic)", h_a, day(100))
    a7 = med(p, "Amlodipine", h_a, day(100), "5 mg")
    reason(a7, "treats", h_a, day(20), condition_id=h7.id)
    symptom(p, "Some ankle swelling in the evenings", day(40), puser(p))

    # 8 Priya (control): statin stopped for preference, different statin later
    p = patient("priya", "Priya", date(1970, 9, 25))
    c8 = cond(p, "Raised cholesterol (synthetic)", h_a, day(300))
    s8 = med(p, "Simvastatin", h_a, day(300), "20 mg", status="discontinued")
    reason(s8, "treats", h_a, day(300), condition_id=c8.id)
    st8 = ev(s8, "discontinued", day(200), asha)
    reason(s8, "stopped_because", h_a, day(200), category="patient_preference", medication_event_id=st8.id, reason_text="Prefers once-weekly review")
    at8 = med(p, "Atorvastatin", h_b, day(100), "10 mg")
    reason(at8, "treats", h_b, day(25), condition_id=c8.id)

    # 9 Mohan (control): escalation with all reported doses taken
    p = patient("mohan", "Mohan", date(1968, 12, 3))
    c9 = cond(p, "Type 2 diabetes (synthetic)", h_a, day(200))
    m9 = med(p, "Metformin", h_a, day(200), "500 mg")
    reason(m9, "treats", h_a, day(30), condition_id=c9.id)
    e9 = day(5)
    u9 = puser(p)
    for i in range(1, 29):
        ev(m9, "patient_reported_taken", e9 - timedelta(days=i), u9, reported=True)
    ch9 = ev(m9, "changed", e9, vikram)
    reason(m9, "changed_because", h_b, e9, category="ineffective", medication_event_id=ch9.id, reason_text="HbA1c above target")

    db.commit()
    creds = VAR_DIR / "dev_credentials.txt"
    with creds.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(new_creds) + "\n")

    from .ver import service
    print("Synthetic Vēr demo patients (SYNTHETIC DATA — NOT CLINICALLY VALIDATED):")
    for key, _given, expected, what in CASES:
        pid = db.scalar(select(User.patient_id).where(User.login == f"patient.{key}"))
        got = sorted({f.detector for f in service.evaluate(db, pid) if f.active})
        print(f"  {key.capitalize():8} expected {expected or 'nothing':14} got {', '.join(got) or 'nothing':28} {what}")
    db.close()
    engine.dispose()
    print(f"Logins appended to {creds} (dr.chitra at {HOSPITAL_C}, patient.<name>).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
