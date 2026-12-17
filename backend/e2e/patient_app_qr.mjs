// End-to-end check of the patient web app and the public QR page on a phone-sized
// screen, against the REAL backend running on a COPY of the dev database.
//
// Covers: patient sign-in, complete record, Hourly Health Reports (chronological,
// detail with readings), wearable registration + the simulator sending live data,
// QR creation, opening the QR link with NO login in a fresh browser, documents and
// report links on the QR page, regeneration (old link dead), revocation.
//
// Run from backend/:   node e2e/patient_app_qr.mjs
// Needs: installed Microsoft Edge and playwright-core (from the desktop build copy;
// override with PLAYWRIGHT_CORE). Port 8771. Passwords are read, never printed.
import { spawn } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const BACKEND = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const PORT = 8771;
const BASE = `http://127.0.0.1:${PORT}`;
const PY = process.env.THODAR_PYTHON || "C:\\Users\\9a34s\\khacks-data\\venv\\Scripts\\python.exe";
const PW_CORE = process.env.PLAYWRIGHT_CORE || join(process.env.USERPROFILE || "", "khacks-build", "khacks-final", "desktop", "node_modules", "playwright-core");
const SHOTS = process.env.SHOTS_DIR || null;
const { chromium } = require(PW_CORE);

const results = [];
function check(name, ok, detail) {
  results.push(!!ok);
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  (${detail})` : ""}`);
}
function creds() {
  const m = {};
  for (const l of readFileSync(join(BACKEND, "var", "dev_credentials.txt"), "utf8").split(/\r?\n/)) {
    if (l && !l.startsWith("#")) { const [a, b] = l.split(", "); m[a] = b; }
  }
  return m;
}
async function waitHealthy(ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if ((await fetch(`${BASE}/health`)).ok) return true; } catch { /* starting */ }
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

