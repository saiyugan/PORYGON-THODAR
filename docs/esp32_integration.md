# ESP32 integration guide

**Owner:** Shreehan (hardware) · **Status:** bridge written and bench-tested with a simulated device; firmware written but **not yet compiled or flashed** (no ESP32 toolchain or board was available during preparation).

## Why a bridge, not the Engine

The Engine (`engine/`, schema 0.1, `ws://127.0.0.1:8765`) is locked: clients are listen-only and its files must not change (SHA-256 checked before and after every work session). Real sensor data therefore goes through a separate program, `hardware/esp32_bridge.py`, which speaks the **same schema 0.1 frame shape** so every client (desktop app, dashboard, Unity) can read it without changes.

```
ESP32 (Wi-Fi, WebSocket client, JSON)
   │  ws://<laptop LAN IP>:8767/ingest      token-checked, one device at a time
   ▼
hardware/esp32_bridge.py
   │  ws://127.0.0.1:8768                   loopback only, schema 0.1, 10 Hz
   ▼
desktop app / dashboard / Unity
```

## Honesty rules built into the bridge

| Quality | Meaning | Value sent |
|---|---|---|
| `measured` | arrived from the device within 3 s and passed range checks | the reading |
| `stale` | last reading is older than 3 s | `null` |
| `rejected` | device sent a value outside the plausible range | `null` |
| `missing` | the device has never sent this measurement | `null` |

- Every measurement carries `source: "esp32-hardware"`, so it can never be confused with `simulated` (Engine) or `recorded-replay` (Replay).
- No smoothing, interpolation or carry-forward. With no device connected the bridge sends **no telemetry**, only `bridge_status` messages saying `device_connected: false`.
- Plausible ranges (engineering sanity limits, not clinical thresholds): HR 20–250 bpm, SpO₂ 50–100 %, temperature 25–43 °C, RR 2–70 /min.

## Run it (laptop)

```powershell
cd C:\Users\9a34s\OneDrive\Desktop\khacks-final
$env:BRIDGE_TOKEN = "<pick a random string; put the same in the firmware>"
C:\Users\9a34s\khacks-data\venv\Scripts\python.exe hardware\esp32_bridge.py
```

- Windows will ask to allow Python through the firewall the first time (port 8767 must accept the ESP32 on the local network). Allow it for **private** networks only.
- Find the laptop's LAN IP with `ipconfig` (Wi-Fi adapter, IPv4) and put it in the firmware as `BRIDGE_HOST`.
- Venue Wi-Fi often blocks device-to-device traffic. Fallback: the laptop's **mobile hotspot**, with the ESP32 joined to it.

## Show it in the desktop app

Settings → Engine endpoint → `ws://127.0.0.1:8768` → save. The Live page then shows the hardware stream, with each value's source and quality. Switch back to `ws://127.0.0.1:8765` for the simulator. The Simulation Lab's "Actual hardware" toggle stays disabled until a hardware session has been tested end to end.

## Firmware

`hardware/esp32_firmware/khacks_esp32/khacks_esp32.ino`

1. Arduino IDE → Boards Manager → install **esp32** (Espressif).
2. Library Manager → install **WebSockets** (Markus Sattler).
3. Edit `WIFI_SSID`, `WIFI_PASS`, `BRIDGE_HOST`, `BRIDGE_TOKEN`. Do not commit real values.
4. Replace the `read_*()` stubs with the drivers for the fitted sensors. A sensor that is absent or has no valid reading must return `NAN`, which is sent as `null`.
5. Flash, open Serial Monitor at 115200 baud, and check for `[ws] connected` and `ack {"ok": true ...}` lines.

Device message (≤ 1 KB):

```json
{"device_id":"esp32-01","token":"…","seq":17,"uptime_ms":123456,
 "heart_rate":72,"spo2":97,"temperature":36.6,"resp_rate":null,"sensor_flags":{"finger":true}}
```

## Tests

```powershell
C:\Users\9a34s\khacks-data\venv\Scripts\python.exe -m unittest hardware\test_esp32_bridge.py
```

Covers: status before any device, a valid message becoming `measured`, out-of-range and non-numeric values becoming `rejected`, values turning `stale`, a second device being refused, a wrong token closing the connection, and a wrong path being refused.

## Hardware-day checklist (Shreehan)

- [ ] Firmware compiles for the exact board (ESP32-WROOM / DevKit V1?).
- [ ] Each sensor read on its own over Serial before joining it to Wi-Fi.
- [ ] Bridge test passes on the laptop.
- [ ] Hotspot fallback tried.
- [ ] One recorded 5-minute session, with a note of what was attached to whom. Our own readings are not patient data, but do not publish them without the person's agreement.
- [ ] Never describe the readings as clinical-grade; they are hobby sensors.
