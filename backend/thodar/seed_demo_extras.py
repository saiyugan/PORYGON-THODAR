"""Add revised-brief demo data to the EXISTING synthetic patient Meera
(development only; never deletes rows). Safe to re-run: items that already
exist are skipped, so an interrupted run can simply be repeated.

    set THODAR_ENV=development
    python -m thodar.seed_demo_extras [--hours 8]

Adds: an allergy and a diagnosis entered by Dr Asha, a self-reported
condition, a synthetic lab document, a SIMULATOR wearable registered `hours`
ago, simulated readings for those hours (a 15-minute gap and a disconnection
every third hour), a symptom and a missed-dose report, then runs the hourly
report job once. The device key goes to backend/var/dev_devices.txt
(git-ignored) so tools/simulate_wearable.py can keep sending live data.

Run it with the backend STOPPED: it opens the database directly.
"""
from __future__ import annotations

import argparse
import base64
import importlib.util
import sys
import warnings
from datetime import timedelta

from sqlalchemy import select

from .config import BACKEND_DIR, VAR_DIR, load_settings
from .db import utcnow
from .models import Allergy, Device, DeviceStatus, Document, MedicalCondition, Medication, MedicationEvent, Observation, User
from .security import new_session_token, token_digest

warnings.filterwarnings("ignore", message=".*httpx2.*")
SERIAL = "SIM-MEERA-01"
LAB_TEXT = """SYNTHETIC DEMO DOCUMENT - not a real patient or laboratory
Riverside Demo Hospital (synthetic) - Lipid profile
Total cholesterol 212 mg/dL, LDL 138 mg/dL, HDL 44 mg/dL, Triglycerides 150 mg/dL
Reported for demonstration of document access in THODAR only.
"""


