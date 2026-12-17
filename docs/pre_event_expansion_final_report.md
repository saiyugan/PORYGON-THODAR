# K! Hacks 4.0 — pre-event preparation expansion: final report

**Date:** 10 December 2026 (work ran 18:42 – about 23:00 IST) · **Team:** Saiyugan, Neharikaa, Shreehan · **Status vocabulary:** COMPLETE AND VERIFIED · COMPLETE — NOT YET EXECUTED IN TARGET ENVIRONMENT · PARTIALLY COMPLETE · BLOCKED — ACCESS REQUIRED · BLOCKED — LICENCE UNRESOLVED · NOT STARTED

Paths: `REPO` = `C:\Users\9a34s\OneDrive\Desktop\khacks-final`, `DATA` = `C:\Users\9a34s\khacks-data`, `BUILD` = `C:\Users\9a34s\khacks-build\khacks-final\desktop`.

Note on times: the laptop clock reads about 5.5 h behind IST (it shows UTC with an IST label), so timestamps inside generated files are laptop-clock times.

---

## 1. Summary

Every work package was carried out on the team laptop. Patient-level data stayed on the laptop and was not uploaded anywhere. The locked Engine is byte-identical before and after (7/7 SHA-256). Three changes of plan came from the user during the evening:

- **SIPaKMeD stopped.** The cytology download was stopped at 0.6 GB because its parameters had already been computed in an earlier project. The partial file is kept.
- **Training paused.** Imaging training was paused so the app could be seen first, then resumed later in the evening.
- **App first.** The desktop app was built and tested before the notebooks and the report.

Headline results:

- **Desktop app v0.4 (packaged):** 17/17 unit tests and 14/14 end-to-end tests pass (1 skipped on Windows by design).
- **Imaging Lab parity:** the app's local inference matches Python onnxruntime (mean-probability difference 5 × 10⁻¹⁰).
- **Imaging baselines:**
  - Lung segmentation: test Dice 0.979.
  - Skin 6-class: accuracy 0.684 / macro-F1 0.596 / macro AUROC 0.884.
  - Chest X-ray TB: accuracy 0.825 / AUROC 0.920.
  - Skin-lesion segmentation: test Dice 0.893.
- **Apnea screening:** AUROC 0.818, using record-grouped cross-validation.
- **Physiology workbook:** 9 sheets, generated from the outputs and verified (11/11 checks).
- **Notebooks:** all 4 executed locally (SMOKE configuration); not run in Google Colab.
- **Offline readiness:** READY. Nemotron must be started separately.

## 2. Status of every deliverable

