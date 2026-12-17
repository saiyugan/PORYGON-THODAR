# K! Hacks Monitor: desktop application architecture (v0.3; v0.4 additions at the end)

Last updated: **10 December 2026**

This document covers **Brief C: Dashboard v0.3 / Windows desktop application**. The earlier briefs are:

- Brief A: Dashboard v0.2 / desktop application
- Brief B: Multi-dataset portfolio and derived parameters

The application lives in `desktop/`. It is an **engineering demonstration with synthetic data**. It is not a medical device and makes no diagnosis, triage or treatment decision.


---

## 1. Decision record (ADR-001): Electron, not Tauri

**Status:** accepted, 10 Dec 2026.

**Context.** We need a Windows desktop app that:

- reuses the existing dashboard JavaScript (`telemetry.js`, `preview_sim.js`, `ai_insights.js`);
- opens a second window (Simulation Lab) and a third (Unity launcher);
- talks only to loopback services: the Engine on `ws://127.0.0.1:8765` and Nemotron on `http://127.0.0.1:8080`;
- can be built and tested on the team laptop before 17 Dec.

**Options considered**

| Option | For | Against |
|---|---|---|
| **Tauri 2** | Small installer (a few MB); uses the WebView2 already on Windows; Rust backend | Needs Rust (`cargo`, `rustc`) and the MSVC build tools. Neither is installed on the laptop (checked: `cargo`/`rustc` not found). Several GB of setup, and a new language for the team, a week before the event |
| **Electron 45** | Runs the existing HTML/JS unchanged; Node is already installed (v26.13.0); mature security model (sandbox, context isolation, preload); Playwright drives it directly for tests | Large installer (about 120 MB); bundles its own Chromium |
| Plain browser / PWA | No install | Cannot open a native launcher for Unity; mixed-content and Local Network Access prompts; no controlled main process for the Nemotron proxy |
| .NET / WPF + WebView2 | Native | Rewrites the UI; no reuse |

**Decision.** Electron 45.7.0 with electron-builder 26.18.0.

**Consequences**

- Installer size is about 120 MB. That is acceptable for a demo laptop.
- Security has to be configured explicitly (Section 7). It is, and it is tested.
- Revisit Tauri after the event if a small installer matters.


---

## 2. Processes and windows

```
KHacksMonitor.exe  (Electron main process, Node)
 ├─ preferences.json   (%APPDATA%\khacks-monitor, atomic writes)
 ├─ Nemotron proxy     main/nemotron.js → http://127.0.0.1:8080  (2 paths only)
 ├─ Unity launcher     main/unity.js    → KHacksUnity.exe (not built yet)
 │
 ├─ Main window   app://khacks/index.html   (sandboxed renderer)
 │    ├─ EngineStream   ws://127.0.0.1:8765  (read-only, schema 0.1)
 │    ├─ PreviewStream  in-page simulator (Engine v0.3 rules)
 │    └─ BroadcastChannel "khacks-bus": snapshots at 5 Hz →
 ├─ Simulation Lab window  app://khacks/lab.html   (popup)
 └─ Unity window           app://khacks/unity.html (popup)
```

- **The main window owns both data streams.** The Lab window does not open its own WebSocket. It receives snapshots and sends back validated preview commands (start, pause, stop, reset, scenario, speed).
- **Engine Live and Browser Preview are never mixed.** Each has its own history, label and colour tag. The top-bar switch selects which one the pages show.
- Child windows are reused if already open, and they close with the main window.
- The app is single-instance.
- Window size and position are remembered and checked against the current screens.


---

## 3. Pages

| Page | What it shows |
|---|---|
| Overview | Stream status (Engine, Preview, Nemotron), four readouts, a 60 s first/last/trend table, links to the other pages |
| Live Monitor | Value, unit, source, quality, sequence number and timing per measurement |
| Trends & Graphs | Four charts, 30 s / 1 / 5 / 15 min. Each has an axis title with the unit, a time axis, a legend, hover tooltips, gaps for disconnections, and an empty state |
| Simulation Lab | Separate window (Section 2) |
| AI Insights | Nemotron analysis (Section 5) |
| Clinical Data Lab | The 15-dataset registry with licence and access tags, plus the **aggregate-only** QC summaries. No raw data is bundled |
| Events & Alerts | Connection and app events only. **No clinical alarms.** The page says so |
| Unity Simulation | Status of the Unity build and a button that opens the Unity window |
| Appearance | Theme, accent colour, chart palette, density, motion, and the Visual Lab |
| Settings | Loopback-only endpoints, about, diagnostics, reset preferences |


