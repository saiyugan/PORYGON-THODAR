// End-to-end test of THODAR Field in the REAL Electron app (runtime on E:),
// against the real backend running on a COPY of the demo database.
// Walks the maternal-care story: ASHA visit -> referral -> nurse outcome -> back to ASHA.
//
//   node tests/integration/field_electron.mjs
// Env: THODAR_ELECTRON (default E:\THODAR_runtime\node_modules\electron\dist\electron.exe),
//      PLAYWRIGHT_CORE, DEMO_DIR (default E:\THODAR_demo), SHOTS_DIR (screenshots), VIEWPORTS=1 (also tablet size)
import { spawn } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const DESKTOP = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const BACKEND = resolve(DESKTOP, "..", "backend");
const DEMO = process.env.DEMO_DIR || "E:\\THODAR_demo";
const ELECTRON = process.env.THODAR_ELECTRON || "E:\\THODAR_runtime\\node_modules\\electron\\dist\\electron.exe";
const PY = process.env.THODAR_PYTHON || "C:\\Users\\9a34s\\khacks-data\\venv\\Scripts\\python.exe";
const PW = process.env.PLAYWRIGHT_CORE || join(process.env.USERPROFILE || "", "khacks-build", "khacks-final", "desktop", "node_modules", "playwright-core");
const SHOTS = process.env.SHOTS_DIR || null;
const PORT = 8773;
const { _electron } = require(PW);

const results = [];
const check = (n, ok, det) => { results.push(!!ok); console.log(`${ok ? "PASS" : "FAIL"}  ${n}${!ok && det ? `  (${det})` : ""}`); };

async function healthy(ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if ((await fetch(`http://127.0.0.1:${PORT}/health`)).ok) return true; } catch { /* starting */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  return false;
}

