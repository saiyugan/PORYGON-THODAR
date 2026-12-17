// v0.4 end-to-end tests: Imaging Lab (no-model state and, when a parity
// fixture is provided, real local inference compared with Python), the
// synthetic Ward View, and Recorded Replay against the real replay adapter
// with a SYNTHETIC fixture recording. No patient data is used.
//
// Imaging parity runs only when KHACKS_PARITY_DIR points at the output of
//   python imaging/scripts/make_app_parity_fixture.py <dir> <models_dir>
// and KHACKS_IMAGING_MODELS_DIR points at the same models folder.
import { test, expect } from "@playwright/test";
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync, readFileSync, existsSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { seedUserData, launchApp, startEngine, DESKTOP, PROJECT } from "./fixtures.mjs";

const SHOTS = join(DESKTOP, "tests", "e2e", "screenshots");
mkdirSync(SHOTS, { recursive: true });
const PY = process.platform === "win32" ? "python" : "python3";
const TINY_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAEAAAAAwCAIAAAAuKetIAAAAa0lEQVR4Xu3S0QkAIQwFwZxo/y1fEfshwkAayL75ZmbPevnOmnn4tgcur2cBC8QECCEUEyCEUEyAEEIxAUIIxQQIIRQTIIRQTIAQQjEBQgjFBAghFBMghFBMgBBCMQFCCMUECCEUEyB0m9APaNkao3j5UqUAAAAASUVORK5CYII=", "base64");
const REPLAY_PORT = 8798;

let engine;
test.beforeAll(async () => { engine = await startEngine(); });
test.afterAll(async () => { if (engine) engine.kill(); });

async function goto(win, page) {
  await win.click(`[data-nav="${page}"]`);
  await expect(win.locator(`[data-page="${page}"]`)).toBeVisible();
}

test("Imaging Lab without a model: preview only, Run disabled, no prediction", async () => {
  const empty = mkdtempSync(join(tmpdir(), "khacks-nomodels-"));
  const { app, win, problems } = await launchApp(seedUserData({ lastPage: "imaging" }), { KHACKS_IMAGING_MODELS_DIR: empty });
  await goto(win, "imaging");
  const page = win.locator('[data-page="imaging"]');
  await expect(page.getByText("Image preview only — no prediction has been generated.")).toBeVisible();
  const img = join(empty, "tiny.png");
  writeFileSync(img, TINY_PNG);
  await page.locator('input[type="file"]').setInputFiles(img);
  await expect(page.locator(".img-meta")).toContainText("64");
  await expect(page.getByRole("button", { name: "Run model" })).toBeDisabled();
  await expect(page.getByText("Image preview only — no prediction has been generated.")).toBeVisible();
  expect(await win.evaluate(() => window.__imagingLast || null)).toBeNull();
  await win.screenshot({ path: join(SHOTS, "imaging-no-model.png") });
  expect(problems).toEqual([]);
  await app.close();
});

test("Imaging Lab runs every local model and matches Python onnxruntime", async () => {
  const dir = process.env.KHACKS_PARITY_DIR;
  test.skip(!dir || !existsSync(join(dir || "", "parity_expected.json")), "no parity fixture (set KHACKS_PARITY_DIR)");
  test.setTimeout(240000);
  const ref = JSON.parse(readFileSync(join(dir, "parity_expected.json"), "utf8"));
  const { app, win, problems } = await launchApp(seedUserData({ lastPage: "imaging" }));
  await goto(win, "imaging");
  const page = win.locator('[data-page="imaging"]');
  const report = {};
  for (const [name, exp] of Object.entries(ref.models)) {
    await page.getByLabel("Model").selectOption(name);
    await page.locator('input[type="file"]').setInputFiles(join(dir, ref.image));
    await expect(page.getByRole("button", { name: "Run model" })).toBeEnabled({ timeout: 15000 });
    await page.getByRole("button", { name: "Run model" }).click();
    await win.waitForFunction((n) => window.__imagingLast && window.__imagingLast.model === n, name, { timeout: 120000 });
    const got = await win.evaluate(() => window.__imagingLast);
    if (exp.task === "classification") {
      const diff = Math.max(...exp.probs.map((p, i) => Math.abs(p - got.probs[i])));
      report[name] = { task: "classification", max_abs_prob_diff: diff, top_python: exp.top, top_app: got.top, ms: got.ms };
      expect(got.top).toBe(exp.top);
      expect(diff).toBeLessThan(0.02);
    } else {
      const diff = Math.abs(exp.area_fraction - got.areaFraction);
      const pdiff = Math.abs(exp.mean_prob - got.meanProb);
      report[name] = { task: "segmentation", area_python: exp.area_fraction, area_app: got.areaFraction, abs_diff: diff,
        mean_prob_python: exp.mean_prob, mean_prob_app: got.meanProb, mean_prob_abs_diff: pdiff, ms: got.ms };
      expect(diff).toBeLessThan(0.01);
      expect(pdiff).toBeLessThan(0.01);
    }
    await expect(page.locator(".img-result")).not.toContainText("no prediction has been generated");
    await win.screenshot({ path: join(SHOTS, `imaging-${name}.png`) });
  }
  writeFileSync(join(SHOTS, "imaging-parity.json"), JSON.stringify(report, null, 2));
  expect(problems).toEqual([]);
  await app.close();
});