def _simulator():
    spec = importlib.util.spec_from_file_location("simulate_wearable", BACKEND_DIR / "tools" / "simulate_wearable.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=8)
    a = ap.parse_args(argv)
    if not 1 <= a.hours <= 72:
        ap.error("--hours must be between 1 and 72")
    settings = load_settings()
    if settings.env != "development":
        print("seed_demo_extras only runs with THODAR_ENV=development.", file=sys.stderr)
        return 2
    creds_file = VAR_DIR / "dev_credentials.txt"
    if not creds_file.exists():
        print("Run python -m thodar.seed_dev first.", file=sys.stderr)
        return 1
    creds = dict(line.split(", ")[:2] for line in creds_file.read_text(encoding="utf-8").splitlines()
                 if line and not line.startswith("#"))

    from fastapi.testclient import TestClient

    from . import reports
    from .main import create_app

    app = create_app(settings)  # scheduler not started: no lifespan without `with`
    client = TestClient(app)
    db = app.state.sessionmaker()
    meera_user = db.scalar(select(User).where(User.login == "patient.meera"))
    if meera_user is None or meera_user.patient_id is None:
        print("Patient account patient.meera not found; nothing changed.", file=sys.stderr)
        return 1
    pid = meera_user.patient_id

    def login(name):
        r = client.post("/auth/login", json={"login": name, "password": creds[name]})
        r.raise_for_status()
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    asha, meera = login("dr.asha"), login("patient.meera")
    now = utcnow()

    def ok(r):
        if r.status_code >= 300:
            raise SystemExit(f"Request failed: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else None

    def exists(model, **kw):
        return db.scalar(select(model.id).filter_by(patient_id=pid, **kw).limit(1)) is not None

    if not exists(Allergy, substance="Sulfonamide antibiotics (synthetic)"):
        ok(client.post(f"/patients/{pid}/allergies", headers=asha, json={
            "substance": "Sulfonamide antibiotics (synthetic)", "reaction": "Hives", "severity": "moderate",
            "notes": "Synthetic demo entry."}))
    if not exists(MedicalCondition, name="Hypertension (synthetic)"):
        ok(client.post(f"/patients/{pid}/conditions", headers=asha, json={
            "name": "Hypertension (synthetic)", "status": "active", "onset_date": "2024-06-01",
            "notes": "Synthetic demo diagnosis; BP above target at last visit."}))
    if not exists(MedicalCondition, name="Seasonal allergic rhinitis (self-reported, synthetic)"):
        ok(client.post(f"/patients/{pid}/conditions", headers=meera, json={
            "name": "Seasonal allergic rhinitis (self-reported, synthetic)", "status": "historical"}))
    if not exists(Document, title="Lipid profile (synthetic)"):
        ok(client.post(f"/patients/{pid}/documents", headers=asha, json={
            "title": "Lipid profile (synthetic)", "category": "lab_report", "document_date": (now - timedelta(days=30)).date().isoformat(),
            "content_type": "text/plain", "content_base64": base64.b64encode(LAB_TEXT.encode()).decode()}))

    row = db.scalar(select(Device).where(Device.patient_id == pid, Device.serial == SERIAL, Device.status == DeviceStatus.ACTIVE))
    if row is None:
        dev = ok(client.post(f"/patients/{pid}/devices", headers=meera, json={
            "serial": SERIAL, "kind": "simulator", "label": "THODAR wearable (simulator)"}))
        key = dev["device_key"]
        row = db.get(Device, dev["id"])
        row.registered_at = now - timedelta(hours=a.hours, minutes=5)  # pretend it was registered earlier
    else:
        # Dev-only key rotation: only the key's hash is stored, so an interrupted
        # earlier run left no usable key. Same device, same patient, new key.
        key = new_session_token()
        row.key_hash = token_digest(key)
    db.commit()
    db.expire_all()
    start_hours = min(a.hours, (now - row.registered_at).total_seconds() / 3600 - 0.05)

    sim = _simulator()

    def send(_base, key, body):
        return ok(client.post("/ingest", headers={"X-Thodar-Device-Key": key}, json=body))

    already = db.scalar(select(Observation.id).where(Observation.device_id == row.id).limit(1)) is not None
    totals = ("readings already present; skipped" if already else
              sim.backfill("", key, SERIAL, start_hours, 30, 3, seed=7, now=now, send=send))

    med = db.scalar(select(Medication).where(Medication.patient_id == pid))
    has_reports = db.scalar(select(MedicationEvent.id).where(MedicationEvent.patient_id == pid,
                                                              MedicationEvent.note == "Forgot evening dose (synthetic)").limit(1))
    if med is not None and not has_reports:
        ok(client.post(f"/patients/{pid}/medications/{med.id}/events", headers=meera, json={
            "event_type": "patient_reported_taken", "occurred_at": (now - timedelta(hours=a.hours - 1, minutes=50)).isoformat()}))
        ok(client.post(f"/patients/{pid}/medications/{med.id}/events", headers=meera, json={
            "event_type": "patient_reported_missed", "occurred_at": (now - timedelta(hours=2, minutes=40)).isoformat(),
            "note": "Forgot evening dose (synthetic)"}))
    if not db.scalar(select(Observation.id).where(Observation.patient_id == pid,
                                                  Observation.value_text == "Mild headache (synthetic)").limit(1)):
        ok(client.post(f"/patients/{pid}/observations", headers=meera, json={
            "code": "symptom", "value_text": "Mild headache (synthetic)", "observed_at": (now - timedelta(hours=3, minutes=15)).isoformat()}))

    stats = reports.run(db, now=now)
    db.close()
    app.state.engine.dispose()

    (VAR_DIR / "dev_devices.txt").write_text(
        "# THODAR simulator device for synthetic patient Meera (local only; do not share or commit)\n"
        f"serial, {SERIAL}\nkey, {key}\n", encoding="utf-8")
    print(f"Added to Meera's record: allergy, 2 conditions, 1 document, simulator {SERIAL}.")
    print(f"Simulated readings: {totals}. Hourly reports: {stats}.")
    print(f"Device key saved to {VAR_DIR / 'dev_devices.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
