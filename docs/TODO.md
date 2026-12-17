# K! Hacks 4.0: project TODO and roadmap

Last updated: **10 December 2026**: Dashboard v0.2, Milestones A–D, then the v0.3 desktop app and QC/licence corrections.

**Brief names used in this repo**

- **Brief A:** Dashboard v0.2 / desktop application (Vercel, Simulation Lab, Nemotron)
- **Brief B:** Multi-dataset portfolio and derived parameters (Milestones B–D)
- **Brief C:** Dashboard v0.3 / Windows desktop application, Unity window, QC and licence corrections (Milestone 2c)

- **Event:** K! Hacks 4.0, Round 2, Health Tech track, at CEG, from 17 Dec 8 AM to 18 Dec 2 PM. The problem statement is revealed on the day.
- **Team:** Saiyugan, Neharikaa, Shreehan.
- **Rule:** the final problem statement and the hackathon rules override anything in this roadmap.

Legend: `[x]` done · `[~]` partly done · `[ ]` not started

**History:** this file was created on 10 Dec 2026. No TODO or roadmap file existed before 10 Dec 2026. The `docs/`, `dashboard/`, `unity/` and `hardware/` folders were empty. The items below are the ones recorded in our team plan and handoffs so far.

---

## Milestone 1: Python telemetry Engine (`engine/`)

- [x] v0.1: asyncio WebSocket broadcaster on `ws://127.0.0.1:8765`, 10 Hz, schema 0.1, `websockets==15.0.1`
- [x] v0.2: smooth, bounded baseline simulator; per-client latest-value queues; config validation; 26 tests
- [x] v0.3: scenarios `normal` / `deteriorating` / `recovering` chosen with `ENGINE_SCENARIO` at start-up; 120 s smooth transition; 47 tests
- [x] v0.3 tested on native Windows 11 (Python 3.14.5): 47/47 OK; normal at 10 Hz; deteriorating at 10 Hz and 20 Hz; recovering at 10 Hz; 0 bad messages, 0 sequence errors
- [ ] Later, if needed: commands, live scenario switching, logging, alerts. Each one needs a design decision first.

## Milestone 2: Web Dashboard (`dashboard/`)

- [x] v0.1: read-only live viewer
  - connection states with automatic reconnection
  - four cards showing value, unit, source and quality
  - 60-second bounded graphs and a technical panel
  - a banner that says the data is simulated
  - no dependencies and no CDN
- [x] v0.1 tested on Linux with a headless Chromium against the real Engine v0.3:
  - 19 unit tests
  - 9 browser tests, covering all three scenarios, 20 Hz, stop/restart, malformed data, stale data, `file://`, and a 140 s bounded-history run
- [x] Main-page (v0.1) features checked on **Windows** during the v0.2 tests (headless Chrome 158, real Engine, 10 msg/s, 0 console errors)
- [x] Windows browser checked by user (10 Dec 2026, Chrome): see the Milestone 2b user verification
- [ ] Later: per-source stale threshold, and source/replay labelling for recorded data (see Milestone 5, Phase F)

## Milestone 2b: Dashboard v0.2 — Vercel + Simulation Lab + Nemotron (10 Dec 2026)

- [x] Simulation Lab modal (`<dialog>`): Browser Preview (labelled "BROWSER-GENERATED SYNTHETIC PREVIEW"; start/pause/stop/reset; ×1/×5/×10/×30) and read-only Engine Live tab; never mixed with Engine data
- [x] Nemotron AI Insights panel: on-demand only, bounded summary, JSON-schema output, text-only rendering, honest states (not configured / offline / connecting / ready / analysing / completed / failed), wording-consistency warnings
- [x] Configurable endpoints (`config.js`, `?ws=`, `?ai=`); local `file://` and `http://127.0.0.1:8000` workflows still work
- [x] Tests: 42 Node unit tests; browser tests incl. 9 Simulation Lab tests with a fake llama-server
- [x] Real Nemotron 3 Nano 4B (llama.cpp b13059, CPU) tested on Windows: ~50 s locally, ~31 s from the Vercel page
- [x] Deployed `dashboard/` only: preview checked first, then promoted to production at https://khacks-dashboard.vercel.app
- [x] HTTPS → localhost tested in real Chrome: blocked until Chrome's Local Network Access permission is allowed; then Engine 10 msg/s and Nemotron both work
- [x] **User manual verification, 10 Dec 2026 (Chrome, production URL).** All of these passed:
  - the page loads;
  - Local Network Access permission;
  - Engine Live, with live updates;
  - Deteriorating and Recovering;
  - Pause/Resume and Stop/Reset;
  - Nemotron connect and analysis.