---

## 4. Design system

- **Themes:** dark, light, system. Tokens are in `renderer/styles/tokens.css`. They apply to all three windows and follow the Windows setting live in "system" mode.
- **Accent:** a real colour picker, plus 6 presets. Text on the accent is chosen by WCAG contrast (`core/theme.js`).
- **Chart palettes** are separate from the accent: clinical, spectrum, high-contrast, colour-blind-safe (Okabe–Ito based), and monochrome with dash patterns. Status uses shape as well as colour (circle, triangle, square, ring).
- **Type:** bundled Inter and JetBrains Mono (`@fontsource-variable`, offline). **Icons:** Lucide, built into an inline SVG sprite at build time.
- **Layout check:** an automated test opens every page at 1280×720, 1366×768, 1600×900 and 1920×1080, in dark and light. It fails on any clipped or overflowing text. The result on Windows, packaged build: `{}` (no problems).
- **Visual Lab** (Appearance page) has four canvas effects: Explosive View, Particle Portrait, ASCII Animation and Dither Explosion. Each has preview, palette, intensity, speed, reset and off controls.
  - Off by default.
  - Under reduced motion they draw one still frame.
  - They pause when hidden or off-screen, and the frame rate is capped.
  - They are decoration only and never show data.


---

## 5. Nemotron integration

- The renderer cannot make `http://` requests: the CSP blocks them. It asks the main process through IPC (`nemotron:request`).
- The main process allows only `GET /health` and `POST /v1/chat/completions`, to a loopback address. Limits:
  - request body: 64 KB;
  - response: 512 KB;
  - timeout: 180 s;
  - it can be cancelled.
- Only a **bounded numeric summary** is sent: first, last, min, max, mean and trend per measurement, for a 60 s window of the selected stream. No raw series.
- The reply must be JSON in a fixed shape. It is rendered as text only. The app's own numbers are shown beside it as "Observed values".
- **Consistency check:** every trend word in the model's text is compared with the measured trend. Mismatches are listed as warnings.
- **Synthetic-data limitation** (fix for the 10 Dec finding that the model returned no limitations):
  - prompt rule 7 now requires the model to state that the data are synthetic;
  - if it still doesn't, the app adds a notice marked "[Added by the app]".
  - Shared code: `dashboard/ai_insights.js`, `ensureSyntheticLimitation`.
- An analysis keeps running when you switch pages.
- **Real run on Windows (10 Dec 2026)**, packaged app, user's Engine and llama-server:
  - 59.0 s, 621 prompt / 149 output tokens;
  - all four trends correct; consistency check passed;
  - the model itself listed "values are synthetic (simulated), not measured from a patient or sensor".
  - Evidence: `desktop/tests/manual/real-nemotron-result.txt` and `docs/screenshots/desktop-v0.3/real-nemotron-result.png`.

### CORS on llama-server

The desktop app does **not** need CORS, because its requests come from the main process and carry no `Origin`. The hosted dashboard does need CORS.

`desktop/tools/Start_Nemotron_Restricted.bat` starts the same model with:

```
--host 127.0.0.1 --no-webui
--cors-origins https://khacks-dashboard.vercel.app,http://127.0.0.1:8000,http://localhost:8000
--no-cors-credentials
```

Verified on 10 Dec with a temporary second instance on port 8091 (stopped afterwards):