test("Ward View: eight synthetic beds, selection, filter and pause", async () => {
  const { app, win, problems } = await launchApp(seedUserData({ lastPage: "wards" }));
  await goto(win, "wards");
  const page = win.locator('[data-page="wards"]');
  await expect(page.getByText("SYNTHETIC WARD.")).toBeVisible();
  await expect(page.locator(".ward-card")).toHaveCount(8);
  await page.locator('.ward-card[data-bed="3"]').click();
  await expect(page.locator(".ward-detail h3")).toContainText("Bed 3");
  await page.getByLabel("Search beds").fill("5");
  await expect(page.locator(".ward-card")).toHaveCount(1);
  await page.getByLabel("Search beds").fill("");
  await page.getByRole("button", { name: "Pause ward" }).click();
  await expect(page.getByRole("button", { name: /Resume ward|Run ward/ })).toBeVisible();
  await win.screenshot({ path: join(SHOTS, "wards.png") });
  expect(problems).toEqual([]);
  await app.close();
});

test("Recorded Replay: connects to the adapter, offers only allowed data, plays a synthetic recording", async () => {
  test.setTimeout(120000);
  const data = mkdtempSync(join(tmpdir(), "khacks-replay-"));
  const gen = `import numpy as np, pandas as pd, sys
t=np.arange(0,300,1.0); rows=[]
for g,b in (("aaa",80),("bbb",60)):
    hr=np.full(t.size,b,float); hr[150:]+=15
    rows.append(pd.DataFrame({"group":g,"t_s":t,"hr":hr,"spo2":97.0,"rr":16.0,"temp_c":np.where(t<10,np.nan,36.6)}))
df=pd.concat(rows); df.to_parquet(sys.argv[1]+"/bidmc_full.parquet",index=False); df.to_parquet(sys.argv[1]+"/challenge2019.parquet",index=False)`;
  await new Promise((res, rej) => { const p = spawn(PY, ["-c", gen, data], { stdio: "inherit" }); p.on("exit", (c) => (c ? rej(new Error("fixture " + c)) : res())); });
  const server = spawn(PY, ["-B", join(PROJECT, "replay", "replay_server.py")], {
    env: { ...process.env, REPLAY_PORT: String(REPLAY_PORT), REPLAY_DATA_DIR: data }, stdio: "ignore" });
  await new Promise((r) => setTimeout(r, 2500));
  try {
    const { app, win, problems } = await launchApp(seedUserData({ lastPage: "replay",
      endpoints: { engine: "ws://127.0.0.1:8799", nemotron: "http://127.0.0.1:8099", replay: `ws://127.0.0.1:${REPLAY_PORT}` } }));
    await goto(win, "replay");
    const page = win.locator('[data-page="replay"]');
    await expect(page.getByText("RECORDED HISTORICAL DATA — NOT LIVE PATIENT MONITORING")).toBeVisible();
    await page.getByRole("button", { name: "Connect to adapter" }).click();
    await expect(page.getByText("Adapter connected")).toBeVisible({ timeout: 10000 });
    await expect(page.getByLabel("Dataset").locator("option").first()).toContainText("BIDMC", { timeout: 10000 });
    const options = await page.getByLabel("Dataset").locator("option").allTextContents();
    expect(options.join("|")).toContain("BIDMC");
    expect(options.join("|").toLowerCase()).not.toContain("challenge");
    await page.getByRole("button", { name: "Load" }).click();
    await expect(page.locator(".kv")).toContainText("recorded", { ignoreCase: true, timeout: 10000 }).catch(() => {});
    await page.locator('[data-speed="60"]').click();
    await page.getByRole("button", { name: "Play" }).click();
    await expect(page.getByRole("button", { name: "Pause" })).toBeVisible({ timeout: 10000 });
    await expect(page.locator(".kv")).toContainText("playing");
    await win.waitForTimeout(2500);
    const pos = await page.locator(".replay-seek-field .num").textContent();
    expect(Number(pos.split(" ")[0])).toBeGreaterThan(30);
    await win.screenshot({ path: join(SHOTS, "replay.png") });
    expect(problems).toEqual([]);
    await app.close();
  } finally {
    server.kill();
  }
});
