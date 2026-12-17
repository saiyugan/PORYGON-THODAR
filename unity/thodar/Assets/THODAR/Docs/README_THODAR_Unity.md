# THODAR Unity digital twin

Bedside digital twin for THODAR (K! Hacks 4.0, Health Tech). Shows one patient wearing the four-ring wearable,
the wrist processing unit, and the same patient's THODAR record on the bedside monitor.

**Everything on screen is a demonstration:** synthetic patient, SIMULATED readings, visual-placeholder hardware.
No diagnosis, no prediction, no treatment advice.

## Where it lives

| What | Path |
|---|---|
| THODAR working copy (this project) | `E:\THODAR\` (Ventoy pendrive) |
| Unity project | `E:\THODAR\unity_editor\` |
| THODAR scene | `Assets/Scenes/THODAR_Ward.unity` (generated) |
| THODAR code / data / docs | `Assets/THODAR/` |
| Build + validation logs | `E:\THODAR\logs\` |
| Screenshots | `E:\THODAR\screenshots\` |
| Original NERAM (untouched) | `E:\Unity\Projects\NERAM_v4_test\` and `E:\Unity\Projects\NERAM_Final\` |

Unity **6000.3.26f1** (same as NERAM). URP 17.3, UI Toolkit, Input System. The pendrive must stay plugged in.

## Open and run

1. Unity Hub → **Add project from disk** → `E:\THODAR\unity_editor` → open with 6000.3.26f1.
   The first import builds `Library\` (≈3–4 GB on E:, 15–30 min over USB).
2. Menu **THODAR → 1. Build THODAR ward scene**. This runs NERAM setup once if needed (inside this copy),
   then builds `THODAR_Ward.unity` and validates it. The report is in `E:\THODAR\logs\thodar_build_report.txt`.
3. Open `Assets/Scenes/THODAR_Ward.unity` and press **Play**. The guided demo (scenarios 1→5) starts automatically.

Batch (no window):
`Unity.exe -batchmode -quit -projectPath E:\THODAR\unity_editor -executeMethod Thodar.EditorTools.ThodarSceneBuilder.BuildBatch -logFile E:\THODAR\logs\build.log`
Tests: Window → General → Test Runner → EditMode → `Thodar.Tests.EditMode`.

## Demo controls

| Key / button | Action |
|---|---|
| `1`…`5` | Scenario 1 Normal · 2 Abnormal · 3 Disconnection · 4 Missing data · 5 Reconnection |
| `G` | Guided demo (1→5 in order, 5 min, continuous history) |
| `Space` / Pause | Pause / play · `R` / Restart restarts the scenario |
| Speed button | 1× / 2× / 4× |
| `V` / View buttons | Bedside · Hand & rings · Wrist unit · Monitor |
| `X` / Internals | See-through wrist unit (placeholder electronics) |
| `H` | Hide / show the overlay |
| `M` / header buttons | Product view: Monitoring · Patient app · Record & QR · Hourly reports · Vēr |
| `W` / Wired button | Wired (as modelled) ↔ wireless concept (wires hidden, signal arcs shown) |
| Story bar 1–6 | The 5-minute demo: Wearable → Monitoring → Record & QR → Hourly reports → Vēr → Unified |
| Mouse | Left-drag orbit · right-drag pan · wheel zoom (NERAM camera rig) |

## The five scenarios (deterministic: same values every run)

| # | What happens | What to point out |
|---|---|---|
| 1 Normal | Wrist unit + 4 ring channels connected, readings inside the patient's baseline band | Every value: unit, timestamp, SIMULATED source, LIVE status, device id |
| 2 Abnormal | Simulated heart rate rises: WARNING at the personal band (~84 bpm), LIMIT ALERT above the reference limit (120 bpm, t≈32 s), then settles | Alert shows value + time + source; personal band never overrides the reference limit |
| 3 Disconnection | Ring channel 4 drops out at 15 s (3 channels remain → still live), wrist unit disconnects at 30 s | Values turn STALE; the last value is shown only as history; no alert on stale data |
| 4 Missing data | SpO₂ not computed from 12 s, heart rate unavailable 25–40 s (all channels low signal) | "--" / UNAVAILABLE, grey gaps in the trend, nothing interpolated |
| 5 Reconnection | Disconnected 10–25 s, reconnecting 25–30 s, new readings from 30 s | Disconnection and reconnection both stay in the event timeline |

## Structure

```
Assets/THODAR/
  Scripts/Core/      Thodar.Core (no Unity dependency): data model, sources, engine, thresholds, scenarios
  Scripts/Ver/       Thodar.Ver (no Unity dependency): medication journey model, 4 deterministic detectors, demo data
  Scripts/Records/   Thodar.Records (no Unity dependency): hourly report generator + synthetic ward day, full record
  Scripts/Runtime/   Thodar.Runtime: ThodarApp, overlay, bedside monitor dashboard, wrist display, wearable view
  Editor/            Thodar.Editor: scene builder (NERAM theatre -> ward), meshes, validation, screenshot capture
  Tests/EditMode/    23 tests: 12 monitoring rules + 11 Vēr / hourly report / full record (also run outside Unity with dotnet)
  Data/              thodar_wearable_fit.json (ring/wire/unit fit, from tools/thodar_wearable_fit.py)
  Materials/, Generated/   created by the builder
  Docs/              this README, integration contract, wearable spec, changes from NERAM, limitations
