# THODAR Unity – integration contract (PROPOSAL for Sai)

Status: **proposed, not connected.** Unity currently runs only on deterministic synthetic data. No endpoint,
port, authentication flow or backend field below is assumed to exist. Historical NERAM ports (8765–8768, 8080) are
not used. Unity is a viewer: it never stores, edits or authorises clinical data.

## 1. Where integration plugs in

`Thodar.Core.IMeasurementSource` is the only entry point. A backend or hardware adapter implements:

```csharp
public interface IMeasurementSource {
    string Name { get; }
    DataSource Provenance { get; }          // SIMULATED | RECORDED | MEASURED | UNAVAILABLE
    SourceSample Sample(double t);          // what the source has at time t
    double DurationSeconds { get; }
}
```

The `MonitorEngine` applies the same rules to every source (staleness, availability, thresholds, events), so a new
source cannot bypass them.

## 2. Fields Unity needs (per sample)

**Device reports** – one per device

| Field | Type | Notes |
|---|---|---|
| `deviceId` | string | wrist unit id; ring channels `<unitId>/R1..R4` (proposal) |
| `kind` | `wrist_unit` \| `ring_channel` | |
| `link` | `connected` \| `reconnecting` \| `disconnected` \| `no_data` | |
| `lastTransmissionUtc` | ISO-8601 UTC or null | |
| `signalQuality` | 0..1 or null | per ring channel; definition to be set by Shreehan |

**Readings** – one per measurement kind

| Field | Type | Notes |
|---|---|---|
| `kind` | `heart_rate` \| `spo2` \| `temperature` | extendable |
| `value` | number or null | null = no value (Unity shows UNAVAILABLE, never fills in) |
| `unit` | `bpm`, `%`, `°C` | |
| `timestampUtc` | ISO-8601 UTC | time the value was produced |
| `deviceId` | string | |
| `source` | `SIMULATED` \| `RECORDED` \| `MEASURED` | MEASURED only from a confirmed physical sensor |
| `note` | string or null | reason when value is null |

**Patient context** (read-only, from the THODAR record)

| Field | Notes |
|---|---|
| `patientId`, `displayName` | identity as authorised for this bedside view |
| current encounter (facility, type, status, start) | |
| previous encounters (date, facility, type, summary) | continuity panel |
| open follow-ups | |
| baseline per kind (mean, sd, n, period) **or** the prior observations to compute it | |
| reference limits per kind | configured by the clinical side, not by Unity |
| device association (`wristUnitId` → `patientId`) | |

## 3. Example sample (shape only, PROPOSED)

```json
{
  "timeUtc": "2026-12-18T04:30:15Z",
  "patientId": "THD-DEMO-0001",
  "devices": [
    {"deviceId": "TWU-DEMO-01", "kind": "wrist_unit", "link": "connected", "lastTransmissionUtc": "2026-12-18T04:30:15Z"},
    {"deviceId": "TWU-DEMO-01/R1", "kind": "ring_channel", "link": "connected", "signalQuality": 0.88}
  ],
  "readings": [
    {"kind": "heart_rate", "value": 74, "unit": "bpm", "timestampUtc": "2026-12-18T04:30:15Z", "deviceId": "TWU-DEMO-01", "source": "SIMULATED"},
    {"kind": "spo2", "value": null, "unit": "%", "timestampUtc": "2026-12-18T04:30:15Z", "deviceId": "TWU-DEMO-01", "source": "SIMULATED", "note": "signal below requirement"}
  ]
}
```

Transport (WebSocket push vs. HTTP polling), endpoint, auth and update rate are **for Sai to decide** with the backend
workstream. A matching `BackendMeasurementSource` is about 100 lines once the shape is fixed.

## 4. Rules Unity enforces regardless of source

1. LIVE only when the wrist unit is connected and the reading is ≤ 5 s old.
2. Disconnected → STALE; the last value is shown only as history ("last value … at …").
3. Null value → UNAVAILABLE; no interpolation, no substitution.
4. Fewer than 2 usable ring channels → UNAVAILABLE; 2 → LOW QUALITY.
5. Source labels are never promoted (SIMULATED stays SIMULATED).
6. Personal thresholds may only tighten alerting; they are clamped inside the reference limits.
7. Events (link changes, availability changes, alerts) are append-only.

## 5. QR identification

The QR element on screen is a **placeholder that encodes nothing**. Real QR access (what it encodes, how scanning
is authenticated, consent and audit) belongs to the backend and patient apps. Scanning must never be sufficient on
its own to open a record.

## 6. Hardware (Shreehan)

A `HardwareMeasurementSource` may label values MEASURED only for a sensor that is physically confirmed and
calibrated. Currently confirmed parts include ESP32 boards and displays, but no physiological sensor; until one is
confirmed, the wearable stays SIMULATED in Unity. Needed from hardware: device ids, link/heartbeat semantics,
signal-quality definition, and which parameters the ring channels can actually provide.

## Additions for the product views (PROPOSED shapes, nothing implemented or connected)

No endpoint is invented here. These are the data shapes Unity already renders, so the backend team can map them
to whatever routes they build. Until a route is implemented and tested, Unity uses its in-memory synthetic data.

| Unity view | Data Unity needs | Proposed shape (C# type in this project) | FHIR-style mapping, later |
|---|---|---|---|
| Patient-owned wearable | device id, owner patient id, registration time, hospitals seen with | `Thodar.Records.WearableRegistration` | Device + Device.owner/patient |
| Hourly report | window, generated time, per-kind readings/coverage/avg/min/max/trend, gaps with reasons, patient-reported intake, symptoms, completion | `Thodar.Records.HourlyReport` (JSON example: `sim_data/hourly_reports/*.json`) | Observation (summary) + Provenance |
| Complete record (QR page) | identity, wearable, conditions, allergies, medicines with reasons, labs, documents, follow-ups, symptoms, reports | `Thodar.Records.FullRecord` | Patient, Condition, AllergyIntolerance, MedicationRequest, Observation, DocumentReference |
| Vēr | medication events (prescribed / stopped / drafts / patient dose reports), reason links with verification, findings with review state | `Thodar.Ver.MedJourney`, `ReasonLink`, `VerFinding` | MedicationRequest.reasonReference / statusReason, Provenance, DetectedIssue |

QR: the Unity QR is a placeholder that encodes nothing. A scannable QR would need a real, implemented and
tested route plus an access policy; neither exists yet, so Unity must keep the "not scannable" label.
