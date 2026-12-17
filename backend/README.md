# THODAR backend (Phase 1)

The patient-record API that both THODAR sides will use: the hospital dashboard and the patient/caregiver app. It stores who the patient is, their visits to different hospitals, measurements, medications (and what actually happened to them), follow-ups, who may see the record, and who did.

**Synthetic data only. Not a medical device. Local use only (127.0.0.1).** There is no ABDM, ABHA, DigiLocker or FHIR integration. There is no AI in this backend.

## Start it

From `backend\` (PowerShell):

```powershell
$env:THODAR_ENV = "development"
C:\Users\9a34s\khacks-data\venv\Scripts\python.exe -m thodar.seed_dev        # once: synthetic demo data
C:\Users\9a34s\khacks-data\venv\Scripts\python.exe -m uvicorn thodar.main:app --host 127.0.0.1 --port 8770
```

- API docs (try every endpoint in the browser): http://127.0.0.1:8770/docs. Use **Authorize** with a token from `POST /auth/login`.
- Demo logins and passwords are printed by the seed script and saved in `backend\var\dev_credentials.txt`. The passwords are random each time you seed; set `THODAR_DEV_PASSWORD` (10+ characters) first if the team wants one shared demo password.
- The database is `backend\var\thodar.db`. To start again from scratch, stop the server and move that file somewhere else; the seed script never deletes anything.
- Port 8770 was chosen because 8000 is reserved for the local dashboard server (see the Nemotron launcher's CORS list). 8765–8768 belong to the Engine, replay and the ESP32 bridge; 8080 is Nemotron; 8787 is Headroom.
- Do **not** use `--host 0.0.0.0` yet. Opening the API to phones on a hotspot is a later phase, and it needs HTTPS.

Settings: `THODAR_ENV` (development | test | production), `THODAR_DB_URL` (SQLAlchemy URL), `THODAR_SESSION_HOURS` (default 8).

## Test it

```powershell
cd backend
C:\Users\9a34s\khacks-data\venv\Scripts\python.exe -B -m unittest discover -s tests -t .
```

Each test uses a fresh in-memory database and never touches `var\`.

## The demo story in the seed data

Meera (synthetic) visited **Riverside Demo Hospital** 30 days ago:
- Her blood pressure was recorded.
- Amlodipine was prescribed.
- A repeat BP check was requested for two weeks later. It never happened, so it is now **overdue**.

She has shared her record with **Hilltop Demo Clinic** and with her caregiver Lakshmi. When Dr Vikram at Hilltop signs in, he sees Meera, the earlier visit, the medication and the unresolved follow-up. He does **not** see Ravi, who has not shared his record. That is the continuity problem THODAR solves, shown in data.

## Code map

| File | What it does |
|---|---|
| `thodar/main.py` | Builds the app; consistent error format; refuses to start in production if dev accounts exist |
| `thodar/config.py` | `THODAR_*` settings |
| `thodar/db.py` | Database engine, UTC time column type, random ids |
| `thodar/models.py` | Tables and allowed values |
| `thodar/schemas.py` | What the API accepts and returns (unknown fields are rejected) |
| `thodar/security.py` | Password hashing (scrypt) and session tokens |
| `thodar/deps.py` | "Who is calling?": database session, signed-in user, role checks |
| `thodar/permissions.py` | "May they see this patient?" Every record request goes through here |
| `thodar/audit.py` | Writes the audit log |
| `thodar/observation_codes.py` | Accepted measurement types and units (no clinical thresholds) |
| `thodar/routes/*.py` | The endpoints |
| `thodar/seed_dev.py` | Synthetic demo data (development only) |
| `tests/` | Automated tests |

## Design decisions

1. **Separate `backend/` folder and port.** Nothing in `engine/`, `replay/`, `hardware/`, `desktop/` or `dashboard/` changed. Live vitals will reach the record later through a small adapter that reads the existing streams and keeps their `source` label.
2. **Access needs a recorded reason.** A clinician sees a patient only if there is an active *access grant* for their hospital. The registering hospital gets one automatically; any other hospital needs the patient's consent. Caregivers need a grant to them personally. Hospital admins manage staff accounts and see no clinical records. A patient id in the URL is only a lookup key, never permission.
3. **404 instead of 403 for records you may not see**, so ids cannot be probed. Every denial is still written to the audit log.
4. **Provenance is set by the server, not the client.**
   - Patients and caregivers can only add data labelled `patient_reported` or `caregiver_reported`, always `unverified`.
   - Clinicians cannot label data as patient-reported.
   - Simulated or replayed values keep those labels.
5. **Medications have events.** A medication row says what was prescribed (or reported); `medication_events` say what happened: prescribed, dispensed, administered, reported taken, reported missed, discontinued, changed, status unknown. A prescription is never treated as proof of intake.
6. **Overdue is calculated, not stored.** A follow-up is overdue when it is still open and its clinician-set due date has passed.
7. **Internal clinical notes are visible to clinicians only.** Patients and caregivers see the visit reason and a flag saying notes exist.
8. **Passwords** use scrypt with a random salt (Python standard library, no extra package). **Sessions** use random tokens; only their SHA-256 is stored, and logout revokes them.
9. **The audit log stores ids and actions only**, never clinical values. Validation errors never echo submitted values back.
10. **Times are timezone-aware and stored in UTC.** Requests with times that have no timezone are rejected.

## Wearable, QR full record and hourly reports

Design: `docs/thodar_revised_architecture.md`. Device interface: `docs/thodar_device_contract.md`.

- **Patient app:** http://127.0.0.1:8770/app/ (sign in as `patient.meera`). Tabs: My record, Hourly Health Reports, Wearable, QR code, Report.
- **QR page:** `/r/<token>`. It needs no login and shows the complete record, hourly reports and documents. Create, regenerate or revoke the QR in the app.
- **Hourly reports** are generated by the server every minute for completed UTC hours (set `THODAR_REPORTS=off` to disable).
- **Demo data:** with the server **stopped**, run `python -m thodar.seed_demo_extras --hours 8`. It adds to Meera's existing record: an allergy, diagnoses, a lab document, a simulator wearable, 8 hours of simulated readings with gaps, and their reports. It is safe to re-run.
- **Live simulated data:** start the server, then run `python tools\simulate_wearable.py --serial SIM-MEERA-01 --key <key from var\dev_devices.txt>`.
- **Phone end-to-end test** (Edge, phone viewport, DB copy on port 8771): `node e2e\patient_app_qr.mjs`.
- **Phones on the same Wi-Fi** need `--host 0.0.0.0` and `THODAR_PUBLIC_BASE_URL=http://<laptop IP>:8770`. That exposes the API on the network, so agree on it as a team first.

## Vēr (medication reasons and review)

Design, rules and demo walk-through: `docs/thodar_ver.md`. Demo patients: with the server stopped, run `python -m thodar.seed_ver_demo`. Optional Nemotron suggestions use `THODAR_NEMOTRON_URL` (loopback only; `off` disables it). Vēr works without them.

## Clients

- **Desktop hospital dashboard** (Phase 2): the THODAR Records pages in `desktop/`, using the endpoints listed at `/docs`. API gaps found while building it are listed in `docs/thodar_phase2_integration_design.md`.

## Known limitations (Phase 1)

- No login rate limiting or account lockout yet.
- No HTTPS. Loopback use only.
- SQLite with `create_all`. There is no migration tool yet, so schema changes in later phases need care: back up `var\thodar.db` first.
- No delete or correction endpoints yet. `entered_in_error` exists in the data model but has no endpoint.
- Free-text dose and frequency; no medication terminology (coding).
- No reference limits or personal baselines yet (later phase, with cited sources).
- Starlette prints a deprecation notice suggesting `httpx2` for the TestClient. It is harmless; the tests silence it.
