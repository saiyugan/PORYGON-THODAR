// End-to-end check of the THODAR hospital dashboard against the REAL backend.
//
// What is real: the renderer pages (records.js, model.js, app.js ...), the
// main-process API client (main/thodar.js) and the FastAPI backend.
// What is substituted: Electron's IPC. The pages run in installed Microsoft
// Edge (via playwright-core) and window.khacks is a small shim that forwards
// thodar.* calls to main/thodar.js in this Node process, the same way the
// preload + ipcMain pair does in the app.
//
// Safety: the backend runs on port 8771 against a COPY of
// backend/var/thodar.db in a temp folder, so the follow-up update and the
// sharing revocation below never touch the demo database. Passwords are read
// from backend/var/dev_credentials.txt and never printed.
//
// Run (from desktop/):
//   node tests/integration/records_browser.mjs
// Optional env: THODAR_PYTHON, PLAYWRIGHT_CORE (path to playwright-core), SHOTS_DIR.
import { spawn } from "node:child_process";
import { copyFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, extname, join, normalize, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const DESKTOP = resolve(HERE, "..", "..");
const RENDERER = join(DESKTOP, "renderer");
const BACKEND = resolve(DESKTOP, "..", "backend");
const PORT = 8771;
const BASE = `http://127.0.0.1:${PORT}`;
const PY = process.env.THODAR_PYTHON || "C:\\Users\\9a34s\\khacks-data\\venv\\Scripts\\python.exe";
const PW_CORE = process.env.PLAYWRIGHT_CORE || join(process.env.USERPROFILE || "", "khacks-build", "khacks-final", "desktop", "node_modules", "playwright-core");
const SHOTS = process.env.SHOTS_DIR || null;

const { ThodarClient } = require(join(DESKTOP, "main", "thodar.js"));
const { DEFAULT_PREFS } = require(join(DESKTOP, "main", "validate.js"));
const { chromium } = require(PW_CORE);

const results = [];
function check(name, ok, detail) {
  results.push({ name, ok: !!ok });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${!ok && detail ? `  (${detail})` : ""}`);
}

function credentials() {
  const file = join(BACKEND, "var", "dev_credentials.txt");
  const map = {};
  for (const line of readFileSync(file, "utf8").split(/\r?\n/)) {
    if (!line || line.startsWith("#")) continue;
    const [login, password] = line.split(", ");
    map[login] = password;
  }
  return map;
}

async function waitHealthy(ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    try { if ((await fetch(`${BASE}/health`)).ok) return true; } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

async function api(method, path, token, body) {
  const r = await fetch(BASE + path, { method, headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, data: r.status === 204 ? null : await r.json() };
}

const MIME = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png" };

async function main() {
  const tmp = mkdtempSync(join(tmpdir(), "thodar-e2e-"));
  copyFileSync(join(BACKEND, "var", "thodar.db"), join(tmp, "thodar.db"));
  if (existsSync(join(BACKEND, "var", "documents"))) cpSync(join(BACKEND, "var", "documents"), join(tmp, "documents"), { recursive: true });
  const creds = credentials();
  const backend = spawn(PY, ["-B", "-m", "uvicorn", "thodar.main:app", "--host", "127.0.0.1", "--port", String(PORT)], {
    cwd: BACKEND, stdio: "ignore",
    env: { ...process.env, THODAR_ENV: "development", THODAR_DB_URL: `sqlite:///${join(tmp, "thodar.db").replace(/\\/g, "/")}`,
      THODAR_DOCS_DIR: join(tmp, "documents"), PYTHONDONTWRITEBYTECODE: "1" },
  });
  let browser;
  try {
    check("backend copy started on 127.0.0.1:8771", await waitHealthy(20000));
    const client = new ThodarClient({ baseUrl: BASE });
    browser = await chromium.launch({ channel: "msedge", headless: true });
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const external = [];
    await context.route("**/*", (route) => {
      const u = new URL(route.request().url());
      if (u.host !== "app.test") { external.push(u.host); return route.abort(); }
      const file = normalize(join(RENDERER, decodeURIComponent(u.pathname)));
      if (!file.startsWith(RENDERER + sep) || !existsSync(file)) return route.fulfill({ status: 404, body: "" });
      return route.fulfill({ status: 200, contentType: MIME[extname(file)] || "application/octet-stream", body: readFileSync(file) });
    });
    await context.exposeBinding("__thodar", async (_src, method, args) => {
      if (!["health", "session", "login", "logout", "call", "fetchDocument"].includes(method)) throw new Error("not allowed");
      if (method === "fetchDocument") { const d = await client.fetchDocument(args[0]); return d.ok ? { ok: true, status: 200, bytes: d.data.length } : d; }
      return client[method](...(args || []));
    });
    const prefs = { ...JSON.parse(JSON.stringify(DEFAULT_PREFS)), lastPage: "records" };
    prefs.endpoints.thodar = BASE;
    await context.addInitScript((p) => {
      const noop = () => () => {};
      const t = (m) => (...a) => window.__thodar(m, a);
      let cur = p;
      window.khacks = Object.freeze({
        desktop: true,
        prefs: { get: async () => cur, set: async (patch) => (cur = { ...cur, ...patch, endpoints: { ...cur.endpoints, ...(patch.endpoints || {}) } }), reset: async () => cur, onChange: noop },
        windows: { openLab: async () => true, openUnity: async () => true },
        nemotron: { request: async () => ({ ok: false, status: 0, error: "not reachable" }), cancel: async () => false },
        unity: { status: async () => ({ build: { state: "missing" }, process: { process: "idle" } }), launch: async () => ({ ok: false }), stop: async () => ({ ok: false }), chooseFolder: async () => ({ changed: false }), onChange: noop },
        imaging: { list: async () => ({ models: [] }), load: async () => null, chooseFolder: async () => ({ changed: false }) },
        system: { info: async () => ({}), diagnostics: async () => ({}), onThemeChange: noop },
        thodar: { health: t("health"), session: t("session"), login: t("login"), logout: t("logout"), call: t("call"),
          openDocument: (patientId, documentId) => window.__thodar("fetchDocument", [{ patientId, documentId }]) },
      });
    }, prefs);
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", (e) => pageErrors.push(String(e.message)));
    const shot = async (name) => { if (SHOTS) { mkdirSync(SHOTS, { recursive: true }); await page.screenshot({ path: join(SHOTS, name + ".png"), fullPage: true }); } };
    // The app keeps visited pages mounted but hidden; only look inside the visible one.
    const content = page.locator("#content > .page:not([hidden])");
    const visible = (text) => content.getByText(text, { exact: false }).first().waitFor({ state: "visible", timeout: 8000 }).then(() => true, () => false);
    const signIn = async (login, password) => {
      await content.locator('[aria-label="Login name"]').fill(login);
      await content.locator('[aria-label="Password"]').fill(password);
      await content.locator('button[type="submit"]').click();
    };
    const tab = (label) => content.locator(`.rec-tabs button:has-text("${label}")`).click();

    await page.goto("http://app.test/index.html");
    check("records page asks for sign-in", await visible("Sign in to THODAR records"));
    check("server status shown as reachable", await visible("Records server reachable"));

    await signIn("dr.vikram", "definitely-wrong-password");
    check("wrong password is refused with a generic message", await visible("Login name or password is incorrect."));

    // ---- Hospital B clinician: continuity of Hospital A's care
    await signIn("dr.vikram", creds["dr.vikram"]);
    check("Hospital B clinician signed in; name and role shown", await visible("Dr Vikram (synthetic)") && await visible("Clinician"));
    const statText = await content.locator(".rec-stat").first().innerText();
    const apiCount = (await client.call("patients.list")).data.count;  // same session the page uses
    check("overview count equals the API's accessible-record count", statText.trim().startsWith(String(apiCount) + "\n") || statText.trim().startsWith(String(apiCount) + " "), statText);
    check("Hospital A's overdue follow-up is listed with its source hospital",
      await visible("Repeat blood pressure measurement") && await visible("Overdue") && await visible("Riverside Demo Hospital (synthetic)"));
    await shot("01_overview_hospital_b");

    await content.locator('tr:has-text("Repeat blood pressure measurement") button:has-text("Open record")').first().click();
    check("open record goes to the patient's record", await visible("Meera Demo"));
    const listText = await content.locator(".rec-patients").innerText();
    check("patient list holds only shared records (no Ravi)", listText.includes("Meera") && !listText.includes("Ravi"), listText);
    await shot("02_patient_summary");

    await tab("Encounters");
    check("encounter from the other hospital is marked as such", await visible("Another hospital") && await visible("Dr Asha (synthetic)"));
    check("clinician sees clinical notes", await visible("Synthetic note: BP above target"));

    await tab("Medication journey");
    const medText = await content.locator(".rec-tab-body").innerText();
    check("journey separates prescribed / reported taken / reported missed",
      ["Prescribed", "Reported taken", "Reported missed"].every((t) => medText.includes(t)), medText.slice(0, 200));
    check("patient reports are labelled unverified, prescription verified",
      medText.includes("Patient reported") && medText.includes("Unverified") && medText.includes("Verified"));
    check("journey states what is not recorded", medText.includes("No dispensing recorded.") && medText.includes("No staff administration recorded."));
    check("prescriber resolved from the record", medText.includes("Dr Asha (synthetic)"));
    await shot("03_medication_journey");

    // ---- Revised brief: allergies, medical history, hourly reports, documents
    await tab("Summary");
    check("allergy shown first on the summary", await visible("Sulfonamide antibiotics (synthetic)"));
    await tab("Medical history");
    check("diagnoses with provenance (clinician + self-reported)",
      await visible("Hypertension (synthetic)") && await visible("Seasonal allergic rhinitis (self-reported, synthetic)"));
    await tab("Hourly reports");
    check("hourly reports listed with simulator device labelled", await visible("Simulator: data is simulated") && await visible("readings ·"));
    const repText = await content.locator(".rec-reports").innerText();
    check("both complete and partial hours are shown", repText.includes("complete") && repText.includes("partial"), repText.slice(0, 200));
    // newest hours may be no-data (the live scheduler keeps reporting after the demo readings stop)
    await content.locator(".rec-report").filter({ hasText: /[1-9][0-9]* readings/ }).first().click();
    check("report detail shows individual readings", await visible("All readings (") && await visible("Includes simulated data"));
    check("report detail shows data quality", await visible("Data quality and device status"));
    await shot("03b_hourly_report");
    await content.locator(".rec-back").click();
    await tab("Documents");
    await content.locator('button:has-text("Open")').first().click();
    const docMsg = content.locator("td .rec-form-msg").first();
    const opened = await page.waitForFunction((el) => el.textContent !== "Opening…", await docMsg.elementHandle(), { timeout: 8000 }).then(() => true, () => false);
    const docText = await docMsg.textContent();
    check("document opens through the main-process client", opened && docText === "", docText);

    // ---- Vēr / Roots (synthetic demo patients shared with this hospital)
    const visibleList = (await client.call("patients.list")).data.items;
    const byName = (n) => visibleList.find((p) => p.given_name === n);
    if (byName("Kavya")) {
      await page.evaluate((id) => window.Records.openPatient(id), byName("Kavya").id);
      await visible("Kavya Ver-Demo");
      await tab("Vēr / Roots");
      check("Roots shows the synthetic-data banner", await visible("SYNTHETIC DATA — NOT CLINICALLY VALIDATED"));
      check("cascade finding with cross-hospital evidence chain",
        await visible("Possible prescribing cascade") && await visible("Amlodipine (synthetic) prescribed") && await visible("Furosemide (synthetic) prescribed"));
      check("finding labelled automated and explains it is not proof", await visible("Automated review") && await visible("not proof"));
      check("medication reasons with provenance", await visible("Hypertension (synthetic)") && await visible("Ankle swelling"));
      await shot("07_ver_roots");
      await content.locator(".rec-finding").first().locator('button:has-text("Acknowledge")').click();
      check("acknowledge recorded", await content.locator(".rec-finding").first().getByText("acknowledged by Dr Vikram").first()
        .waitFor({ state: "visible", timeout: 8000 }).then(() => true, () => false));
      await page.evaluate((id) => window.Records.openPatient(id), byName("Arjun").id);
      await visible("Arjun Ver-Demo");
      await tab("Vēr / Roots");
      await content.locator('[aria-label="Draft medicine"]').fill("Simvastatin 10 mg");
      await content.locator('button:has-text("Review draft")').click();
      check("draft review shows the earlier adverse stop, prescribes nothing",
        await visible("simvastatin was stopped before because of muscle pain") && await visible("Nothing was saved or prescribed"));
      await page.evaluate((id) => window.Records.openPatient(id), byName("Meera").id);
      await visible("Meera Demo");
    } else {
      check("Vēr demo patients present (run python -m thodar.seed_ver_demo)", false);
    }

    await tab("Sharing & access");
    check("sharing details are patient-only for clinicians", await visible("visible to the patient only"));

    await tab("Follow-ups");
    await content.locator('select[aria-label="New status"]').first().selectOption("completed");
    await content.locator('input[aria-label="Resolution note"]').first().fill("Rechecked at Hilltop (synthetic)");
    await content.locator('button:has-text("Update")').first().click();
    check("follow-up update saved through the API", await visible("Rechecked at Hilltop (synthetic)"));
    const fuText = await content.locator(".rec-tab-body").innerText();
    check("completed follow-up is no longer overdue", fuText.includes("Completed") && !fuText.includes("Overdue"), fuText.slice(0, 200));
    await shot("04_follow_up_completed");

    // ---- Not shared: Ravi's record must not be reachable from Hospital B
    const asha = new ThodarClient({ baseUrl: BASE });
    await asha.login("dr.asha", creds["dr.asha"]);
    const all = (await asha.call("patients.list")).data.items;
    const ravi = all.find((p) => p.given_name === "Ravi");
    const meera = all.find((p) => p.given_name === "Meera");
    const direct = await page.evaluate((id) => window.khacks.thodar.call("patient.get", { patientId: id }), ravi.id);
    check("direct request for an unshared record gets not_found", direct.ok === false && direct.kind === "not_found");
    await page.evaluate((id) => window.Records.openPatient(id), ravi.id);
    check("UI shows 'not available' for an unshared record, no data", await visible("not available to your account") && !(await content.innerText()).includes("Ravi"));

    // ---- The patient revokes Hospital B: access must disappear
    const pm = await api("POST", "/auth/login", null, { login: "patient.meera", password: creds["patient.meera"] });
    const grants = (await api("GET", `/patients/${meera.id}/access-grants`, pm.data.access_token)).data.items;
    const hb = grants.find((g) => g.status === "active" && g.grantee_hospital_id === client.session().user.hospital_id);
    const rv = await api("POST", `/patients/${meera.id}/access-grants/${hb.id}/revoke`, pm.data.access_token);
    check("patient revoked Hospital B (API)", rv.status === 200 && rv.data.status === "revoked");
    await content.locator(".rec-list-panel .panel-head button").click(); // refresh the patient list
    await page.waitForTimeout(1500);
    const afterList = await content.locator(".rec-list-body").innerText();
    check("after revocation Meera is gone from the list", !afterList.includes("Meera"), afterList.slice(0, 120));
    // Ask directly and wait for the answer: the earlier error box (Ravi) is still on screen,
    // so waiting for its text alone would race the request (and its audited refusal).
    const afterRevoke = await page.evaluate((id) => window.khacks.thodar.call("patient.get", { patientId: id }), meera.id);
    await page.evaluate((id) => window.Records.openPatient(id), meera.id);
    check("after revocation the record is not available", afterRevoke.kind === "not_found" && await visible("not available to your account"));

    // ---- Session ended on the server: UI must return to sign-in
    await api("POST", "/auth/logout", client.token); // test-only: end the session behind the UI's back
    await page.click('[data-nav="records"]');
    check("ended session returns to sign-in with an explanation", await visible("Sign in to THODAR records") && await visible("session has ended"));

    // ---- Hospital administrator: staff, no clinical records
    await signIn("admin.riverside", creds["admin.riverside"]);
    check("admin overview explains no record access", await visible("do not have access to patient records"));
    await page.click('[data-nav="patients"]');
    check("admin patients page shows no records", await visible("do not have access to patient records"));
    await page.click('[data-nav="account"]');
    check("admin sees staff accounts of their hospital", await visible("Staff accounts at your hospital") && await visible("dr.asha"));
    await shot("05_admin_account");
    await content.locator('button:has-text("Sign out")').click();
    check("sign out returns to the sign-in panel", await visible("You have signed out."));

    // ---- The patient: own record, no clinical notes, access history
    await signIn("patient.meera", creds["patient.meera"]);
    await page.click('[data-nav="patients"]');
    await content.locator(".rec-patient").first().click();
    await tab("Encounters");
    check("patient does not see clinical notes", await visible("visible to clinicians only") && !(await content.innerText()).includes("Synthetic note"));
    await tab("Sharing & access");
    const accText = (await content.locator(".rec-tab-body").innerText().catch(() => ""));
    await visible("Access history");
    const acc2 = await content.locator(".rec-tab-body").innerText();
    check("patient sees access history incl. clinician views and refusals",
      acc2.includes("Viewed") && acc2.includes("Clinician") && acc2.includes("Refused") && acc2.includes("Modified"),
      ["Viewed", "Clinician", "Refused", "Modified"].filter((w) => !acc2.includes(w)).join(",") + " missing of " + (acc2.match(/\n/g) || []).length + " lines");
    check("patient sees Hospital B grant as revoked", acc2.includes("Hilltop Demo Clinic (synthetic)") && acc2.includes("Revoked"));
    await shot("06_patient_access_history");

    // ---- Backend unavailable
    backend.kill();
    await new Promise((r) => setTimeout(r, 1000));
    await page.click('[data-nav="account"]');
    await content.locator('button:has-text("Sign out")').click();
    check("server down is shown on the sign-in panel", await visible("Records server not reachable"));
    await signIn("dr.vikram", creds["dr.vikram"]);
    check("sign-in while server down reports it, not a login error", await visible("is not reachable"));

    check("no JavaScript errors on the page", pageErrors.length === 0, pageErrors.join(" | "));
    check("no requests outside the app (CSP + routing)", external.length === 0, [...new Set(external)].join(","));
  } catch (e) {
    check("test run completed without exceptions", false, e && e.message);
  } finally {
    if (browser) await browser.close();
    backend.kill();
    await new Promise((r) => setTimeout(r, 500));
    try { rmSync(tmp, { recursive: true, force: true }); } catch { /* best effort */ }
  }
  const failed = results.filter((r) => !r.ok).length;
  console.log(`\n${results.length - failed} passed, ${failed} failed`);
  process.exitCode = failed ? 1 : 0;
}

main();