| Origin | `Access-Control-Allow-Origin` returned |
|---|---|
| `https://khacks-dashboard.vercel.app` | echoed (allowed) |
| `http://127.0.0.1:8000` | echoed (allowed) |
| `https://evil.example` | **none** (refused) |
| `null` (file://) | **none** (refused) |

`Access-Control-Allow-Credentials` was `false` in every case, and the web UI returned 404.

**Your current `C:\AI\Start_Nemotron.bat` echoes any origin**, with credentials `true` (checked on the running instance). Use the restricted bat instead. The original is left unchanged.


---

## 6. Unity window

**Status: no Unity build exists.**

- The window says so plainly. It shows what is missing, and the Launch button stays disabled.
- Nothing pretends to be a simulation.
- The automated test of the launcher uses a stand-in program that is clearly labelled as a test fixture. That test runs on Linux and is skipped on Windows.

**Expected build layout** (in the folder you choose with "Choose build folder", or `unity/Build` in development):

```
KHacksUnity.exe
UnityPlayer.dll
KHacksUnity_Data\
```

**Launch protocol.** The main process spawns the exe with `shell: false`, one instance at a time, and these fixed arguments:

```
-screen-fullscreen 0 -screen-width 1280 -screen-height 720
--khacks-engine ws://127.0.0.1:8765 --khacks-launcher 1
```

The Unity app should:

- read `--khacks-engine`;
- connect to it as one more read-only WebSocket client (schema 0.1);
- never send commands.

Stop closes the process. Closing the main window also stops it.

**Build path (for whoever builds it):**

1. Unity 6 LTS, Windows x86_64 standalone, product name `KHacksUnity`.
2. Build into `unity/Build/`.
3. Open the Unity window in the app, then click **Check again**.


---

## 7. Security

| Control | Setting |
|---|---|
| Renderer | `sandbox: true`, `contextIsolation: true`, `nodeIntegration: false`, `webviewTag: false`. DevTools only with `KHACKS_DEVTOOLS=1` |
| Content | Private `app://khacks` scheme with a path-traversal guard. CSP: `default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*` |
| Preload | A frozen `window.khacks` object with named functions only. No `ipcRenderer` is exposed |
| IPC | Accepted only from our own windows with an `app://` URL. Every argument is validated in `main/validate.js` |
| Network | `webRequest` allowlist: `app:`, `data:`, loopback `ws:`. Chromium background networking off. Spell-checker off (it was downloading a dictionary from `redirector.gvt1.com`). A test confirms no external request |
| Navigation | New windows denied, navigation blocked, all permission requests denied, downloads blocked |
| Endpoints | Settings accept only loopback hosts with an explicit port |
| Secrets | `dashboard/.env.local` and `dashboard/.vercel/` are excluded from the build copy and the package. Nothing from them is read |
| Signing | **The installer is not code-signed.** Windows SmartScreen will warn ("More info → Run anyway"). Expected for a student demo |


---

## 8. Build, install and run

```
REM one-time, from desktop\ in PowerShell
powershell -ExecutionPolicy Bypass -File tools\build-desktop.ps1
```

The script:

1. copies the project to `%USERPROFILE%\khacks-build\khacks-final`, outside OneDrive, with no `.env*`, `.vercel`, `node_modules` or `dist`;
2. runs `npm ci`, the sync step, the unit tests and the Playwright tests;
3. packages the app.

Outputs, in `%USERPROFILE%\khacks-build\khacks-final\desktop\dist\`:

| File | Size | SHA-256 |
|---|---|---|
| `KHacks-Monitor-Setup-0.3.0.exe` (installer) | 121,721,724 B | `2853A00F91A612B06A3585AD144289DC4E0E724C69D120D095AFF2749D91ECE0` |
| `KHacks-Monitor-0.3.0-portable.exe` | 110,720,274 B | `9943385B9FF867FA95126AD409E7EBC7F7B7FDD6A52C062D37866FC66C4CB9BE` |
| `win-unpacked\KHacksMonitor.exe` | — | `1D286429D9FC31BD861CF93D999698FBA8A062203B83BF19D13E50C088105D72` |

To run in development: `npm start` from `desktop\`.

Start the Engine (`python server.py` in `engine\`) and, optionally, Nemotron (the restricted bat) first. The app also works with neither: it shows honest offline states.


---

## 9. Tests

| Suite | Where | Result (10 Dec 2026) |
|---|---|---|
| Desktop unit (`npm run test:unit`) | Windows | 11/11 pass, exit 0 |
| Playwright e2e, dev tree | Windows | 9 passed, 1 skipped (Unity stand-in, Linux-only), exit 0 |
| Playwright e2e, **packaged** `KHacksMonitor.exe` | Windows | 9 passed, 1 skipped, exit 0 |
| Layout at 4 sizes × 2 themes | Windows, packaged | no clipping or overflow (`layout-report.json` = `{}`) |
| Real Nemotron analysis from the packaged app | Windows | completed, consistency check passed |

The e2e tests start the real `engine/server.py` on port 8799 (never 8765) and a **fake** llama-server on 8099. The fake proves error handling. It does not prove the model works; the manual real run in Section 5 does.

Logs:

- `desktop/e2e-dev-windows.log`
- `desktop/e2e-packaged-windows.log`
- `desktop/package-windows.log`

Screenshots: `docs/screenshots/desktop-v0.3/`.


---

## 10. Known limitations

- Unsigned installer (SmartScreen warning).
- No Unity build yet.
- No auto-update.
- Windows x64 only; other platforms not tested.
- Charts are bounded to 15 min of history in memory and are not saved.
- Nemotron on a laptop CPU takes about 30–60 s per analysis.


---

## v0.4 additions (10 December 2026, pre-event expansion)

Everything above still holds. v0.4 adds pages and loopback services. The locked Engine, its schema 0.1 and its port 8765 are unchanged; its 7 files were checked by SHA-256 before and after the work.

### Services (all loopback, all separate from `engine/`)

```
engine/server.py            ws://127.0.0.1:8765   simulated vitals (source "simulated")          LOCKED
replay/replay_server.py     ws://127.0.0.1:8766   recorded open datasets (source "recorded-replay")
hardware/esp32_bridge.py    ws://0.0.0.0:8767/ingest  ← ESP32 (token, one device, range checks)
                            ws://127.0.0.1:8768   → app (source "esp32-hardware"; measured/stale/rejected/missing)
llama-server (Nemotron)     http://127.0.0.1:8080 explanation only, via main-process proxy
```

### New pages and windows

| Page | Files | Data | Honesty label |
|---|---|---|---|
| Simulation Lab redesign | `renderer/lab.html`, `js/lab.js`, `js/visual/sim_visuals.js` | Browser Preview or Engine Live | SIMULATED / CONNECTED / ACTIVE stage tags; colours do not encode severity |
| Ward View | `js/pages/wards.js`, `js/core/alerts.js` | 8 in-app synthetic beds (Engine scenario rules, ×5) | SYNTHETIC WARD; alerts are named deterministic rules |
| Recorded Replay | `js/pages/replay.js` + replay adapter | processed open recordings | RECORDED HISTORICAL DATA — NOT LIVE PATIENT MONITORING |
| Imaging Lab | `js/pages/imaging.js`, `js/imaging/preprocess.js`, `main/imaging.js` | local images + local ONNX models | "Image preview only — no prediction has been generated." when no model; practice models, not a diagnosis |
| Live Monitor (change) | `js/pages/live.js` | Engine endpoint may point at the bridge | "Hardware" banner when frames say `esp32-hardware` |

### Imaging Lab data flow

```
file chooser / drag-drop (renderer) → decode in canvas (EXIF and file name not shown)
  → preprocess.js (port of Pillow BILINEAR + L conversion, ImageNet normalisation)
  → onnxruntime-web 1.31.1 (WASM, 1 thread; CSP adds only 'wasm-unsafe-eval')
  → classification: softmax + CAM from last feature map × fc weights
    segmentation: sigmoid mask at the model threshold
Models: main process lists ~/khacks-data/imaging_processed/models/<name>/{model.onnx, model_meta.json, metrics.json};
the renderer asks for a model by NAME only (regex ^[a-z0-9_]{3,64}$, 200 MB cap, path must stay inside the folder).
```

Parity test: the packaged app and Python onnxruntime are given the same synthetic image. For `montgomery_unet_256` the mean mask probability differs by 5 × 10⁻¹⁰ (`desktop/tests/e2e/v04.spec.mjs`).

### Tests (v0.4)

- `npm run test:unit`: 17 tests (imaging list/load guards, preference migration, preprocessing, alert rules).
- Playwright against the **packaged** `KHacksMonitor.exe`: 14 passed, 1 skipped (the Unity stand-in runs on Linux only). Includes 4 sizes × 3 themes for the Simulation Lab, reduced motion, a performance sample (409 frames, 7 slower than 33 ms, worst 101 ms on the laptop), Imaging Lab with and without a model, Ward View, and Replay against the real adapter with a synthetic recording.
- `hardware/test_esp32_bridge.py` (3 tests), `replay/test_replay_server.py` (4 tests).