| # | Deliverable | Status | Path |
|---|---|---|---|
| A | Simulation Lab redesign | COMPLETE AND VERIFIED | `REPO\desktop\renderer\lab.html`, `js\lab.js`, `js\visual\sim_visuals.js` |
| B1 | Imaging dataset registry + portfolio | COMPLETE AND VERIFIED | `REPO\imaging\data\imaging_dataset_registry.json`, `REPO\docs\medical_imaging_dataset_portfolio.md` |
| B2 | Open imaging downloads with hashes and manifests | COMPLETE AND VERIFIED (Montgomery, Shenzhen, ISIC 2016, PAD-UFES-20); SIPaKMeD PARTIALLY COMPLETE (stopped by user) | `DATA\imaging_raw\`, `REPO\imaging\data\manifests\` |
| B3 | Imaging QC reports | COMPLETE AND VERIFIED | `REPO\imaging\data\reports\*_qc.json`, `*_splits.json` |
| C1 | 4 notebooks | COMPLETE AND VERIFIED locally (SMOKE); COMPLETE — NOT YET EXECUTED IN TARGET ENVIRONMENT (Colab) | `REPO\imaging\notebooks\0*.ipynb`, `execution_status.json` |
| C2 | Imaging baselines (weights, metrics, confusion matrices, CAM, overlays, model cards) | COMPLETE AND VERIFIED for chest X-ray (segmentation + TB classification) and skin (6-class + lesion segmentation); cytology NOT STARTED (user decision) | `REPO\imaging\models\<name>\`, `DATA\imaging_processed\models\<name>\` |
| D | Imaging Lab in the app | COMPLETE AND VERIFIED | `REPO\desktop\renderer\js\pages\imaging.js`, `main\imaging.js` |
| E | 15 physiological datasets with status | COMPLETE AND VERIFIED | workbook sheet "ALL 15 DATASETS"; `DATA\processed\processing_status.json` |
| F | Adapters, unit audit, derived parameters | COMPLETE AND VERIFIED | `REPO\analysis\pipeline\process_physio.py`, `analysis\features_v2.py`, `analysis\ecg.py`, `DATA\processed\` |
| G | Excel workbook | COMPLETE AND VERIFIED | `DATA\processed\K_Hacks_Physiological_Dataset_Features_and_QC.xlsx` (+ `_verification.json`) |
| H | Screening baselines | COMPLETE AND VERIFIED | `REPO\analysis\screening\results\`, `DATA\processed\models\screening_*.joblib` |
| I1 | Historical replay adapter + page | COMPLETE AND VERIFIED | `REPO\replay\replay_server.py`, app page Recorded Replay |
| I2 | Multi-patient Ward View + explainable alerts | COMPLETE AND VERIFIED | `REPO\desktop\renderer\js\pages\wards.js`, `js\core\alerts.js` |
| I3 | ESP32 integration (bridge, firmware, guide) | Bridge COMPLETE AND VERIFIED; firmware COMPLETE — NOT YET EXECUTED IN TARGET ENVIRONMENT | `REPO\hardware\`, `REPO\docs\esp32_integration.md` |
| I4 | Offline readiness check | COMPLETE AND VERIFIED | `REPO\tools\offline_readiness_check.py`, `REPO\docs\offline_readiness_report.md` |
| J1 | Team preparation plan | COMPLETE AND VERIFIED | `REPO\docs\pre_event_team_preparation_plan.md` |
| J2 | Tests, Engine hashes, TODO, architecture, handoff, file inventory | COMPLETE AND VERIFIED | `REPO\docs\TODO.md`, `docs\desktop_app_architecture.md`, `.handoff\`, `docs\file_inventory.md` |

## 3. Laptop and environment (Phase 0)

| Item | Value |
|---|---|
| CPU | Intel i5-1235U, 10 cores / 12 threads |
| RAM | 7.7 GB (0.7–0.8 GB free while training; the Claude app and the browser hold about 1.5 GB) |
| GPU | Intel Iris Xe; no CUDA |
| Disk | about 10 GB free on C: after downloads |
| Acceleration test | ResNet-18, batch 16, 224 px: CPU 12.1 img/s vs DirectML 14.8 img/s (needs torch 2.4.1 in a separate venv). Decision: CPU, documented in `REPO\imaging\models\accel_benchmark.json` |
| Python | venv 3.12.10: torch 2.15.0+cpu, torchvision 0.29.2, onnxruntime 1.32.0, pandas 3.1.2, scikit-learn 1.10.0, wfdb 6.2.0, websockets 15.0.1 |
| Node / Electron | Electron 45.7.0, electron-builder 26.18.0, Playwright 1.65.2, onnxruntime-web 1.31.1 |

## 4. Engine integrity

The 7 files in `REPO\engine` were hashed before the work and again at the end. All 7 are identical: config.py `B423385A…B065B6`, README.md `152D6967…F2E`, requirements.txt `9EC82817…6943`, server.py `9F350D48…0E38`, simulator.py `4CEBD6DB…6375`, test_client.py `D03DC861…A190`, test_engine.py `ECD7BAA4…1D80`.

- Schema 0.1 and port 8765 are unchanged.
- Every new data path is a separate program: replay on 8766, ESP32 bridge on 8767/8768.
- Engine tests: 47/47 pass on Windows with the CPU idle. During heavy training, 2 timing-sensitive tests failed (sequence 9 vs 8) and passed on re-run, so they are load-sensitive, not a code change.

## 5. Simulation Lab redesign (A)

The Simulation Lab now has three primary modes:

- **Digital patient.** A particle and mesh silhouette. The pulse is timed to the displayed heart rate and the chest motion to the displayed respiratory rate, with telemetry call-outs. Colours do not encode severity.
- **Hardware path.** An ASCII pipeline: sensors → ESP32 → preprocessing → Wi-Fi → WebSocket → app. Each stage is tagged SIMULATED, CONNECTED or ACTIVE, and the "Actual hardware" option stays disabled until real hardware has been tested.
- **Exploded module.**

The Lab also has scenario cards with preview curves, a signal strip, a timeline and a session panel, plus controls for speed, density, contrast, hold/run and reduced motion.

Verified on the packaged app at 1280×720, 1366×768, 1600×900 and 1920×1080, in dark, light and system themes:

- reduced motion respected;
- performance: 409 frames sampled, 7 slower than 33 ms, worst 101 ms;
- resources cleaned up when the window closes.

One defect was found and fixed during review: the temperature call-out overlapped the header text in Digital patient mode.

Screenshots: `DATA\screens_v04\lab-*.png`.

## 6. Desktop app v0.4: build and packaged testing

| Item | Result |
|---|---|
| Installers | `BUILD\dist\KHacks-Monitor-Setup-0.4.0.exe` (SHA-256 `0BDDC1AB1D967497…`), `BUILD\dist\KHacks-Monitor-0.4.0-portable.exe` (`3514AA987CD43557…`). Both unsigned |
| Unit tests | 17/17 pass (Windows) |
| Packaged end-to-end (Playwright driving `KHacksMonitor.exe`) | 14 passed, 1 skipped. The Unity stand-in test runs on Linux only |
| New pages covered | Imaging Lab with and without a model, ward view, replay against the real adapter with a synthetic recording, Simulation Lab at 4 sizes × 3 themes |
| Version string | v0.4 in the sidebar and `package.json` |

Build note: the build script's `npm ci` step failed under PowerShell's strict error mode, because npm writes warnings to stderr. The build was therefore run step by step. Fixing the script is in the TODO.

## 7. Imaging datasets: acquisition (B)

Access categories:

- **A:** open licence.
- **B:** public, with terms set by the provider.
- **C:** registration or a signed agreement required.
- **D:** not usable here.

| Dataset | Category | Result |
|---|---|---|
| NLM Montgomery | B | 554 files, 618.6 MB, 0 integrity failures (MD5 = ETag) |
| NLM Shenzhen | B | 5,334 files, 3,798.8 MB, 0 failures |
| ISIC 2016 Task 1 | A (CC-0) | 4 zips, 882.9 MB, 0 failures |
| PAD-UFES-20 | A (CC BY 4.0) | 4 files, 3,592.7 MB, 0 failures (publisher SHA-256) |
| SIPaKMeD | B | stopped by the user at about 0.6 GB (partial `.part` file kept) |
| CheXpert, MIMIC-CXR, VinDr-CXR, PadChest | C | BLOCKED — ACCESS REQUIRED (agreements are personal; nothing was signed on anyone's behalf) |
| HAM10000, ISIC 2018–2020 | B (non-commercial; Dataverse click-through) | not downloaded; the user must accept the terms personally |
| LBC Pap smear (Hussain 2019) | A (CC BY 4.0) | recommended next download |
| Herlev, CRIC, retinal / ultrasound / histopathology | C/D | licence not verified: reference only |

22 datasets are listed in total. NLM data is refused in Colab by a guard in the notebooks.

## 8. Imaging QC

| Dataset | Images | Decoded | Exact duplicates | Groups | Classes | Masks aligned |
|---|---|---|---|---|---|---|
| Montgomery | 138 | 138 | 0 | 138 | normal 80 / TB 58 | 138 |
| CXR TB (Montgomery + Shenzhen) | 800 | 800 | 0 | 800 | normal 406 / TB 394 | 138 (Montgomery) |
| ISIC 2016 Task 1 | 1,279 | 1,279 | 4 | 1,279 | (segmentation) | 1,279 |
| PAD-UFES-20 | 2,298 | 2,298 | 15 | 1,373 patients | BCC 845, ACK 730, NEV 244, SEK 235, SCC 192, MEL 52 | — |

**Leak found and fixed in ISIC 2016:** 3 official test images are byte-identical copies of training images (IDs 0000279/0000280, 0001184/0001484, 0001385/0001685). Those test copies are now excluded from test, leaving 376 test images; `REPO\imaging\khimg\qc.py` makes this rule automatic.

PAD duplicates are kept within one patient group by the grouping rule, so they cannot leak across splits.

## 9. Notebooks (C)

| Notebook | Local (laptop, SMOKE) | Colab |
|---|---|---|
| 00 Dataset Audit | EXECUTED LOCALLY WITHOUT ERRORS (21 s) | NOT EXECUTED IN GOOGLE COLAB |
| 01 Classification Baseline | EXECUTED LOCALLY WITHOUT ERRORS (703 s) | NOT EXECUTED IN GOOGLE COLAB |
| 02 Explainability (CAM) | EXECUTED LOCALLY WITHOUT ERRORS (38 s) | NOT EXECUTED IN GOOGLE COLAB |
| 03 Segmentation Baseline | EXECUTED LOCALLY WITHOUT ERRORS (509 s) | NOT EXECUTED IN GOOGLE COLAB |

- The notebooks are generated from the project code (`build_notebooks.py`), so the training code and the notebooks cannot drift apart.
- Two template bugs were found by actually executing the notebooks, and both were fixed:
  - a doubled brace in the data cell;
  - a missing import in notebook 01.
- The executed copies contain image outputs, so they stay in `DATA\notebook_runs\`.

## 10. Imaging baselines (C)

All splits are group-aware with seed 2026. The test set was never used for training or model selection. Everything ran on the laptop CPU.

| Model | Data / split (train / val / test) | Held-out test result (95 % bootstrap CI) | Notes |
|---|---|---|---|
| `montgomery_unet_256` lung segmentation (U-Net, from scratch) | Montgomery 98 / 20 / 20 | Dice 0.979 (10th percentile 0.972), IoU 0.959, pixel sensitivity 0.981, specificity 0.992 | Run stopped by the user at epoch 38; the best validation checkpoint was finalised without further training |
| `cxr_tb_resnet18_224` TB vs normal (ResNet-18, ImageNet) | Montgomery + Shenzhen 572 / 114 / 114 | accuracy 0.825 (0.754–0.895), AUROC 0.920 (0.868–0.959), AUPRC 0.931; TB sensitivity 0.714, specificity 0.931; ECE 0.102 | Misses about 29 % of TB images at the 0.5 threshold, so it is not a screening tool |
| `pad_ufes_20_resnet18_224` 6 skin classes (ResNet-18) | PAD-UFES-20 1,640 / 329 / 329 images (patient-grouped) | accuracy 0.684 (0.635–0.736), balanced accuracy 0.659, macro-F1 0.596 (0.524–0.659), macro one-vs-rest AUROC 0.884 (0.857–0.911); ECE 0.075 | Sensitivity: BCC 0.83, NEV 0.80, ACK 0.66, SEK 0.41, SCC 0.25; MEL 7/7 but only 7 test images. Early-stopped; best epoch 2 |
| `isic2016_task1_unet_192` lesion segmentation (U-Net) | ISIC 2016 766 / 134 / 376 (3 duplicated test images excluded) | Dice mean 0.893, median 0.929, 10th percentile 0.807; IoU 0.823; pixel sensitivity 0.906, specificity 0.965 | Stopped by its 60-minute budget at epoch 40, still improving slightly |

ONNX export check (largest logit difference, PyTorch vs onnxruntime): 2.7 × 10⁻⁶ to 6.9 × 10⁻⁶ across the 4 models.

The CAM images (`cam_examples.png`) and overlays contain dataset images, so they were not uploaded for review. They are on the laptop next to each model for the team to inspect.

Every model has these files, in both `REPO\imaging\models\<name>\` and `DATA\imaging_processed\models\<name>\`:

- `metrics.json`: held-out test, 95 % bootstrap CIs, calibration;
- `config.json`, `model_card.md`, a training log and the ONNX parity check;
- classifiers also have a confusion matrix and `cam_examples.png`; segmenters have `overlays.png`;
- weights stay local.

Weights may be shared only where the data licence allows: ISIC (CC-0) and PAD (CC BY 4.0). They may not be shared for the NLM sets.

## 11. Imaging Lab (D)

- **Input:** drag-drop or Choose image, with zoom, pan and fit. File names and EXIF are not read.
- **Model selection:** models are loaded by name only.
- **Inference:** real local inference with onnxruntime-web (WASM, single thread). Classifiers show CAM heatmaps; segmenters show mask overlays. The results panel shows provenance and held-out metrics.
- **No model loaded:** the app shows "Image preview only — no prediction has been generated." and Run stays disabled (tested).
- **Privacy:** images are never sent to Nemotron or any network service. The CSP allows only `'self'` and loopback WebSockets.
- **Parity on the packaged app:** for `montgomery_unet_256`, Python's mean mask probability is 0.012393389 and the app's is 0.012393388 (difference 5 × 10⁻¹⁰); inference took 1.45 s. All 4 trained models were checked the same way in the packaged app: largest difference 5.2 × 10⁻⁷ (PAD classifier probabilities); same top class in both; 0.2–0.8 s per image.

## 12. Physiological datasets: all 15 (E)

| Status | Datasets |
|---|---|
| READY | VitalDB subset (40 cases), BIDMC (53), MIMIC-IV demo, eICU-CRD demo, Apnea-ECG (35 labelled records), MIT-BIH (48) |
| DOWNLOADED | PTB-XL (metadata + 3 records) |
| LEGAL HOLD | PhysioNet Challenge 2019 (licence UNRESOLVED), UQ Vital Signs, CapnoBase TBME, WESAD |
| ACCESS REQUIRED | MIMIC-IV, eICU-CRD (credentialed) |
| UNAVAILABLE | Barcelona SICU (about 80 GB) |
| NOT DOWNLOADED | PPG-DaLiA (deferred for storage) |

All 7 original pilot sets plus the expanded sets (MIT-BIH full, Apnea-ECG full, BIDMC full, VitalDB subset) were processed.

## 13. Adapters, unit audit and derived parameters (F)

There is a separate adapter per dataset. Identifiers are hashed with a salt.

**Unit audit:**

| Dataset | Finding |
|---|---|
| eICU | 2,912 temperatures flagged as likely °F; negative blood pressures excluded |
| MIMIC | FiO₂ values that contradict their declared unit are excluded and counted |
| Challenge 2019 | not processed (legal hold) |
| BIDMC | timestamps checked |
| PTB-XL | age 300 treated as the dataset's privacy code for over 89 |
| Apnea-ECG | units checked |

**Derived parameters** (formula version `khacks-derived/2.0`):

- pulse pressure;
- estimated MAP, kept separate from measured MAP;
- shock index (SI) and modified shock index (MSI);
- ROX, only when all inputs are present;
- time-series statistics;
- ECG R-peaks (detector pooled sensitivity 0.960, positive predictivity 0.996 on MIT-BIH);
- HRV (37 MIT-BIH records; BIDMC ECG HR vs monitor HR mean absolute difference 0.47 bpm);
- RR-tachogram band powers for apnea.

**NEWS2:** implemented per RCP 2017, but not calculable in any dataset, because no dataset has all 7 inputs (ACVPU and supplemental O₂ are missing).

ROX in VitalDB (anaesthetised, ventilated patients) is computed but marked not interpretable.

Outputs: `DATA\processed\{timeseries, feature_tables, summaries, qc, logs}`.

## 14. Excel workbook (G)

`DATA\processed\K_Hacks_Physiological_Dataset_Features_and_QC.xlsx` has 9 sheets: READ ME, ALL 15 DATASETS, FEATURE AVAILABILITY, FORMULA CATALOGUE, QC SUMMARY, CALCULATED FEATURE SUMMARIES, PROCESSING STATUS, UNRESOLVED ITEMS, PROVENANCE.

- It was generated by `REPO\analysis\pipeline\build_workbook.py` from the outputs, re-opened and verified: `ok: true`, 11/11 checks, 0 identifier-like cells.
- Feature cells: 36 CALCULATED, 62 NOT AVAILABLE, 56 LEGAL HOLD, 28 ACCESS REQUIRED, 28 DOWNLOAD REQUIRED.
- It was rebuilt after the apnea re-processing.

## 15. Screening baselines (H)

| Task | Split | Result |
|---|---|---|
| Arrhythmia (MIT-BIH, AAMI N/S/V/F/Q) | inter-patient (de Chazal DS1 / DS2) | accuracy 0.819, macro-F1 0.400; one-vs-rest AUROC V 0.993, F 0.938, N 0.901, S 0.859 |
| Apnea (Apnea-ECG, per minute) | 5-fold GroupKFold by record | AUROC 0.818, sensitivity 0.611, specificity 0.844, F1 0.656 (was 0.738 before the spectral features) |
| Deterioration | — | deterministic rules only (Ward View); Challenge 2019 excluded (legal hold) |

## 16. Historical replay, Ward View and alerts (I)

**Replay adapter** (`ws://127.0.0.1:8766`):

