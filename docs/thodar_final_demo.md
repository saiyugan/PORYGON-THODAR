# THODAR final demonstration: how to run it

**Everything is synthetic.** All patients, health workers and facilities are fictional. THODAR is a prototype, not a medical device, and not clinically validated. Everything runs on this laptop only (127.0.0.1); nothing is exposed to the network.

## What is where

| What | Path |
|---|---|
| THODAR Field app (ASHA worker and nurse), source | `C:\Users\9a34s\OneDrive\Desktop\khacks-final\desktop\renderer\field.html`, `renderer\js\field\field.js`, `renderer\styles\field.css`; main process `desktop\main\main.js` (field mode), `desktop\main\thodar.js` |
| Electron runtime (installed on E:) | `E:\THODAR_runtime\node_modules\electron\dist\electron.exe` (Electron 45.7.0) |
| Backend (FastAPI) | `C:\Users\9a34s\OneDrive\Desktop\khacks-final\backend` |
| Isolated demo database and accounts | `E:\THODAR_demo\thodar_demo.db` (pristine copy `thodar_demo_pristine.db`), `E:\THODAR_demo\demo_credentials.txt` |
| Launch / reset scripts | `tools\demo\Start_THODAR_Demo.cmd`, `tools\demo\Reset_THODAR_Demo.cmd`, `tools\demo\Build_THODAR_Demo_Data.cmd`; shortcut `E:\THODAR_demo\Start_THODAR_Demo.cmd` |
| Unity project | `E:\THODAR\unity_editor` (Unity 6000.3.26f1) |
| Unity scene | `Assets/Scenes/THODAR_Rural.unity` (code in `Assets/THODAR/Rural/`) |
| Unity Windows build | `E:\THODAR\builds\THODAR_Rural\THODAR_Rural.exe` |
| Screenshots | `E:\THODAR_demo\screenshots` (app), `E:\THODAR\screenshots\rural` (Unity) |

## Start

1. Double-click `E:\THODAR_demo\Start_THODAR_Demo.cmd`.
   - A "THODAR backend (demo, port 8772)" window opens. Keep it open.
   - The **THODAR Field** window opens after a few seconds.
2. Start the simulation, either:
   - by double-clicking `E:\THODAR\builds\THODAR_Rural\THODAR_Rural.exe`, or
   - in Unity: open `E:\THODAR\unity_editor`, open `Assets/Scenes/THODAR_Rural.unity`, then press **Play**.
3. In the simulation, the right-hand panel must say **"● LIVE — connected to THODAR"**. If it says "NOT CONNECTED", step 1 is not running, and the simulation only narrates the story.
4. To start a run-through from a clean state: close the backend window, then run `tools\demo\Reset_THODAR_Demo.cmd`. The used database is kept under a timestamped name, not deleted.

## Five-minute walk-through

1. **Unity → Start demonstration → Begin community visit.** Kurinji village; Meena, the ASHA worker, walks to Selvi's home.
2. **Open THODAR.**
   - The live panel shows Selvi's allergy, the PHC care plan, and her stored hourly reports (simulated wearable).
   - In the **THODAR Field** window, click **ASHA worker**. The *Today* screen lists Selvi's "ASHA home visit around 24 weeks". Open it to show the profile, the allergy banner, the care plan and the tabs.
3. **Record visit.**
   - *In Unity:* the button saves the visit to THODAR for real, with headache and swelling of the feet recorded as "ASHA recorded, not verified".
   - *Alternatively, in the app:* **Record visit**, tap the symptoms, then **Save visit**.
4. **Create referral.**
   - Unity, or the app's **Create referral** button, sends it to Thenmalai PHC with the recorded reason.
   - The tracker shows **Sent**, and the referral stays on the ASHA worker's *Today* screen.
5. **Travel to the health centre → Switch to nurse.** In the app, **Switch role → Nurse**: the referral is waiting under *Referred to your facility*. Then **Mark as received**.
6. **Review patient history.** In the app, **Visits & history** shows registration, earlier visits, today's ASHA visit and the referral in one timeline, with who recorded each and where. Clinician-only notes are visible to the nurse only.
7. **Record outcome.** In Unity, or in the app via **Record assessment** (with the outcome), then **Save and send outcome**. The tracker shows **Seen**.
8. **Return to ASHA worker.** Unity, or the app's **Switch role → ASHA worker**: *Today* shows "Seen — outcome recorded", the nurse's note and the new follow-up. Click **I have noted the outcome — close**.
9. **Continuity.** Back in Selvi's **Visits & history**: the whole journey, village to PHC and back, in one record.
10. **Other features (about 1 minute):**
    - **Health data:** the wearable is labelled SIMULATED; open an hourly report.
    - **Overview → Open the demo patient's QR record in the browser:** the complete record opens with no login. Clinician-only notes are excluded.
    - **Older adult:** Unity's **Older adult example (Muthu)**, or in the app (as the nurse) Muthu → **Medicine review (Vēr)**: a possible prescribing cascade for clinician review. Acknowledge or dismiss it.

## Accounts (local demo database only)

`E:\THODAR_demo\demo_credentials.txt`:
- `asha.meena`: ASHA worker, Kurinji Health Sub-Centre
- `nurse.revathi`: nurse, Thenmalai PHC
- `dr.ilango`: doctor, Kodai District Hospital

The app's demo buttons sign in with these accounts through the real backend. The page never sees the passwords.

## Honest limits

- The QR link opens on this laptop only. Phones cannot reach it unless the backend is deliberately exposed to a network, which was not done.
- Wearable data comes from the software simulator and is labelled SIMULATED. No real hardware is connected.
- Vēr's drug-effect reference list has not been checked against current drug labels.
- Clinical entries are synthetic examples typed for the demo. THODAR does not interpret them.
