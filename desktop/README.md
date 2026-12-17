# K! Hacks Monitor (desktop app, v0.3)

A Windows desktop app for the K! Hacks Engine. It shows:

- live synthetic telemetry from the Engine;
- a Simulation Lab window;
- local Nemotron AI summaries;
- the clinical dataset registry (aggregate QC only);
- a launcher window for the future Unity simulation.

**Engineering demonstration with synthetic data. Not a medical device.**

Design and security details: `../docs/desktop_app_architecture.md`


## Install (Windows 11)

1. Get `KHacks-Monitor-Setup-0.3.0.exe` from `%USERPROFILE%\khacks-build\khacks-final\desktop\dist\`.
   - Or use `KHacks-Monitor-0.3.0-portable.exe`, which needs no install.
2. Run it. It is **not code-signed**, so Windows SmartScreen will warn: click **More info → Run anyway**.
3. Open **K! Hacks Monitor** from the Start menu.


## Use it

1. Start the Engine: `cd engine` then `python server.py`. Add `set ENGINE_SCENARIO=deteriorating` first if you want that scenario.
2. Optional: start Nemotron with `desktop\tools\Start_Nemotron_Restricted.bat`. It is the same model as `C:\AI\Start_Nemotron.bat`, but it only allows the dashboard origins through CORS.
3. In the app:
   - **Overview** and **Live Monitor** show the Engine.
   - **Simulation Lab** (in the sidebar) opens a second window for the Browser Preview scenarios.
   - **AI Insights → Analyse last 60 s** asks Nemotron for a summary. It takes about 30–60 s, and you can switch pages meanwhile.
   - **Appearance** sets the theme, accent, chart palette and the optional Visual Lab effects.

The app works without the Engine or Nemotron. It shows them as offline.


## THODAR Records (hospital dashboard)

The **THODAR Records** group in the sidebar (Records Overview, Patients, Account) shows patient records from the local THODAR backend (`backend/`, `http://127.0.0.1:8770`; start it as described in `backend/README.md`).

- Sign in with a backend account. The development demo accounts are in `backend\var\dev_credentials.txt`; all demo records are synthetic.
- The login token is held by the app's **main process** (`main/thodar.js`) for the current session only. Pages never see it, and it is never written to disk. Pages can only request a fixed list of operations.
- What each user can see is decided by the backend, not by the app: a clinician sees records registered at their hospital or shared with it by the patient; a hospital administrator sees staff accounts but no records.
- The records server address can be changed in **Settings**. Changing it signs you out.
- Tests:
  - `node --test tests/unit/thodar.test.mjs` runs against stub servers.
  - `node tests/integration/records_browser.mjs` drives the real pages and the real backend in installed Microsoft Edge. It needs `playwright-core` from the build copy and works on a temporary **copy** of the demo database, on port 8771.

## Develop

```
cd desktop
npm ci
npm run sync        # copies dashboard/telemetry.js, preview_sim.js, ai_insights.js + fonts, icons, catalogue
npm start
npm run test:unit
npx playwright test --config tests/e2e/playwright.config.mjs
```

- Full build and package, outside OneDrive: `powershell -ExecutionPolicy Bypass -File tools\build-desktop.ps1`
- Test a packaged build: `set KHACKS_APP_EXE=<path>\KHacksMonitor.exe` before running Playwright.
- Real Nemotron check (uses your running Engine on 8765 and llama-server on 8080, read-only): `node tests/manual/real_nemotron.mjs`

**Shared code rule:** edit `dashboard/*.js`, then run `npm run sync`. A unit test fails if the copies differ.


## Folder map

| Path | What |
|---|---|
| `main/` | Electron main process: windows, IPC, preferences, Nemotron proxy, Unity launcher, input validation |
| `preload/` | The only bridge (`window.khacks`) between pages and the main process |
| `renderer/` | Pages, styles, charts, themes, Visual Lab (`js/shared/` is generated) |
| `scripts/` | Build-time sync of shared code, fonts, icons and the dataset catalogue |
| `tests/unit`, `tests/e2e`, `tests/manual` | Node unit tests, Playwright Electron tests, manual real-model check |
| `tools/` | Build script and the restricted Nemotron launcher |
| `build/` | App icon |