- [x] User's real Nemotron run: 600 samples, 47.4 s, 605 prompt / 104 output tokens, all 4 trends correct. Finding: **no limitations returned for synthetic data**. Fixed in v0.3 (Milestone 2c).
- [ ] Optional later: same check in Edge/Firefox (not tested)

## Milestone 2c: Desktop app v0.3, K! Hacks Monitor (Brief C, 10 Dec 2026)

- [x] ADR: Electron 45 chosen over Tauri 2 (no Rust/MSVC on the laptop; reuses the dashboard JS). See `docs/desktop_app_architecture.md`
- [x] `desktop/`:
  - windows: main window, Simulation Lab popup, Unity popup;
  - pages: Overview, Live Monitor, Trends & Graphs, AI Insights, Clinical Data Lab, Events & Alerts, Unity, Appearance, Settings;
  - shared dashboard code synced byte-for-byte
- [x] Design: dark/light/system themes, accent picker plus presets, 5 chart palettes independent of the accent, bundled fonts, Lucide icons; Visual Lab with 4 effects (off by default, reduced-motion aware)
- [x] Security: sandbox, context isolation, strict preload, validated IPC, CSP, loopback-only network allowlist, Nemotron through a main-process proxy (2 paths, size caps, timeout, cancel)
- [x] AI fix: synthetic-data limitation now required (prompt rule 7), with an app-added notice as a fallback
- [x] Restricted-CORS Nemotron launcher (`desktop/tools/Start_Nemotron_Restricted.bat`), verified: evil and `null` origins refused, no credentials
- [x] Windows build: `KHacks-Monitor-Setup-0.3.0.exe` and portable exe (**unsigned**), in `%USERPROFILE%\khacks-build\khacks-final\desktop\dist`
- [x] Tests on Windows, run fresh on 10 Dec (see the table below)
- [ ] User: install the setup exe, click through once, confirm it looks right on your screen
- [ ] Optional: code-signing certificate (removes the SmartScreen warning)
- [ ] Optional: deploy the updated `ai_insights.js` to a Vercel **preview**; production only with your approval

### Test record, 10 Dec 2026

| Suite | Result | Fresh today, or reported earlier |
|---|---|---|
| Engine `test_engine` | 47/47 OK | fresh (Windows) |
| Data (`data/scripts`, incl. 20 QC-aggregate tests) | 39/39 OK | fresh (Windows, real pilots) |
| Derived features | 28/28 OK | fresh (Windows) |
| Dashboard `test_preview_ai.js` / `test_telemetry.js` | 25/25, 19/19 | fresh (Windows) |
| Dashboard browser tests (`test_browser_integration`, `test_lab_browser`) | 9 + 9 | **reported earlier** (v0.2); not re-run |
| Desktop unit | 11/11 | fresh (Windows) |
| Desktop Playwright, dev tree | 9 passed, 1 skipped | fresh (Windows) |
| Desktop Playwright, **packaged exe** | 9 passed, 1 skipped; layout `{}` | fresh (Windows) |
| Real Nemotron from the packaged app | completed, 59.0 s, consistency passed, model listed the synthetic limitation | fresh (Windows) |
| Engine file hashes | 7/7 unchanged | fresh (before and after) |

## Milestone 3: Unity 3D visualisation (`unity/`)

- [ ] **No Unity build exists.** The desktop app has a Unity window that says so honestly. It also documents the launch protocol and expected build layout: `docs/desktop_app_architecture.md`, Section 6.
- [ ] Build `KHacksUnity.exe` (Unity 6 LTS, Windows x64) into `unity/Build/`, reading `--khacks-engine` and connecting read-only to the same WebSocket.

## Milestone 4: ESP32 / physical sensors (`hardware/`)

- [ ] Not started. This is the "live sensor" source (Source C). It is separate from recorded data.

## Milestone 5: Real Clinical Patient Data Research and Integration (new, 10 Dec 2026)

The aim is to use **genuine recorded patient data**, replayed and clearly labelled as historical, alongside the synthetic simulator, and never confused with live monitoring.

The full report is in `docs/real_clinical_data_research.md`.

### Phase A: Dataset discovery

- [x] Search authoritative sources (PhysioNet, VitalDB, MIMIC, eICU, institutional repositories)
- [x] Identify datasets with HR, SpO₂, temperature and respiratory rate. Ten candidates were reviewed:
  - VitalDB, BIDMC, Challenge 2019
  - MIMIC-IV and its demo
  - eICU and its demo
  - Barcelona SICU, UQ Vital Signs, CapnoBase
- [x] Check Kaggle and GitHub copies against their originals. Decision: download only from the original publishers.

### Phase B: Dataset verification