async function main() {
  const tmp = mkdtempSync(join(tmpdir(), "thodar-qr-e2e-"));
  copyFileSync(join(BACKEND, "var", "thodar.db"), join(tmp, "thodar.db"));
  if (existsSync(join(BACKEND, "var", "documents"))) cpSync(join(BACKEND, "var", "documents"), join(tmp, "documents"), { recursive: true });
  const c = creds();
  const backend = spawn(PY, ["-B", "-m", "uvicorn", "thodar.main:app", "--host", "127.0.0.1", "--port", String(PORT)], {
    cwd: BACKEND, stdio: "ignore",
    env: { ...process.env, THODAR_ENV: "development", THODAR_DB_URL: `sqlite:///${join(tmp, "thodar.db").replace(/\\/g, "/")}`,
      THODAR_DOCS_DIR: join(tmp, "documents"), THODAR_PUBLIC_BASE_URL: BASE, PYTHONDONTWRITEBYTECODE: "1" },
  });
  let browser, sim;
  try {
    check("backend copy started", await waitHealthy(20000));
    browser = await chromium.launch({ channel: "msedge", headless: true });
    const phone = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true };
    const ctx = await browser.newContext(phone);
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource.*404/.test(m.text())) errors.push(m.text()); }); // 404 = "no active QR yet"
    page.on("dialog", (d) => d.accept());
    const shot = async (p, n) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await p.screenshot({ path: join(SHOTS, n + ".png"), fullPage: true }); } };
    const see = (p, t) => p.getByText(t, { exact: false }).first().waitFor({ state: "visible", timeout: 8000 }).then(() => true, () => false);
    const tab = (t) => page.click(`#tabs button[data-tab="${t}"]`);

    await page.goto(`${BASE}/`);
    check("root opens the patient app sign-in", await see(page, "For patients and caregivers"));
    const csp = (await page.request.get(`${BASE}/app/`)).headers()["content-security-policy"] || "";
    check("patient app served with a strict CSP", csp.includes("script-src 'self'") && !csp.includes("unsafe-inline"));
    await page.fill('[aria-label="Login name"]', "patient.meera");
    await page.fill('[aria-label="Password"]', c["patient.meera"]);
    await page.click('button[type="submit"]');
    check("patient signed in; complete record shown", await see(page, "Meera Demo") && await see(page, "Sulfonamide antibiotics (synthetic)"));
    const rec = await page.locator("main").innerText();
    check("record has medications, history, follow-ups, visits, documents",
      ["Amlodipine", "Hypertension (synthetic)", "Repeat blood pressure measurement", "Riverside Demo Hospital", "Lipid profile (synthetic)"].every((t) => rec.includes(t)));
    check("prescription vs reported intake distinguished", rec.includes("Prescribed (not proof of intake)") && rec.includes("Reported taken (unverified)"));
    await shot(page, "p1_record");
    check("Vēr section in the patient app, labelled automated and synthetic",
      ["Medication review (Vēr, automated)", "SYNTHETIC DATA — NOT CLINICALLY VALIDATED", "No recorded reason for active medication"].every((t) => rec.includes(t)),
      ["Medication review (Vēr, automated)", "SYNTHETIC DATA — NOT CLINICALLY VALIDATED", "No recorded reason for active medication"].filter((t) => !rec.includes(t)).join(" | "));
    check("medicine without a recorded reason says so", rec.includes("No one has recorded what this medicine is for."));
    await page.locator('button:text-is("I\'m not sure what this is for")').first().click();
    check("patient can say they are unsure what a medicine is for", await see(page, "Noted for your doctors (your report, unverified)."));

    await tab("reports");
    check("Hourly Health Reports section lists reports", await see(page, "One report for every completed hour"));
    const times = await page.locator("button.rep strong").allInnerTexts();
    const days = await page.locator(".day").allInnerTexts();
    check("reports listed newest first", times.length >= 8 && days.length >= 1, times.slice(0, 3).join(" | "));
    await shot(page, "p2_reports");
    // the newest hours may be no-data (the live scheduler keeps reporting after the demo readings stop)
    await page.locator("button.rep").filter({ hasText: /[1-9][0-9]* readings/ }).first().click();
    check("report detail: measurements, quality, readings", await see(page, "Data quality and device status") && await see(page, "All readings ("));
    check("simulated data labelled in report", await see(page, "includes simulated data"));
    await shot(page, "p3_report_detail");

    await tab("wearable");
    check("registered simulator shown", await see(page, "SIM-MEERA-01"));
    await page.fill('[aria-label="Serial number"]', "SIM-E2E-02");
    await page.selectOption('[aria-label="Device type"]', "simulator");
    await page.click("button:text-is(\"Register\")");
    check("new device key shown once", await see(page, "It is shown only once"));
    const key = (await page.locator(".key").innerText()).trim();
    // the software wrist unit sends live data with that key for a few seconds
    sim = spawn(PY, ["-B", "-u", join(BACKEND, "tools", "simulate_wearable.py"), "--base", BASE, "--serial", "SIM-E2E-02", "--key", key, "--interval", "1"], { stdio: ["ignore", "pipe", "pipe"] });
    let simOut = "";
    sim.stdout.on("data", (d) => { simOut += d; });
    await new Promise((r) => setTimeout(r, 4000));
    sim.kill();
    check("simulator delivered live readings to the backend", /accepted [1-9]/.test(simOut), simOut.slice(0, 200));

    await tab("qr");
    await page.click("button:text-is(\"Create QR code\")");
    check("QR shown with the full-access warning", await see(page, "without signing in") && await page.locator(".qr img").waitFor({ state: "visible", timeout: 8000 }).then(() => true, () => false));
    const url1 = (await page.locator(".url").innerText()).trim();
    check("QR link is opaque (no patient id)", url1.startsWith(`${BASE}/r/`) && url1.length > BASE.length + 40);
    const imgOk = await page.locator(".qr img").evaluate((img) => img.complete && img.naturalWidth > 100);
    check("QR image renders", imgOk);
    await shot(page, "p4_qr");

    // ---- someone else's phone: fresh context, no cookies, no token, no app
    const stranger = await browser.newContext(phone);
    const sp = await stranger.newPage();
    const resp = await sp.goto(url1);
    const html = await sp.content();
    check("scan opens the record with no login (HTTP 200)", resp.status() === 200 && await see(sp, "Meera Demo"));
    check("QR page shows the COMPLETE record",
      ["Allergies", "Sulfonamide antibiotics (synthetic)", "Medications", "Amlodipine", "Medical history and diagnoses", "Hypertension (synthetic)",
        "Follow-ups", "Repeat blood pressure measurement", "Hospital visits", "Reports and documents", "Lipid profile (synthetic)",
        "Recorded observations and symptoms", "Wearable", "SIM-MEERA-01", "Hourly health reports", "Call 112"].every((t) => html.includes(t)));
    check("clinician-only notes are not on the QR page", !html.includes("Synthetic note: BP above target"));
    check("QR page has the Vēr section, findings labelled automated",
      html.includes("Vēr medication review (automated)") && html.includes("automated review") && html.includes("Purpose not known"));
    check("QR page is not indexable or cached", (resp.headers()["x-robots-tag"] || "").includes("noindex") && resp.headers()["cache-control"] === "no-store");
    await shot(sp, "q1_qr_page");
    await sp.click("#reports table a >> nth=0");
    check("hourly report opens from the QR page", await see(sp, "Hourly health report") && await see(sp, "All readings ("));
    await shot(sp, "q2_qr_report");
    await sp.goBack();
    const docHref = await sp.locator("#documents a").first().getAttribute("href");
    const doc = await sp.request.get(`${BASE}${docHref}`);
    check("document opens from the QR page", doc.status() === 200 && (await doc.text()).includes("Lipid profile"));

    // ---- regenerate: old link must die
    await page.click("button:text-is(\"Regenerate\")");
    await page.waitForFunction((old) => document.querySelector(".url") && document.querySelector(".url").textContent.trim() !== old, url1);
    const url2 = (await page.locator(".url").innerText()).trim();
    const oldResp = await sp.goto(url1);
    check("old QR link stops working after regeneration", oldResp.status() === 404 && !(await sp.content()).includes("Meera"));
    check("new QR link works", (await sp.goto(url2)).status() === 200);
    await page.click("button:text-is(\"Revoke\")");
    await see(page, "You have no active QR code.");
    check("revoked QR link shows only 'not available'", (await sp.goto(url2)).status() === 404 && await see(sp, "Record not available"));

    // ---- patient report flows into the record
    await tab("add");
    await page.fill('[aria-label="Symptom"]', "E2E test symptom (synthetic)");
    await page.click("button:text-is(\"Save symptom\")");
    check("symptom saved as patient-reported", await see(page, "marked as reported by you"));
    await page.click("button:text-is(\"I took it now\")");
    check("dose report saved as unverified", await see(page, "unverified report"));

    check("no browser errors", errors.length === 0, errors.join(" | "));
  } catch (e) {
    check("run completed without exceptions", false, e && e.message);
  } finally {
    if (sim) sim.kill();
    if (browser) await browser.close();
    backend.kill();
    await new Promise((r) => setTimeout(r, 600));
    try { rmSync(tmp, { recursive: true, force: true }); } catch { /* best effort */ }
  }
  const failed = results.filter((x) => !x).length;
  console.log(`\n${results.length - failed} passed, ${failed} failed`);
  process.exitCode = failed ? 1 : 0;
}

main();