- Offers only openly licensed processed recordings (BIDMC, VitalDB, eICU demo, MIMIC-IV demo), at 6 speeds, with seek and markers.
- Missing values stay missing.
- The banner reads "RECORDED HISTORICAL DATA — NOT LIVE PATIENT MONITORING".

**Ward View:** 8 synthetic beds with explainable rules:

- HR rise ≥ 6 bpm within 60 s;
- SpO₂ below 96 % for 30 s;
- RR rise ≥ 2 within 120 s;
- temperature fall ≥ 0.2 °C within 120 s.

These are demonstration thresholds tuned to synthetic data, not clinical alarms.

## 17. ESP32 integration (I)

`REPO\hardware\esp32_bridge.py`:

- **Ingest:** the ESP32 connects to `ws://<LAN IP>:8767/ingest`. Each message needs the shared token. One device at a time; range checks; rate limit.
- **Output:** schema 0.1 frames to the app on `ws://127.0.0.1:8768`, with `source: "esp32-hardware"` and quality measured / stale / rejected / missing. Values are never invented.
- **Tests:** 3/3 pass on Windows.

The Live page shows a "Hardware" banner for these frames.

Firmware starter `REPO\hardware\esp32_firmware\khacks_esp32\khacks_esp32.ino` has NOT been compiled or flashed: no board or toolchain was available. The guide is `REPO\docs\esp32_integration.md`.