tools/thodar_wearable_fit.py   fits rings + wires to the NERAM hand mesh (numpy + scipy)
```

Data flow: `IMeasurementSource` (now: `SyntheticScenarioSource`) → `MonitorEngine` (staleness, availability,
thresholds, events, trends) → `MonitorFrame` → views (overlay, monitor, wrist display, ring LEDs).


## Product views (added December 2026)

All data in these views is synthetic and in memory, apart from the hourly reports, which are also saved as JSON
in `E:\THODAR\sim_data\hourly_reports\` (a local simulation folder, not a backend). The monitoring engine and
Vēr are separate assemblies: Vēr never reads vital signs, and the monitor never reads medication data.

| View | What it shows | Honesty labels |
|---|---|---|
| Patient-owned wearable | Wrist unit TWU-DEMO-01 registered to the patient (THD-DEMO-0001), used at Hospital A and B | Concept device; readings SIMULATED |
| Record & QR | Wearable QR → ordinary phone camera → complete record in a browser page, with no app, login or OTP | "Simulated QR preview — not scannable · encodes no data". The link text uses the reserved `.example` domain |
| Hourly reports | A report generated automatically when each hour completes (accelerated clock 150–1200×; the product interval stays 1 h): window, generation time, avg/min/max/coverage/trend, missing data, patient-reported intake, symptoms, device/alert events, completion | Gaps stay gaps; prescriptions are never shown as taken; <95% coverage → INCOMPLETE DATA |
| Vēr (medication roots) | Draft orders at Hospital B checked against the cross-hospital medication history: Cascade, Resurrection, Orphan (unknown reason), False failure (missed doses). Each card: detector, why, supporting events (time, facility, source, verification), Acknowledge / Dismiss with a required reason | "Possible", "review", "not a confirmed cause". No drug or dose is recommended. Nemotron only appears as a simulated coding suggestion that the patient confirmed |
| Patient app | Phone mock-up: home, records, wearable, QR, reports, "Why am I taking this?" | Mock-up inside the Unity demo |
| Bedside monitor | Adds a platform strip: registered wearable, Vēr open questions, latest hourly report | — |

### Synthetic medication journey (Meena Sundar, THD-DEMO-0001)

| Date (IST) | Event | Source |
|---|---|---|
| 20 Sep 2026 → 14 Oct 2026 | Simvastatin started, then stopped for muscle pain with raised CK (Hospital A) | clinician |
| 11 Jun 2026 | Pantoprazole started at Hospital C, no reason recorded | clinician |
| 2 Dec 2026 | Amlodipine 5 mg for hypertension (Hospital A) | clinician |
| 12 Dec 2026 → 9 Jan 2027 | 28 daily dose reports in the patient app, 9 missed | patient-reported |
| 23 Dec 2026 | "My ankles are swollen" → ankle swelling (Nemotron suggestion, simulated; confirmed by patient) | patient |
| 9 Jan 2027 | Hospital B drafts furosemide (for the swelling), a simvastatin restart, and amlodipine 5 → 10 mg | clinician (drafts) |

Expected Vēr result: 4 findings (cascade amlodipine → oedema → furosemide; simvastatin resurrection; 9 of 28 doses
missed before the dose increase; pantoprazole reason unknown). Negative control Ravi (THD-DEMO-0002): 0 findings.
Knowledge rule used: dihydropyridine CCB → peripheral oedema → loop diuretic (Savage et al., JAMA Intern Med 2020).

The monitoring demo clock now starts at 10:00 IST on 9 Jan 2027 (the same day as the Vēr decision and the
hourly reports). Only this date constant changed; scenario timings and thresholds are unchanged.

### Wired vs wireless

The product brief describes the rings as wireless, and also asks to keep the four wires visible. The model keeps
the wires by default ("Wired (as modelled)"). The **Wireless concept** toggle hides the wires and draws pulsing
signal arcs from each ring to the wrist unit. Neither is a confirmed hardware design (Shreehan's firmware and
Neharikaa's CAD are separate and were not changed).

### Privacy note for the team

A QR that opens the complete record without login means anyone who scans it, or photographs it, can read
everything. That is a product decision for the team and mentors (e.g. time-limited tokens, emergency subset,
audit). Unity only simulates the flow.

## Running Unity from the USB drive

- Project changes in the working copy only: four unused packages were removed from `Packages/manifest.json`
  (`com.unity.ai.assistant` 2.20.0-pre.2, `com.unity.ai.inference`, `com.unity.visualscripting`,
  `com.unity.collab-proxy`). No script references them. The original manifest is kept as
  `Packages/manifest.from_neram_v4.json.bak`.
- Batch runs set `UPM_CACHE_ROOT=E:\THODAR\cache\upm` and `TEMP/TMP=E:\THODAR\cache\tmp` so the package cache and
  temp files go to E: (C: has under 1 GB free).
- The first import is slow on the flash drive (about 6 small-file writes per second); later opens reuse `Library\`.
