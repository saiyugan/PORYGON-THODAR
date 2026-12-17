# K! Hacks 4.0 — pre-event team preparation plan

**Team:** Saiyugan (lead, Unity simulation, integration), Neharikaa (dashboard / desktop UI, Imaging Lab, presentation), Shreehan (ESP32 hardware, sensors, data checks)
**Event:** offline 24-hour Health Tech final at CEG, 17 Dec 08:00 → 18 Dec 14:00. Fresh problem statement announced on the day.
**Clash:** Saiyugan's Computer Architecture exam is 18 Dec 09:00–12:00. Neharikaa and Shreehan hold the table and the demo during those hours.

## Ground rules (apply to everything we bring)

1. **The pre-event code is preparation.** We ask the organisers on the morning of 17 Dec, before writing anything, whether pre-built components may be used. If they say no, we keep only knowledge and checklists, and we rebuild during the event. Whatever we reuse is disclosed in the final pitch.
2. **No real patient data leaves the laptop.** Nothing goes to Claude, ChatGPT, Vercel, GitHub or Colab. The NLM chest X-ray sets never go to Colab.
3. **Labels stay honest.** Synthetic data is labelled SIMULATED, replays are labelled RECORDED HISTORICAL, and hardware data is labelled as hobby sensors. Never say "diagnosis" or "clinical-grade".
4. **The Engine is locked.** Schema 0.1 on `ws://127.0.0.1:8765` does not change. New data paths are separate adapters: replay on 8766, ESP32 bridge on 8767/8768.
5. **Nemotron explains; it never decides.** It writes a summary of numbers the deterministic code has already computed. Alerts come only from fixed rules.

## What is ready to show (v0.4)

| Component | Where | State |
|---|---|---|
| Engine (simulated vitals, 10 Hz, 3 scenarios) | `engine/` | locked, 47 tests |
| Desktop app K! Hacks Monitor v0.4 | `desktop/`, installers in `%USERPROFILE%\khacks-build\khacks-final\desktop\dist` | 17 unit + 14 packaged end-to-end tests pass |
| Simulation Lab redesign (digital patient, ASCII hardware path, exploded module) | app → Simulation Lab | done |
| Ward View (8 synthetic beds, explainable rule alerts) | app → Ward View | done |
| Recorded Replay (BIDMC, VitalDB, eICU and MIMIC demo) | `replay/replay_server.py` + app | done |
| Imaging Lab (local ONNX inference, CAM / mask overlays) | app → Imaging Lab | done; lung segmentation model ready, more models being trained |
| ESP32 bridge + firmware starter | `hardware/`, `docs/esp32_integration.md` | bridge tested; firmware not compiled yet |
| Physiology features + Excel workbook | `~/khacks-data/processed/` | verified |
| Arrhythmia / apnea screening baselines | `analysis/screening/` | inter-patient / record-grouped results |
| Colab notebooks 00–03 | `imaging/notebooks/` | see `execution_status.json` |
| Offline readiness check | `tools/offline_readiness_check.py` | READY (Nemotron must be started separately) |

## Days before the event

| Day | Saiyugan | Neharikaa | Shreehan |
|---|---|---|---|
| **Fri 11 Dec** | Unity: connect to `ws://127.0.0.1:8765` and show the 4 values on a 3D patient | Install v0.4 portable on her laptop; click through every page and note anything unclear | Arduino IDE + esp32 core + WebSockets library; compile `khacks_esp32.ino` for the exact board |
| **Sat 12 Dec** | Unity: scenario colours off, pulse/breath animation driven by HR/RR | Practise the Imaging Lab flow with a public image; write 5 demo talking points | Wire one sensor (MAX30102 or temperature); read it over Serial; replace one `read_*()` stub |
| **Sun 13 Dec** | Bring Nemotron up with the `C:\AI` launcher; test AI Insights end to end | Replay demo: load BIDMC record 1, ×60, point out the markers | Bridge test on the laptop with the real board; try the hotspot fallback |
| **Mon 14 Dec** | Exam study (priority) | Prepare a 3-slide skeleton: problem, our system, safety and honesty | Record a 5-minute self-measurement session, labelled who/what/when |
| **Tue 15 Dec** | Exam study; 30-minute integration check in the evening | Dry-run the pitch (3 min) using only the app | Hardware box: board, sensors, cables, power bank, USB hub |
| **Wed 16 Dec** | Charge everything; run `tools/offline_readiness_check.py` with Wi-Fi **off** | Print the checklists below | Spare ESP32 + spare sensor if available |