## 18. Offline readiness (I)

`tools\offline_readiness_check.py` reports **READY**. It checked:

- 16 packages import;
- the Engine streams at 10.0 Hz on loopback;
- the replay adapter and bridge start;
- CSP is `default-src 'none'` and connect-src is loopback only;
- no remote URLs appear in the renderer;
- the ONNX WASM runtime is bundled;
- the workbook is present and verified;
- processed time series, imaging and screening models, and both installers are present.

Warning: Nemotron (llama-server) was not running at check time. Start it with the `C:\AI` launcher before the demo.

To do on 16 Dec: re-run with Wi-Fi off.

## 19. Team preparation plan (J)

`REPO\docs\pre_event_team_preparation_plan.md` covers:

- day-by-day tasks for 11–16 Dec per person;
- an hour-by-hour plan for the event, including cover for Saiyugan's 18 Dec 09:00–12:00 exam;
- branches by problem-statement type;
- 15–18 h of independent lanes each for Neharikaa and Shreehan;
- prompting rules for Claude and checklists.

## 20. Security, privacy and licensing

- No patient-level data or image was uploaded to Claude, ChatGPT, Vercel, GitHub or Colab. Container-side work used code and synthetic fixtures only.
- The Vercel token (`dashboard\.env.local`) and `.vercel\` were never read, copied or deployed, and they are skipped by the inventory tool. There was no production promotion and no public repository.
- No agreement was accepted or signed on anyone's behalf. No access control was bypassed.
- `C:\VivadoSetup` is still present. The Nemotron launcher in `C:\AI` was not modified.
- Nothing was deleted. Partial downloads were kept, and only processes started during this work were stopped, by PID.
- Weights for NLM-trained models are for the team only.

## 21. Blockers, deviations and unresolved items

| Item | Status |
|---|---|
| Colab execution of the notebooks | COMPLETE — NOT YET EXECUTED IN TARGET ENVIRONMENT (needs a Colab session; the NLM sets must not go there) |
| CheXpert / MIMIC-CXR / VinDr / PadChest / MIMIC-IV / eICU-CRD full | BLOCKED — ACCESS REQUIRED |
| Challenge 2019, UQ, CapnoBase, WESAD | BLOCKED — LICENCE UNRESOLVED (legal hold) |
| SIPaKMeD cytology baseline | NOT STARTED — stopped by the user's decision |
| ESP32 firmware on real hardware | COMPLETE — NOT YET EXECUTED IN TARGET ENVIRONMENT |
| Unity build | NOT STARTED in this brief (owner: Saiyugan) |
| Code signing of the installers | NOT STARTED (needs a certificate) |
| `build-desktop.ps1` fails under strict error mode | open; the workaround is documented in §6 |
| Engine tests are timing-sensitive under heavy CPU load (2 failures while training, 47/47 when idle) | |
| NEWS2 | implemented, but not calculable from any available dataset |

## 22. File inventory and next steps

Full list with sizes and hashes: `REPO\docs\file_inventory.md` (generated). Handoff: `REPO\.handoff\handoff.md`. TODO: `REPO\docs\TODO.md`.

Next steps, in order:

1. Each teammate installs `KHacks-Monitor-0.4.0-portable.exe` and walks through the app.
2. Shreehan compiles the firmware for the actual board.
3. Saiyugan connects Unity to the Engine.
4. Run the offline check with Wi-Fi off on 16 Dec.
5. On 17 Dec, ask the organisers before reusing any pre-built code.
