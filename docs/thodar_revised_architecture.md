# THODAR revised architecture: wearable ownership, QR full record, hourly reports

Implemented on 17 Dec 2026 on top of the Phase 1/2 backend. One patient identity, one database.

```
four rings → wrist unit (Shreehan, independent)        software simulator (tools/simulate_wearable.py)
                    \                                   /
                     POST /ingest  (device key, docs/thodar_device_contract.md)
                                     │
             THODAR backend (FastAPI + SQLite, backend/, 127.0.0.1:8770)
   patients · devices · observations (+device readings) · medications/events · allergies · conditions
   documents · encounters · follow-ups · access grants · audit · qr_access · hourly_reports
        │                         │                               │
 hourly report scheduler    /app  patient & caregiver web app      /r/<token>  public QR full-record page
 (in-process, DB-driven)    (record, Hourly Health Reports,        (no login; record + reports + documents)
                             wearable, QR, symptom/dose reports)
        │
 desktop hospital dashboard (Electron, signed-in clinicians, grant-based access) — same API, same record
```

## Decisions

| Decision | Reason |
|---|---|
| Wearable readings are rows in the existing `observations` table, with `device_id` and a unique `ingest_key` | One record, no parallel data store. Raw readings are kept independently of report summaries. |
| `hourly_reports` stores the summary plus data-quality JSON, unique on `(patient_id, window_start)` | Idempotent generation; reports persist. Raw readings are referenced by time window, not copied. |
| The scheduler is a background task in the backend process. Every 60 s it runs `reports.run(now)`, which looks for missing windows in the database | No in-memory progress: restarts catch up automatically. The unique index prevents duplicates even with two runs at once. |
| Windows are whole **UTC** hours, shown in the patient's offset (default IST, UTC+05:30, so 10:30–11:30 IST) | A single unambiguous rule. India's offset is a half hour, so IST labels end in :30. |
| Reports cover every hour in which the patient had a registered device | "Each hour receives its own report", including hours with no data, which are reported as `no_data`. |
| Late data: if anything in a window is recorded after its report, and the window ended less than 7 days ago, the report is rebuilt in place (`revision + 1`) | No duplicate or conflicting reports. Older late data still appears in the full record. Data recorded while the job itself is running also triggers one rebuild; that is conservative and harmless. |
| Catch-up is limited to 168 windows per patient per run | A long outage is worked off over several runs, not in one blocking run. |
| QR = a 256-bit random token in the URL (`/r/<token>`), stored in `qr_access`; one active per patient; regenerate and revoke | Possession of the link is the access mechanism, as approved. The record is never put in the QR image. |
| The QR page is server-rendered HTML with no JavaScript, `no-store`, `noindex` and `no-referrer`; every visit is audited as `qr_link` and visible in the patient's access history | Works on any phone browser. The patient can see when their link was used. |
| Clinician-only encounter notes are **not** on the QR page (the page says that they exist) | Phase 1 rule: hospital clinical notes are not shown to patients or caregivers. The revised brief does not lift it explicitly. **Team decision needed** if they should be included. |
| Only the patient creates or revokes the QR and registers devices | The patient owns the wearable and the record link. |
| A device key is shown once and stored only as SHA-256; `simulator` devices always produce `simulated` data | Simulated data can never pass as a measurement. |
| Add-only migration (`thodar/migrate.py`) runs at start-up | The existing dev database was upgraded with no data loss (verified on a copy first; backup in `C:\Users\9a34s\khacks-backups\thodar-db\`). |
| Documents are stored as files in `backend/var/documents/<id>` with a SHA-256 check, accepting PDF, PNG, JPEG and plain text up to 5 MB | Simple, local and verifiable. A link is only shown for documents that can be opened. |

## Things the team must know

- **Phones cannot reach the QR link yet.** The server is bound to 127.0.0.1, and the QR encodes `THODAR_PUBLIC_BASE_URL` (default `http://127.0.0.1:8770`). Making it work on real phones needs:
  - running with `--host 0.0.0.0` (or behind a reverse proxy) on the hotspot or LAN;
  - setting `THODAR_PUBLIC_BASE_URL` to the laptop's address;
  - ideally HTTPS.
  
  That exposes the whole API on the network, so the team should decide this deliberately.
- **Open access by design.** Anyone with an active link sees the full record. Revocation is the only control. Under India's DPDP Act this needs explicit, informed patient consent, which the app's warning starts to provide. Treat it as a prototype decision, not a compliance claim.
- **Hardware measurement types are not assumed.** A report's "not received" list contains only types that the patient's devices have actually sent before.
