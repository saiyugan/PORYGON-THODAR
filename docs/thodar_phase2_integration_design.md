# THODAR Phase 2: monitoring-to-record adapter, personal baselines, API gaps

Status: **design only**. Nothing in this document is implemented yet, except where it says so. The hospital dashboard (Phase 2) shows observations exactly as stored and claims no baseline or alerting capability.

## 1. What the existing streams send (checked in code, 17 Dec 2026)

| Stream | Port | `source` in frames | `quality` values | Notes |
|---|---|---|---|---|
| Engine (`engine/`, locked) | 8765 | `simulated` | `valid` | schema 0.1, 10 Hz, `sequence`, `timestamp_utc`; synthetic values, not a person |
| Replay (`replay/replay_server.py`) | 8766 | `recorded-replay` | per value | public-dataset recordings; historical, not live |
| ESP32 bridge (`hardware/esp32_bridge.py`) | 8768 (out) | `esp32-hardware` | `measured`, `stale`, `rejected`, `missing` | `null` value unless `measured`; no smoothing or carry-forward |

All three use the same frame shape: `measurements.{heart_rate, spo2, temperature, resp_rate}.{value, unit, source, quality}`.

## 2. Adapter design (`integration/monitor_adapter/`, outside `engine/`)

```
engine 8765 / replay 8766 / bridge 8768  --(read-only WebSocket)-->  monitor_adapter
      --(validated batches, service credential)-->  THODAR backend  -->  observations
```

1. **Patient association is explicit, never inferred.** A clinician starts a *monitoring session* for one patient and one encounter, naming the stream: "bridge device esp32-01 → Meera, encounter X, from 14:00". With no active session, the adapter stores nothing. One stream can feed at most one active session, so readings cannot land in the wrong record.
2. **Source mapping keeps provenance.**
   - `simulated` → `simulated`
   - `recorded-replay` → `recorded_replay`
   - `esp32-hardware` + `measured` → `device_measured`
   - Never relabelled. Simulated and replayed data also stay `unverified`.
3. **Validation.** The adapter checks:
   - schema version `0.1`
   - the four known keys and their units (`bpm`, `%`, `degC`, `breaths/min`)
   - that values are finite numbers
   - that the timestamp is parseable UTC and within 5 minutes of the adapter's clock
   
   `null`, `stale`, `rejected` and `missing` values are **not stored**; they are counted in the adapter's status. Malformed frames are dropped and counted, never patched.
4. **Volume.** At 10 Hz, storing every frame would flood the record. Proposal: one stored observation per measurement per 60 s window, holding the **median** of the valid samples. The window end time is kept as `observed_at`, and the sample count is recorded. This needs aggregation metadata in the schema (see §4).
5. **Duplicates.** An idempotency key `(stream, device_id, window_end, code)`, unique in the database, so reconnects and re-sends cannot double-store.
6. **Reconnection.**
   - Exponential backoff from 1 s up to 30 s.
   - Sequence gaps are counted and reported.
   - Batches that could not be sent are queued in memory (bounded); if the queue fills, the oldest are dropped and the drop is counted.
7. **Original timestamps** come from the stream (`timestamp_utc`), not from the time the data arrived.

Needs approval before building: a `monitoring_sessions` table, its endpoints, the ingestion endpoint and a service credential (§4).

## 3. Personal baselines (later phase)

- A separate, read-only service module (`backend/thodar/baselines.py`) that computes on request and stores nothing clinical.
- **Inputs:** observations with `quality = valid` and `verification ≠ entered_in_error`, from `device_measured` or `clinician_entered`. Simulated and replayed data are excluded, except in a clearly labelled demo mode.
- **Method:** a robust median and MAD (median absolute deviation) per measurement, over a defined window (for example 14 days). Context such as resting or active is **not recorded yet**, and that is a stated limitation.
- **Sufficiency states:**
  - *insufficient history*
  - *being established*
  - *preliminary*
  - *established*
  
  Each is set by minimum counts and how many days the data covers. No numbers are shown until at least *preliminary*.
- **Reference limits always take precedence.** Published limits (for example NEWS2, Royal College of Physicians 2017, adult population, with its stated limitations) are shown beside the personal range and never overridden. A patient's usual value can itself be abnormal.
- **Output:** a "deviation from personal range" flag with its explanation. It is not a diagnosis or a prediction, and it raises no alarms in this project.

## 4. API gaps found while building the dashboard (proposals, not implemented)

| Gap | Effect today | Smallest safe extension |
|---|---|---|
| No aggregate of open follow-ups across accessible patients | Overview fetches follow-ups per patient (capped at 25 patients) | `GET /follow-ups?open=true`, filtered by the same permission rules |
| Clinicians cannot see *why* they have access (registration or patient consent) | The UI says "active access grant", without the basis | `GET /patients/{id}/my-access` returning only the caller's own grant basis and dates |
| Medication and event responses carry user ids, not names | Names are resolved from encounters when possible; otherwise "Clinician 1a2b…" | Add `prescriber_name` and `recorded_by_name` to the existing responses |
| Patient list has no care status or last encounter | The list shows demographics and last update only | Add `last_encounter_at` to `PatientOut` |
| No monitoring sessions or ingestion | Live streams are not linked to patients | §2 tables and endpoints, plus a service account |

## 5. Implemented in Phase 2 (for reference)

- Desktop "THODAR Records" pages, backed by the real API through `desktop/main/thodar.js`. The token stays in the main process memory only.
- Backend fix: a clinician account with no hospital cannot register patients (previously this created an orphaned grant).