## Event day plan

### 17 Dec

| Time | Everyone |
|---|---|
| 08:00–09:00 | Read the problem statement twice. Ask the organisers about reuse of pre-built code (rule 1). Decide which branch below applies. |
| 09:00–10:00 | Write a one-page plan: user, problem, the one demo moment, what is measured, what is simulated. |
| 10:00–13:00 | Build block 1: each person builds their lane (below). |
| 13:00–13:30 | Lunch + integration check: does data flow end to end? |
| 13:30–19:00 | Build block 2: the feature specific to the problem statement. |
| 19:00–20:00 | Dinner + first full demo run, with a timer. |
| 20:00–01:00 | Fix the top 3 issues from the demo run only. Freeze new features at 01:00. |
| 01:00–05:00 | Neharikaa + Shreehan in shifts: polish, screenshots, slides. Saiyugan sleeps (exam at 09:00). |
| 05:00–08:00 | Final README, recorded backup video of the demo, offline check. |

### 18 Dec

| Time | Plan |
|---|---|
| 08:00 | Saiyugan leaves for the exam. Neharikaa owns the laptop + demo; Shreehan owns the hardware. |
| 09:00–12:00 | Neharikaa + Shreehan: rehearse the pitch 3×; answer-sheet for likely judge questions; no new code. |
| 12:00–14:00 | Saiyugan returns; final pitch run; submit. |

## Branches by problem-statement type

| If the statement is about… | Lead feature | Reuse (if allowed) | New work at the event |
|---|---|---|---|
| Continuous monitoring / deterioration / ICU | Ward View + Live + rule alerts | Engine, Ward View, Replay, alerts | Problem-specific rule set with a written rationale; a new scenario in a separate adapter, not in the Engine |
| Wearables / remote patients | ESP32 bridge → Live page | bridge, firmware, Live hardware banner | Sensor that fits the brief; a stale/missing-data story |
| Medical imaging | Imaging Lab | ONNX pipeline, preprocessing parity, model cards | Model for the asked modality (only if open data exists); otherwise the Lab as a workflow with an honest "no model" state |
| Sleep / cardiac rhythm | Screening baselines | arrhythmia and apnea pipelines | UI panel that shows record-level results with limitations |
| Something else | Unity simulation + dashboard shell | app shell, theme, CSP and security setup | Build the domain logic fresh |

## Lanes (what each person can do without waiting for others)

- **Saiyugan:** Unity scene, overall architecture, any new adapter (always separate from `engine/`), final integration.
- **Neharikaa (about 15–18 h of work):** dashboard pages for the problem statement (copy an existing page as a template); slides; demo script; screenshots at 1366×768; README; judge Q&A sheet; she runs the demo while Saiyugan is in the exam.
- **Shreehan (about 15–18 h of work):** sensor wiring and firmware; bridge running; hotspot fallback; recorded hardware session; data-quality notes (what goes stale or missing and why); hardware photo for the slides; backup demo video.

## Prompting rules for Claude Pro (all three)

1. Give Claude the file and the exact goal: "Change only `desktop/renderer/js/pages/wards.js` so that …".
2. Paste the error message in full, and say what you expected to happen.
3. Never paste patient data, `.env` files or tokens.
4. Ask for a test with every change; run it before moving on.
5. If an answer invents a number, a source or a feature, stop and check it in the code.

## Checklists

**Bag:** laptop + charger, ESP32 ×2, sensors, USB cables ×3, power bank, extension board, phone hotspot, printed checklists.
**Before leaving:** offline check READY; installers copied to a USB stick; Nemotron starts; demo video recorded.
**Before the pitch:** Engine running, replay adapter running if used, bridge running if hardware is shown, app on the right page, slides open, timer set.
