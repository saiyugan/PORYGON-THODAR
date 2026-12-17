# THODAR wrist unit → backend: device contract (draft v1)

Status: implemented on the backend and exercised with the software simulator (`backend/tools/simulate_wearable.py`). **Not yet tested with real hardware.** The hardware (four rings → wrist unit) is Shreehan's independent work. This document is the interface we will agree on; nothing here prescribes firmware design, sensors or accuracy.

## 1. Registration (patient app)

1. The patient signs in to the THODAR app and opens **Wearable → Register**.
2. They enter the wrist unit's serial number (`A–Z a–z 0–9 . _ -`, 3–64 characters) and choose the type: `wearable` for real hardware, or `simulator`.
3. The server returns a **device key**. It is shown once; only its SHA-256 is stored. The key is configured on the wrist unit.
4. The device is now linked to that patient. The patient is **never** named in device messages; the server finds them through the key.
5. **Replacement:** register the new unit with "Replace my current wearable". The old unit is deregistered and its key stops working at once.

## 2. Sending data

`POST /ingest` over HTTP(S) to the THODAR server.

**Headers:**
- `Content-Type: application/json`
- `X-Thodar-Device-Key: <device key>`

**Body:**
```json
{
  "serial": "THD-2026-000123",
  "sent_at": "2026-12-17T10:15:02Z",
  "measurements": [
    {"type": "heart_rate", "value": 74, "unit": "bpm", "observed_at": "2026-12-17T10:15:00Z", "quality": "valid"}
  ],
  "status_events": [
    {"event": "disconnected", "occurred_at": "2026-12-17T10:05:00Z", "detail": "ring 3 link lost"}
  ]
}
```

| Field | Rule |
|---|---|
| `serial` | Must match the registered device for this key. |
| `measurements[].type` | One of the types the backend knows (`backend/thodar/observation_codes.py`). Currently `heart_rate`, `spo2`, `temperature`, `resp_rate`, `bp_systolic`, `bp_diastolic`, `blood_glucose`, `body_weight`. New validated types are added there; no redesign is needed. |
| `value` | A finite number. **If a sensor has no valid reading, leave it out** (or send `null`, which is rejected and not stored). Never send a placeholder. |
| `unit` | Must be the unit listed for the type (for example `bpm`, `%`, `degC`, `breaths/min`, `mmHg`). |
| `observed_at` | When the reading was taken, in ISO 8601 with a time zone (UTC recommended). Up to 5 minutes in the future is tolerated as clock drift. Readings up to **7 days old** are accepted (store and forward). |
| `quality` | `valid`, `questionable`, `invalid` or `unknown`. It is stored as sent and shown in reports. |
| `status_events[].event` | `connected`, `disconnected`, `transmission_error`, `battery_low` or `sensor_fault`. These feed the hourly report's data-quality section. |
| Batch size | At most 2,000 measurements and 100 events per request. |

**Response (200):**
```json
{"accepted": 1, "duplicates": 0, "rejected": [{"index": 3, "type": "spo2", "reason": "..."}], "status_events_accepted": 1}
```

- **401:** unknown, deregistered or mismatched device. Stop sending and show "re-register" on the unit.
- **409:** a concurrent duplicate. Re-send the same batch.
- **422:** the message structure is invalid.

## 3. Guarantees the backend gives

- **Idempotent.** The same `(device, type, observed_at)` is stored once, so re-sending after a timeout is always safe.
- **Provenance.**
  - Readings from a `wearable` are stored as `device_measured`, from a `simulator` as `simulated`, and always `unverified`.
  - The original `observed_at` is kept.
  - Readings are assigned to hourly reports by `observed_at`, never by arrival time.
- **Missing data stays missing.** Nothing is interpolated or invented. Gaps longer than 5 minutes and device events appear in the hourly report.

## 4. Open points to agree with hardware

- **Transport:** Wi-Fi (HTTP from the wrist unit), or a phone relaying over BLE. The backend contract is the same either way.
- **Sending cadence and batching:** the simulator sends one set of readings every 10 s by default.
- **HTTPS and key storage on the device:** required before any real deployment.
- **Which measurement types the rings really provide, and their validated units.** The backend does not assume any.
- **Clock source on the wrist unit:** needed for correct `observed_at`.