async function main() {
  mkdirSync("E:\\THODAR_runtime\\tmp", { recursive: true });
  const work = mkdtempSync("E:\\THODAR_runtime\\tmp\\field-e2e-");
  for (const f of ["demo_credentials.txt", "demo_qr_link.txt"]) copyFileSync(join(DEMO, f), join(work, f));
  copyFileSync(join(DEMO, "thodar_demo_pristine.db"), join(work, "thodar_demo.db"));
  if (existsSync(join(DEMO, "documents_pristine"))) cpSync(join(DEMO, "documents_pristine"), join(work, "documents"), { recursive: true });
  const env = { ...process.env, THODAR_ENV: "development", THODAR_DB_URL: `sqlite:///${join(work, "thodar_demo.db").replace(/\\/g, "/")}`,
    THODAR_DOCS_DIR: join(work, "documents"), THODAR_PUBLIC_BASE_URL: `http://127.0.0.1:${PORT}`, THODAR_REPORTS: "off", PYTHONDONTWRITEBYTECODE: "1" };
  const backend = spawn(PY, ["-B", "-m", "uvicorn", "thodar.main:app", "--host", "127.0.0.1", "--port", String(PORT)], { cwd: BACKEND, env, stdio: "ignore" });
  let app;
  try {
    check("backend (copy of demo DB) started", await healthy(20000));
    app = await _electron.launch({
      executablePath: ELECTRON,
      args: [DESKTOP, "--thodar-field", `--thodar-url=http://127.0.0.1:${PORT}`, `--demo-dir=${work}`],
      env: (() => {
        const e = { ...process.env, KHACKS_USER_DATA: join(work, "userdata"), TEMP: work, TMP: work };
        delete e.ELECTRON_RUN_AS_NODE;  // set in VS Code terminals; would make Electron act as plain Node
        return e;
      })(),
    });
    const win = await app.firstWindow();
    await win.waitForLoadState("domcontentloaded");
    const errors = [];
    win.on("pageerror", (e) => errors.push(e.message));
    const shot = async (n) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await win.screenshot({ path: join(SHOTS, n + ".png") }); } };
    const see = (t, ms = 10000) => win.getByText(t, { exact: false }).first().waitFor({ state: "visible", timeout: ms }).then(() => true, () => false);
    const click = (sel) => win.locator(sel).first().click();
    const btn = (text) => win.locator(`button:has-text("${text}")`).first().click();

    check("real Electron window opened with THODAR Field title", (await win.title()) === "THODAR Field" &&
      (await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].getTitle())).startsWith("THODAR Field"));
    check("welcome screen with demo roles and synthetic banner", await see("Welcome to THODAR Field") && await see("DEMO MODE · SYNTHETIC DATA"));
    check("server shown as connected", await see("Connected"));
    await shot("01_welcome");

    // ---- Stage 1: ASHA worker
    await click('button.f-role:has-text("ASHA worker")');
    check("ASHA signed in; role and facility visible", await see("Meena — ASHA worker") && await see("Kurinji Health Sub-Centre"));
    check("Today shows recorded work (overdue + due soon)", await see("Overdue follow-ups") && await see("Kalaivani") && await see("ASHA home visit around 24 weeks"));
    await shot("02_asha_today");
    await click('button.f-item:has-text("ASHA home visit around 24 weeks")');
    check("Selvi's record opens with allergy and care plan", await see("Allergy: Sulfa medicines") && await see("Care plan recorded by the health centre"));
    check("header shows active patient", await see("Patient: Selvi Kurinji-Demo"));
    await shot("03_selvi_overview");
    await click('button.f-pill:has-text("Visits & history")');
    check("history shows PHC registration; clinician-only note hidden from ASHA", await see("Antenatal registration") && await see("not shown to ASHA workers"));

    // ---- Stage 2: record visit
    await btn("Record visit");
    check("visit form shows the recorded plan", await see("Plan recorded by Thenmalai Primary Health Centre"));
    await click('button.f-choice:has-text("Headache")');
    await click('button.f-choice:has-text("Swelling of feet or face")');
    await win.locator('textarea[aria-label="Notes"]').fill("Says headache started yesterday evening (synthetic).");
    await shot("04_record_visit");
    await btn("Save visit");
    check("visit saved with confirmation", await see("Visit saved to THODAR"));
    await shot("05_visit_saved");

    // ---- Stage 3: referral
    await btn("Create referral");
    check("referral reason pre-filled from what was recorded", (await win.locator('textarea[aria-label="Reason for referral"]').inputValue()).includes("Headache, Swelling of feet or face"));
    const dest = await win.locator('select[aria-label="Refer to"] option:checked').textContent();
    check("destination defaults to the PHC", /Thenmalai Primary Health Centre/.test(dest || ""), dest);
    await btn("Send referral");
    check("referral sent and tracked as 'Sent'", await see("Referral sent to Thenmalai") && await see("Kurinji Health Sub-Centre (synthetic) → Thenmalai Primary Health Centre (synthetic)"));
    await shot("06_referral_sent");
    await click('nav button[aria-label="Today"]');
    check("referral stays on the ASHA Today screen", await see("Referrals you sent") && await see("To Thenmalai Primary Health Centre"));

    // ---- Stage 4: nurse
    await click('nav button[aria-label="Switch role or sign out"]');
    await click('button.f-role:has-text("Nurse")');
    check("nurse signed in", await see("Nurse Revathi"));
    check("incoming referral on nurse's Today", await see("Referred to your facility") && await see("From Kurinji Health Sub-Centre"));
    await shot("07_nurse_today");
    await click('button.f-item:has-text("From Kurinji Health Sub-Centre")');
    check("nurse sees referral banner and full history", await see("Referred here from Kurinji Health Sub-Centre") && await see("Allergy: Sulfa medicines"));
    await btn("Mark as received");
    check("referral marked received", await see("Referral marked as received"));
    await click('button.f-pill:has-text("Visits & history")');
    check("nurse sees ASHA's visit with reported symptoms", await see("Reports: Headache, Swelling of feet or face"));
    check("nurse sees clinician-only note", await see("first pregnancy; counselled on danger signs"));
    await shot("08_nurse_history");
    await btn("Record assessment");
    await win.locator('textarea[aria-label="Assessment summary"]').fill("Seen at PHC after ASHA referral; examined (synthetic entry).");
    await win.locator('input[aria-label="Blood pressure systolic"]').fill("128");
    await win.locator('input[aria-label="Blood pressure diastolic"]').fill("82");
    await win.locator('textarea[aria-label="Referral outcome"]').fill("Seen at PHC; review at PHC in one week; ASHA to check on her in 3 days (synthetic).");
    await win.locator('input[aria-label="Follow-up"]').fill("ASHA home check 3 days after PHC visit");
    await shot("09_nurse_assessment");
    await btn("Save and send outcome");
    check("assessment saved and outcome sent", await see("outcome sent to Kurinji"));
    check("referral now 'Seen — outcome recorded'", await see("Seen — outcome recorded"));
    await shot("10_referral_seen");

    // ---- Stage 5: back to ASHA
    await click('nav button[aria-label="Switch role or sign out"]');
    await click('button.f-role:has-text("ASHA worker")');
    check("ASHA Today shows the outcome from the PHC", await see("Outcome: Seen at PHC; review at PHC in one week"));
    check("new follow-up from the nurse is visible", await see("ASHA home check 3 days after PHC visit"));
    await shot("11_asha_outcome");
    await click('button.f-item:has-text("To Thenmalai Primary Health Centre")');
    await btn("I have noted the outcome — close");
    check("ASHA closes the referral; history kept", await see("Referral closed") && await see("Closed"));
    await click('button.f-pill:has-text("Visits & history")');
    check("care journey shows visit, referral and PHC assessment", await see("Seen at PHC after ASHA referral") && await see("Referral: Kurinji Health Sub-Centre"));
    await shot("12_journey");

    // ---- Existing features
    await click('button.f-pill:has-text("Health data")');
    check("wearable labelled simulated, hourly reports listed", await see("SIMULATED data") && await see("Hourly health reports"));
    await click('button.f-item:has-text("readings")');
    check("hourly report detail opens", await see("Summary of readings") && await see("Includes SIMULATED data"));
    await shot("13_hourly_report");
    await btn("← Back to health data");
    await click('button.f-pill:has-text("Medicines")');
    await btn("Taken");
    check("ASHA records a reported dose (not verified)", await see("patient report, not verified"));

    await click('nav button[aria-label="Switch role or sign out"]');
    await click('button.f-role:has-text("Nurse")');
    await click('nav button[aria-label="My patients"]');
    await click('button.f-item:has-text("Muthu")');
    await click('button.f-pill:has-text("Medicine review")');
    check("older adult: Vēr cascade with evidence chain", await see("Possible prescribing cascade") && await see("Amlodipine (synthetic record) prescribed"));
    check("Vēr labelled automated + synthetic", await see("Automated review") && await see("NOT CLINICALLY VALIDATED"));
    await shot("14_older_adult_ver");
    await win.locator('input[aria-label="Review note"]').first().fill("Discussed at PHC (synthetic)");
    await btn("Acknowledge");
    check("nurse acknowledges the Vēr finding", await see("Finding acknowledged"));

    // ---- Permissions still enforced by the backend
    const denied = await win.evaluate(() => window.khacks.thodar.call("referral.update", {
      patientId: window.ThodarField.state.patientId, referralId: "00000000-0000-4000-8000-000000000000", body: { status: "closed" } }));
    check("backend still enforces access (bogus referral -> 404)", denied.ok === false && denied.kind === "not_found", JSON.stringify(denied));

    if (process.env.VIEWPORTS) {
      await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setSize(1024, 768));
      await win.waitForTimeout(400);
      await shot("15_tablet_1024x768");
      const overflow = await win.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
      check("tablet size (1024x768): no horizontal overflow", !overflow);
    }
    check("no JavaScript errors", errors.length === 0, errors.join(" | "));
  } catch (e) {
    check("run completed without exceptions", false, e && e.message);
  } finally {
    if (app) await app.close().catch(() => {});
    backend.kill();
    await new Promise((r) => setTimeout(r, 800));
    try { rmSync(work, { recursive: true, force: true }); } catch { /* best effort */ }
  }
  const failed = results.filter((x) => !x).length;
  console.log(`\n${results.length - failed} passed, ${failed} failed`);
  process.exitCode = failed ? 1 : 0;
}
main();
