"""Build the ISOLATED THODAR field demonstration database (synthetic only).

    python -m thodar.seed_field_demo --out E:\\THODAR_demo

Creates <out>\\thodar_demo.db (+ documents\\, demo_credentials.txt) from
scratch, then copies it to thodar_demo_pristine.db for resets. Refuses to run
if thodar_demo.db already exists. The development database is never touched.

Story (all fictional): Selvi, 24 weeks pregnant, lives in Kurinji village.
ASHA worker Meena (Kurinji Health Sub-Centre) visits her; Nurse Revathi at
Thenmalai Primary Health Centre registered her pregnancy and recorded the
plan "refer to PHC if headache, blurred vision or swelling is reported".
Muthu (74, no smartphone) is the older-adult case, with a Vēr cascade.
"""
from __future__ import annotations

import argparse
import secrets
import shutil
import sys
import warnings
from datetime import date, timedelta
from pathlib import Path

warnings.filterwarnings("ignore", message=".*httpx2.*")


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=8772, help="port the demo backend will use (for QR links)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dbfile = out / "thodar_demo.db"
    if dbfile.exists():
        print(f"{dbfile} already exists; nothing changed. Use reset_demo to restore the pristine copy.", file=sys.stderr)
        return 1

    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from . import reports
    from .config import Settings
    from .db import utcnow
    from .main import create_app
    from .models import (AccessGrant, Allergy, Device, Encounter, FollowUp, Hospital, MedicalCondition, Medication,
                         MedicationEvent, MedicationReason, Observation, Patient, Role, User)
    from .security import hash_password

    settings = Settings(env="development", database_url=f"sqlite:///{dbfile.as_posix()}", session_hours=8,
                        public_base_url=f"http://127.0.0.1:{a.port}", reports_enabled=False,
                        documents_dir=str(out / "documents"), nemotron_url=None)
    app = create_app(settings)
    db = app.state.sessionmaker()
    now = utcnow()
    day = lambda n: now - timedelta(days=n)  # noqa: E731
    creds = []

    sc = Hospital(name="Kurinji Health Sub-Centre (synthetic)", city="Kurinji village", state="Tamil Nadu")
    phc = Hospital(name="Thenmalai Primary Health Centre (synthetic)", city="Thenmalai", state="Tamil Nadu")
    dh = Hospital(name="Kodai District Hospital (synthetic)", city="Kodai", state="Tamil Nadu")
    db.add_all([sc, phc, dh])
    db.flush()

    def user(login, name, role, hospital=None, patient=None):
        pw = secrets.token_urlsafe(10)
        creds.append((login, pw, role.value, name))
        u = User(login=login, display_name=name, role=role, password_hash=hash_password(pw), is_dev_account=True,
                 hospital_id=hospital.id if hospital else None, patient_id=patient.id if patient else None)
        db.add(u)
        db.flush()
        return u

    asha = user("asha.meena", "Meena — ASHA worker (synthetic)", Role.COMMUNITY_HEALTH_WORKER, sc)
    nurse = user("nurse.revathi", "Nurse Revathi (synthetic)", Role.CLINICIAN, phc)
    doctor = user("dr.ilango", "Dr Ilango (synthetic)", Role.CLINICIAN, dh)

    def patient(given, family, born, sex, registered_at, registered_by, shared_with):
        p = Patient(given_name=given, family_name=family, date_of_birth=born, sex=sex, created_by_user_id=registered_by.id,
                    created_at=day(70))
        db.add(p)
        db.flush()
        db.add(AccessGrant(patient_id=p.id, relationship_type="treating_hospital", grantee_hospital_id=registered_at.id,
                           basis="registration", granted_by_user_id=registered_by.id, purpose="Registering facility"))
        for h in shared_with:
            db.add(AccessGrant(patient_id=p.id, relationship_type="treating_hospital", grantee_hospital_id=h.id,
                               basis="patient_consent", granted_by_user_id=registered_by.id,
                               purpose="Consent recorded at registration (synthetic)"))
        return p

    def enc(p, h, by, at, kind, reason, notes=None):
        e = Encounter(patient_id=p.id, hospital_id=h.id, encounter_type=kind, status="finished", started_at=at,
                      ended_at=at + timedelta(minutes=40), responsible_user_id=by.id, reason=reason, clinical_notes=notes, created_at=at)
        db.add(e)
        db.flush()
        return e

    def obs(p, code, at, by, num=None, text=None, unit=None, source="clinician_entered", verification="verified", e=None):
        o = Observation(patient_id=p.id, code=code, value_number=num, value_text=text, unit=unit, observed_at=at, recorded_at=at,
                        source=source, quality="valid", verification=verification, recorded_by_user_id=by.id,
                        encounter_id=e.id if e else None)
        db.add(o)
        db.flush()
        return o

    def med(p, name, h, by, at, dose, freq):
        m = Medication(patient_id=p.id, name=name, dose=dose, frequency=freq, route="oral", status="active", prescriber_user_id=by.id,
                       hospital_id=h.id, start_date=at.date(), source="clinician_entered", verification="verified",
                       created_by_user_id=by.id, created_at=at)
        db.add(m)
        db.flush()
        db.add(MedicationEvent(medication_id=m.id, patient_id=p.id, event_type="prescribed", occurred_at=at, recorded_at=at,
                               recorded_by_user_id=by.id, source="clinician_entered", verification="verified"))
        return m

    def dose(m, kind, at, by):
        db.add(MedicationEvent(medication_id=m.id, patient_id=m.patient_id, event_type=kind, occurred_at=at, recorded_at=at,
                               recorded_by_user_id=by.id, source="health_worker_recorded", verification="unverified",
                               note="Reported by the patient during an ASHA visit"))

    def treats(m, by, h, at, text, cond=None):
        db.add(MedicationReason(patient_id=m.patient_id, medication_id=m.id, relation="treats", condition_id=cond.id if cond else None,
                                reason_text=text, source="clinician_entered", verification="verified", hospital_id=h.id,
                                recorded_by_user_id=by.id, recorded_at=at))

    def fu(p, h, by, text, due, created):
        db.add(FollowUp(patient_id=p.id, description=text, responsible_hospital_id=h.id, responsible_user_id=by.id, due_date=due,
                        status="requested", created_by_user_id=by.id, created_at=created))

    # ---------------------------------------------------------------- Selvi
    selvi = patient("Selvi", "Kurinji-Demo", date(2000, 4, 18), "female", phc, nurse, [sc, dh])
    reg = enc(selvi, phc, nurse, day(70), "outpatient",
              "Antenatal registration (synthetic). Plan recorded by Nurse Revathi: ASHA to refer to the PHC the same week "
              "if headache, blurred vision, or swelling of the feet or face is reported.",
              notes="Synthetic clinician-only note: first pregnancy; counselled on danger signs.")
    preg = MedicalCondition(patient_id=selvi.id, encounter_id=reg.id, name="Pregnancy — antenatal care (synthetic; about 14 weeks at registration)",
                            status="active", source="clinician_entered", verification="verified", recorded_by_user_id=nurse.id, recorded_at=day(70))
    db.add(preg)
    db.add(Allergy(patient_id=selvi.id, substance="Sulfa medicines (synthetic)", reaction="Rash", severity="moderate",
                   source="clinician_entered", verification="verified", recorded_by_user_id=nurse.id, recorded_at=day(70)))
    db.flush()
    obs(selvi, "bp_systolic", day(70), nurse, 112, unit="mmHg", e=reg)
    obs(selvi, "bp_diastolic", day(70), nurse, 72, unit="mmHg", e=reg)
    obs(selvi, "body_weight", day(70), nurse, 52.5, unit="kg", e=reg)
    ifa = med(selvi, "Iron and folic acid tablets (synthetic record)", phc, nurse, day(70), "1 tablet", "once daily")
    treats(ifa, nurse, phc, day(70), "Antenatal supplementation (as recorded at registration)", preg)
    v1 = enc(selvi, sc, asha, day(28), "community_visit", "Routine home visit (synthetic): no complaints reported; tablets explained.")
    obs(selvi, "symptom", day(28), asha, text="No complaints reported", source="health_worker_recorded", verification="unverified", e=v1)
    for i in range(1, 15):
        dose(ifa, "patient_reported_missed" if i in (3, 8) else "patient_reported_taken", day(i) - timedelta(hours=10), asha)
    fu(selvi, phc, nurse, "Monthly antenatal check at Thenmalai PHC", (now + timedelta(days=6)).date(), day(35))
    fu(selvi, sc, asha, "ASHA home visit around 24 weeks", now.date(), day(28))

    # ---------------------------------------------------------------- other caseload
    anitha = patient("Anitha", "Kurinji-Demo", date(1997, 9, 2), "female", phc, nurse, [sc])
    db.add(MedicalCondition(patient_id=anitha.id, name="Pregnancy — antenatal care (synthetic)", status="active",
                            source="clinician_entered", verification="verified", recorded_by_user_id=nurse.id, recorded_at=day(40)))
    fu(anitha, phc, nurse, "Antenatal check at Thenmalai PHC", (now + timedelta(days=3)).date(), day(30))

    kalai = patient("Kalaivani", "Kurinji-Demo", date(2002, 1, 11), "female", phc, nurse, [sc])
    db.add(MedicalCondition(patient_id=kalai.id, name="Pregnancy — antenatal care (synthetic)", status="active",
                            source="clinician_entered", verification="verified", recorded_by_user_id=nurse.id, recorded_at=day(60)))
    fu(kalai, phc, nurse, "Antenatal appointment at PHC (recorded as missed — please revisit)", (now - timedelta(days=2)).date(), day(20))

    # ---------------------------------------------------------------- Muthu (older adult, Vēr cascade)
    muthu = patient("Muthu", "Kurinji-Demo", date(1952, 6, 30), "male", dh, doctor, [sc, phc])
    htn = MedicalCondition(patient_id=muthu.id, name="Hypertension (synthetic)", status="active", source="clinician_entered",
                           verification="verified", recorded_by_user_id=doctor.id, recorded_at=day(150))
    db.add(htn)
    db.flush()
    enc(muthu, dh, doctor, day(150), "outpatient", "Blood pressure review (synthetic)")
    aml = med(muthu, "Amlodipine (synthetic record)", dh, doctor, day(150), "5 mg", "once daily")
    treats(aml, doctor, dh, day(150), "Hypertension", htn)
    v = enc(muthu, sc, asha, day(90), "community_visit", "Home visit (synthetic): reports swollen ankles for two weeks.")
    obs(muthu, "symptom", day(90), asha, text="Swollen ankles for two weeks", source="health_worker_recorded", verification="unverified", e=v)
    enc(muthu, phc, nurse, day(75), "outpatient", "Swollen ankles (synthetic)")
    fur = med(muthu, "Furosemide (synthetic record)", phc, nurse, day(75), "20 mg", "once daily")
    treats(fur, nurse, phc, day(75), "Ankle swelling")
    fu(muthu, sc, asha, "Monthly home visit: medicines and BP card check", (now + timedelta(days=5)).date(), day(30))

    db.commit()

    # ---------------------------------------------------------------- live features via the real API
    client = TestClient(app)
    pselvi = user("patient.selvi", "Selvi Kurinji-Demo (synthetic)", Role.PATIENT, patient=selvi)
    db.commit()
    pw = {c[0]: c[1] for c in creds}

    def login(name):
        return {"Authorization": "Bearer " + client.post("/auth/login", json={"login": name, "password": pw[name]}).json()["access_token"]}

    hs = login("patient.selvi")
    dev = client.post(f"/patients/{selvi.id}/devices", headers=hs, json={"serial": "SIM-SELVI-01", "kind": "simulator",
                                                                         "label": "THODAR wearable (simulator)"}).json()
    row = db.get(Device, dev["id"])
    row.registered_at = now - timedelta(hours=6, minutes=5)
    db.commit()
    import importlib.util
    spec = importlib.util.spec_from_file_location("sim", Path(__file__).resolve().parent.parent / "tools" / "simulate_wearable.py")
    sim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sim)
    totals = sim.backfill("", dev["device_key"], "SIM-SELVI-01", 6.0, 60, 3, seed=11, now=now,
                          send=lambda _b, k, body: client.post("/ingest", headers={"X-Thodar-Device-Key": k}, json=body).json())
    qr = client.post(f"/patients/{selvi.id}/qr", headers=hs, json={}).json()
    rstats = reports.run(db, now=now)
    db.close()
    app.state.engine.dispose()

    lines = ["# THODAR FIELD DEMO accounts (SYNTHETIC, local demo database only; do not reuse)",
             "# login, password, role, display name"] + [", ".join(c) for c in creds]
    (out / "demo_credentials.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "demo_qr_link.txt").write_text(qr["url"] + "\n", encoding="utf-8")
    (out / "demo_device.txt").write_text(f"serial, SIM-SELVI-01\nkey, {dev['device_key']}\n", encoding="utf-8")
    shutil.copyfile(dbfile, out / "thodar_demo_pristine.db")
    if (out / "documents").exists():
        shutil.copytree(out / "documents", out / "documents_pristine", dirs_exist_ok=True)
    print(f"Demo database: {dbfile}")
    print(f"Simulated wearable readings: {totals}; hourly reports: {rstats}")
    print(f"QR link (works on this computer while the demo backend runs): {qr['url']}")
    print(f"Accounts: {out / 'demo_credentials.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