- [x] Patient and case counts recorded from the official pages
- [x] Measurements, units, intervals and timestamp format recorded for each candidate
- [x] Provenance and documentation checked
- [ ] **VitalDB per-track coverage:** count the cases that have `Solar8000/HR` + `Solar8000/PLETH_SPO2` + `Solar8000/BT` + an RR track. This uses metadata only and needs a laptop with internet (`pip install vitaldb`); the research environment's network blocks `api.vitaldb.net`.
- [ ] VitalDB temperature measurement site (check `track_names.csv`)
- [~] Challenge 2019 missingness counted on a 20-file pilot (HR 8%, O2Sat 11%, Temp 57%, Resp 12%); full-set count still open
- [x] MIMIC-IV item IDs 220045, 220277, 220210, 223761, 223762 confirmed in the demo's `d_items` and `chartevents` (pilot QC)

### Phase C: Access and legal assessment

- [~] Access tiers and licences checked (**not complete**: one licence is unresolved and one unknown):
  - VitalDB: CC BY 4.0
  - BIDMC: ODC-By 1.0
  - Challenge 2019: **UNRESOLVED** — CC BY 4.0 project-page statement versus ODbL text in the distributed `LICENSE.txt`
  - MIMIC-IV and eICU demos: ODbL 1.0
  - MIMIC-IV and eICU full: PhysioNet Credentialed 1.5.0
  - Barcelona SICU: CC BY 4.0
  - UQ: CC BY-NC 3.0
  - CapnoBase TBME: **UNKNOWN**
- [x] Credentialing requirements recorded for MIMIC-IV and eICU: CITI course, supervisor reference, individual DUA, 1–2+ weeks
- [x] Team sharing checked:
  - open datasets: allowed with attribution;
  - credentialed datasets: **not allowed**, each person needs their own access.
- [x] Team rule agreed in the report: no patient-level rows go into online AI tools
- [ ] Check that the K! Hacks rules allow pre-prepared datasets and code (on 17 Dec)
- [ ] UQ dataset: only if its non-commercial licence is confirmed OK for a prize competition (currently: avoid)

### Phase D: Dataset selection

- [x] Shortlist and comparison table written
- [~] Proposal made, **awaiting a team decision:**
  - primary: **VitalDB**;
  - quick first demo: **BIDMC**;
  - backup: **Challenge 2019**, then the **eICU demo**
- [ ] Team review and final choice, after the Phase B counts
- [x] Superseded by a **portfolio** approach (Milestone B): pick from the problem-to-dataset matrix on 17 Dec

### Phase E: Future integration planning (no code yet)

- [x] Proposed design written (report, Sections 8–9):
  - a separate replay source chosen at start-up;
  - the simulator unchanged and still the default;
  - offline per-case CSV extraction;
  - native timing, original recording times kept, missing values never invented
- [ ] Schema 0.2 design (optional added fields: recording time, dataset, case ID, replay speed), reviewed separately
- [ ] Test plan written before any replay code
- [ ] Implementation, only after the dataset is selected and the design is approved

### Phase F: Future dashboard integration

- [~] Dashboard v0.1 already shows `source` and `quality` exactly as received and changes its banner for non-simulated sources (tested)
- [ ] Show "Recorded replay: not live", with dataset name, case ID and replay speed
- [ ] Stale threshold that follows the source's interval (2 s VitalDB, 1 s BIDMC)
- [ ] Clearly separate the three sources: simulated, recorded replay, live sensor

## Milestone A: Vercel deployment

- [x] `vercel.json` (static, CSP, security headers) and `.vercelignore` (no tests, README, `.env*`, `.vercel/`, Python)
- [x] Preview deploy verified, then production promoted; production files byte-identical to local
- [x] Private files (`.env.local`, `README.md`, `tests/`, `.vercel/`) return 404 on production
- [ ] Never deploy `data/`, `analysis/`, `engine/`, model weights or secrets

## Milestone B: Multi-dataset clinical portfolio

- [x] `data/dataset_registry.json`: 15 datasets, status vocabulary, explicit unknowns; validator `data/scripts/test_registry.py`
- [x] `docs/clinical_dataset_portfolio.md` with the problem-to-dataset matrix
- [x] Tier 2 pilots (original PhysioNet URLs, SHA-256 manifests, all < 30 MB each): MIT-BIH, Apnea-ECG, BIDMC, Challenge 2019, PTB-XL, MIMIC-IV demo, eICU demo
- [x] Aggregate-only QC reports for every pilot (`data/reports/`). **Corrected 10 Dec:** the earlier reports contained per-record and per-file metadata. They are now strictly dataset-level (schema `khacks-qc-aggregate/2`), enforced by `qc_aggregate.py` and its tests
- [x] Raw files kept outside OneDrive in `~/khacks-data/raw`
- [ ] VitalDB per-case pilot (needs `pip install vitaldb` on the laptop; metadata first)
- [ ] CapnoBase TBME licence (UBC page blocked our check)
- [ ] Challenge 2019 licence **UNRESOLVED** (CC BY 4.0 on the project page vs ODbL text in `LICENSE.txt`). Ask PhysioNet. Until then: no redistribution or public release; follow both licences' conditions
- [ ] WESAD / PPG-DaLiA pilots only with team approval (2.5–2.7 GB each)
- [ ] Find a dedicated BP dataset and a core-temperature dataset (NEEDS_FURTHER_RESEARCH)

## Milestone C: Derived physiological parameters

- [x] `docs/derived_parameter_catalog.md` and `data/derived_parameter_registry.json`
- [x] `analysis/derived_features.py`: pulse pressure, estimated MAP (labelled), shock index, modified shock index (measured vs estimated kept separate), rolling stats, timestamp slope, missingness/gaps; 28 tests
- [x] No HRV from coarse data (guard function); NEWS2/MEWS/qSOFA/SOFA documented as research-only, not implemented
- [ ] Demonstrate on the Challenge 2019 / eICU pilots (aggregate output only)

## Milestone D: Standardisation and replay design

- [x] Canonical long-format representation and mapping table (portfolio doc, Section 7)
- [x] Temporal-alignment rules: causal, max age per variable, no invented values, labelled time compression (Section 8)
- [ ] Offline converter to `~/khacks-data/processed` (after a dataset is chosen)
- [ ] Schema 0.2 decision for a replay source (separate review; Engine unchanged until then)

## Event logistics

- [ ] Email the organisers about Saiyugan's CAO exam (18 Dec, 9 AM–12 PM), which overlaps Round 2
- [ ] Read the final problem statement and rules on 17 Dec, then re-plan


---

## Milestone 2d: Pre-event preparation expansion, v0.4 (10 Dec 2026)

Full report: `docs/pre_event_expansion_final_report.md`.

### Done (verified)
- [x] Simulation Lab redesign: digital patient, ASCII hardware path, exploded module; 4 sizes × 3 themes; reduced motion; performance sampled
- [x] Desktop app v0.4 packaged (Setup + portable); 17 unit + 14 packaged end-to-end tests pass
- [x] Imaging Lab: local ONNX inference, CAM / mask overlays, no-model state; parity with Python (5e-10)
- [x] Ward View (8 synthetic beds, explainable rules) and Recorded Replay (adapter on 8766)
- [x] Imaging downloads: Montgomery, Shenzhen, ISIC 2016 Task 1, PAD-UFES-20 (0 integrity failures); registry of 22 datasets with A–D categories
- [x] Imaging QC; ISIC 2016 test/train duplicate leak (3 images) found and excluded automatically
- [x] Baselines: Montgomery lung U-Net (Dice 0.979), PAD-UFES-20 ResNet-18 (accuracy 0.684, macro-F1 0.596, macro AUROC 0.884), CXR TB ResNet-18 (accuracy 0.825, AUROC 0.920), ISIC lesion U-Net (test Dice 0.893, 3 duplicated test images excluded)
- [x] 4 notebooks executed locally (SMOKE); generated from project code
- [x] Physiology: all pilots + expanded sets processed; 9-sheet workbook generated and verified; apnea AUROC 0.818
- [x] ESP32 bridge (8767 ingest / 8768 stream) with tests; firmware starter; integration guide
- [x] Offline readiness check: READY
- [x] Team preparation plan; Engine 7/7 hashes unchanged

### Open
- [ ] Run the notebooks in Google Colab (ISIC / PAD only; never the NLM sets)
- [ ] Compile and flash `hardware/esp32_firmware` on the real board; replace the sensor stubs
- [ ] Fix `desktop/tools/build-desktop.ps1`: npm warnings on stderr abort it under `$ErrorActionPreference = "Stop"`
- [ ] The dev-tree Electron binary is missing after `npm ci` (install scripts not allowed); packaged testing works. Decide whether to approve electron's install script
- [ ] SIPaKMeD cytology baseline: cancelled by decision (parameters exist from an earlier project); a partial download is kept in `~/khacks-data/imaging_raw/sipakmed/_downloads`
- [ ] PAD-UFES-20: weak on SCC (sensitivity 0.25) and SEK (0.41); try class-balanced sampling or metadata fusion if imaging is the event problem
- [ ] Code-sign the installers (needs a certificate)
- [ ] Re-run `tools/offline_readiness_check.py` with Wi-Fi off on 16 Dec; start Nemotron first
