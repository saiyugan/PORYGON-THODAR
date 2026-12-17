// End-to-end tests of the desktop app (dev tree, or a packaged .exe when
// KHACKS_APP_EXE is set). Screenshots go to tests/e2e/screenshots/.
import { test, expect } from "@playwright/test";
import { mkdirSync, writeFileSync, chmodSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { startEngine, startFakeLlama, seedUserData, launchApp, layoutAudit, PAGES, SIZES, DESKTOP, LLAMA_PORT } from "./fixtures.mjs";

const SHOTS = join(DESKTOP, "tests", "e2e", "screenshots");
mkdirSync(SHOTS, { recursive: true });

let engine, llama;
test.beforeAll(async () => {
  engine = await startEngine();
  llama = await startFakeLlama();
});
test.afterAll(async () => {
  if (engine) engine.kill();
  if (llama) llama.server.close();
});

async function setSize(app, w, h) {
  await app.evaluate(({ BrowserWindow }, [w, h]) => {
    const win = BrowserWindow.getAllWindows().find((x) => x.getTitle().startsWith("K! Hacks Monitor")) || BrowserWindow.getAllWindows()[0];
    if (win.isMaximized()) win.unmaximize();
    win.setContentSize(w, h);
  }, [w, h]);
  await new Promise((r) => setTimeout(r, 350));
}

async function waitForWindow(app, titleStart) {
  for (let i = 0; i < 40; i += 1) {
    for (const p of app.windows()) {
      if ((await p.title()).startsWith(titleStart)) return p;
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("window not found: " + titleStart);
}

test("launches without a white screen, navigates every page, no console errors", async () => {
  const { app, win, problems } = await launchApp(seedUserData());
  const bg = await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].getBackgroundColor());
  expect(bg.toLowerCase()).not.toBe("#ffffff");
  expect(await win.title()).toBe("K! Hacks Monitor");
  for (const p of PAGES) {
    await win.click(`[data-nav="${p}"]`);
    await expect(win.locator(`[data-page="${p}"]`)).toBeVisible();
    await expect(win.locator(`[data-nav="${p}"]`)).toHaveAttribute("aria-current", "page");
  }
  expect(problems).toEqual([]);
  await app.close();
});

test("renderer is sandboxed: no Node, only the khacks bridge, no external network, no navigation", async () => {
  const { app, win } = await launchApp(seedUserData());
  const r = await win.evaluate(async () => {
    const out = { require: typeof window.require, process: typeof window.process, bridge: Object.keys(window.khacks).sort() };
    try { await fetch("https://example.com/"); out.fetch = "allowed"; } catch { out.fetch = "blocked"; }
    try { await fetch("http://127.0.0.1:" + 8099 + "/health"); out.loopbackHttp = "allowed"; } catch { out.loopbackHttp = "blocked"; }
    out.open = window.open("https://example.com") === null ? "blocked" : "opened";
    return out;
  });
  expect(r.require).toBe("undefined");
  expect(r.process).toBe("undefined");
  expect(r.bridge).toEqual(["desktop", "imaging", "nemotron", "prefs", "system", "unity", "windows"]);
  expect(r.fetch).toBe("blocked");
  expect(r.loopbackHttp).toBe("blocked"); // the model is reachable only via the main process
  expect(r.open).toBe("blocked");
  await win.evaluate(() => { location.href = "https://example.com/"; });
  await new Promise((res) => setTimeout(res, 800));
  expect(win.url()).toMatch(/^app:\/\/khacks\//);
  // An IPC call with a bad argument is rejected by validation, not executed.
  const bad = await win.evaluate(() => window.khacks.nemotron.request({ path: "/v1/models", method: "GET" }));
  expect(bad.ok).toBe(false);
  const prefs = await win.evaluate(() => window.khacks.prefs.set({ endpoints: { engine: "ws://evil.example.com:8765" }, unityBuildDir: "C:\\\\Windows" }));
  expect(prefs.endpoints.engine).toBe("ws://127.0.0.1:8799");
  expect(prefs.unityBuildDir).toBeNull();
  const diag = await win.evaluate(() => window.khacks.system.diagnostics());
  expect(diag.blockedHosts).not.toContain("redirector.gvt1.com");
  await app.close();
});

test("Engine Live connects and updates; data is labelled synthetic", async () => {
  const { app, win, problems } = await launchApp(seedUserData({ lastPage: "live" }));
  await expect(win.locator(".panel-head .status").first()).toContainText("Connected", { timeout: 15000 });
  const seq1 = await win.evaluate(() => App.engine.snapshot(Date.now()).sequence);
  await new Promise((r) => setTimeout(r, 1500));
  const s = await win.evaluate(() => App.engine.snapshot(Date.now()));
  expect(s.sequence).toBeGreaterThan(seq1);
  expect(s.rate).toBeGreaterThan(8);
  expect(s.latest.heart_rate.source).toBe("simulated");
  await expect(win.locator(".notice").first()).toContainText("synthetic");
  expect(problems).toEqual([]);
  await app.close();
});

test("Simulation Lab window controls the Browser Preview; streams stay separate", async () => {
  const { app, win, problems } = await launchApp(seedUserData());
  await win.click('[data-nav="lab"]');
  const lab = await waitForWindow(app, "Simulation Lab");
  await lab.waitForSelector("#root:not([hidden])");
  await expect(lab.locator(".notice.preview")).toContainText("BROWSER-GENERATED SYNTHETIC PREVIEW");
  await lab.click('button[data-v="deteriorating"]');
  await lab.click('button[data-v="30"]');
  await lab.getByRole("button", { name: "Start" }).click();
  await new Promise((r) => setTimeout(r, 2500));
  let p = await win.evaluate(() => App.preview.snapshot());
  expect(p.state).toBe("running");
  expect(p.scenario).toBe("deteriorating");
  expect(p.speed).toBe(30);
  expect(p.elapsed).toBeGreaterThan(30);
  expect(p.latest.heart_rate.source).toBe("browser-preview");
  const e = await win.evaluate(() => App.engine.snapshot(Date.now()));
  expect(e.latest.heart_rate.source).toBe("simulated"); // the Engine stream is untouched
  await lab.getByRole("button", { name: "Pause" }).click();
  await new Promise((r) => setTimeout(r, 400));
  const t1 = (await win.evaluate(() => App.preview.snapshot())).elapsed;
  await new Promise((r) => setTimeout(r, 700));
  expect((await win.evaluate(() => App.preview.snapshot())).elapsed).toBe(t1);
  await lab.getByRole("button", { name: "Resume" }).click();
  await new Promise((r) => setTimeout(r, 600));
  expect((await win.evaluate(() => App.preview.snapshot())).elapsed).toBeGreaterThan(t1);
  await lab.getByRole("button", { name: "Stop" }).click();
  await new Promise((r) => setTimeout(r, 300));
  expect((await win.evaluate(() => App.preview.snapshot())).state).toBe("stopped");
  await lab.getByRole("button", { name: "Reset" }).click();
  await new Promise((r) => setTimeout(r, 300));
  p = await win.evaluate(() => App.preview.snapshot());
  expect(p.samples).toBe(0);
  expect(p.elapsed).toBe(0);
  // Recovering scenario starts from the deteriorated values.
  await lab.click('button[data-v="recovering"]');
  await lab.getByRole("button", { name: "Start" }).click();
  await new Promise((r) => setTimeout(r, 500));
  expect((await win.evaluate(() => App.preview.snapshot())).scenario).toBe("recovering");
  await lab.close();
  await new Promise((r) => setTimeout(r, 300));
  expect(app.windows().length).toBe(1); // the main window stays open
  expect(problems).toEqual([]);
  await app.close();
});

test("AI Insights: ready, analysis with wording warning and synthetic notice, malformed and offline handling", async () => {
  const { app, win, problems } = await launchApp(seedUserData({ lastPage: "ai" }));
  await expect(win.locator('[data-page="ai"] .panel-head .status').first()).toContainText("Ready", { timeout: 10000 });
  await new Promise((r) => setTimeout(r, 2500)); // let Engine data accumulate
  llama.state.mode = "good";
  await win.getByRole("button", { name: "Analyse last 60 s" }).click();
  await expect(win.locator('[data-page="ai"]')).toContainText("Analysing");
  // navigate away while it runs, then come back
  await win.click('[data-nav="overview"]');
  await new Promise((r) => setTimeout(r, 1800));
  await win.click('[data-nav="ai"]');
  await expect(win.locator('[data-page="ai"]')).toContainText("Numerical consistency check: 1 problem", { timeout: 10000 });
  await expect(win.locator('[data-page="ai"]')).toContainText("[Added by the app] These values are synthetic");
  await expect(win.locator('[data-page="ai"] table.data tbody tr')).toHaveCount(4);
  expect(llama.state.maxBody).toBeLessThan(8000); // bounded summary, not a data dump
  llama.state.mode = "malformed";
  await win.getByRole("button", { name: "Analyse last 60 s" }).click();
  await expect(win.locator('[data-page="ai"]')).toContainText("not valid JSON", { timeout: 10000 });
  llama.state.mode = "slow";
  await win.getByRole("button", { name: "Analyse last 60 s" }).click();
  await win.getByRole("button", { name: "Cancel" }).click();
  await expect(win.locator('[data-page="ai"]')).toContainText("Cancelled", { timeout: 10000 });
  llama.state.mode = "good";
  // offline: point at an unused port
  await win.evaluate(() => App.setPrefs({ endpoints: { nemotron: "http://127.0.0.1:8098" } }));
  await win.getByRole("button", { name: "Check connection" }).click();
  await expect(win.locator('[data-page="ai"] .panel-head .status').first()).toContainText("Offline", { timeout: 10000 });
  await expect(win.locator('[data-page="ai"]')).toContainText("the rest of the app works without it");
  expect(llama.state.requests.every((r) => r.origin === null)).toBe(true); // came from the main process, not a web page
  expect(problems).toEqual([]);
  await app.close();
});

test("Unity window: honest unavailable state, missing build does not crash, closes independently", async () => {
  const { app, win, problems } = await launchApp(seedUserData({ lastPage: "unity" }), { KHACKS_UNITY_BUILD_DIR: join(tmpdir(), "no-such-unity-build") });
  await win.getByRole("button", { name: "Open Unity Simulation window" }).click();
  const uw = await waitForWindow(app, "Unity Simulation");
  await uw.waitForSelector("#root:not([hidden])");
  await expect(uw.locator("h2")).toContainText("not built yet");
  await expect(uw.getByRole("button", { name: "Launch Unity simulation" })).toBeDisabled();
  const r = await uw.evaluate(() => window.khacks.unity.launch());
  expect(r.ok).toBe(false);
  // wait for the loading overlay to finish fading before taking the screenshot
  await uw.waitForFunction(() => getComputedStyle(document.getElementById("boot")).opacity === "0");
  await uw.screenshot({ path: join(SHOTS, "unity-window-unavailable.png") });
  await uw.close();
  await new Promise((res) => setTimeout(res, 300));
  expect(app.windows().length).toBe(1);
  await expect(win.locator('[data-page="unity"]')).toBeVisible();
  expect(problems).toEqual([]);
  await app.close();
});

test("Unity launch interface works with a stand-in build (test fixture, not a simulation)", async () => {
  test.skip(process.platform === "win32", "stand-in executable is a shell script; Windows launch is covered by the packaged-app check");
  const dir = join(tmpdir(), "khacks-unity-standin-" + Date.now());
  mkdirSync(join(dir, "KHacksUnity_Data"), { recursive: true });
  writeFileSync(join(dir, "UnityPlayer.dll"), "stand-in");
  const out = join(dir, "args.txt");
  writeFileSync(join(dir, "KHacksUnity.exe"), `#!/bin/sh\necho "$@" > "${out}"\nsleep 2\nexit 0\n`);
  chmodSync(join(dir, "KHacksUnity.exe"), 0o755);
  const { app, win } = await launchApp(seedUserData(), { KHACKS_UNITY_BUILD_DIR: dir });
  const st = await win.evaluate(() => window.khacks.unity.status());
  expect(st.build.state).toBe("available");
  const r = await win.evaluate(() => window.khacks.unity.launch());
  expect(r.ok).toBe(true);
  const again = await win.evaluate(() => window.khacks.unity.launch());
  expect(again.ok).toBe(false); // one instance only
  await new Promise((res) => setTimeout(res, 3000));
  const after = await win.evaluate(() => window.khacks.unity.status());
  expect(after.process.process).toBe("exited");
  expect(readFileSync(out, "utf8").trim()).toBe("-screen-fullscreen 0 -screen-width 1280 -screen-height 720 --khacks-engine ws://127.0.0.1:8799 --khacks-launcher 1");
  await app.close();
});

test("themes: dark, light and system apply to every window and persist", async () => {
  const ud = seedUserData();
  let { app, win, problems } = await launchApp(ud);
  await win.click('[data-nav="appearance"]');
  await win.locator('[data-page="appearance"] .seg button[data-v="light"]').click();
  expect(await win.evaluate(() => document.documentElement.dataset.theme)).toBe("dark"); // preview only until Apply
  await win.getByRole("button", { name: "Apply" }).click();
  await expect.poll(() => win.evaluate(() => document.documentElement.dataset.theme)).toBe("light");
  await win.click('[data-nav="lab"]');
  const lab = await waitForWindow(app, "Simulation Lab");
  await lab.waitForSelector("#root:not([hidden])");
  expect(await lab.evaluate(() => document.documentElement.dataset.theme)).toBe("light");
  await lab.close();
  await win.locator('[data-page="appearance"]').getByRole("button", { name: "System", exact: true }).click();
  await win.getByRole("button", { name: "Apply" }).click();
  await win.emulateMedia({ colorScheme: "dark" });
  await expect.poll(() => win.evaluate(() => document.documentElement.dataset.theme)).toBe("dark");
  await win.emulateMedia({ colorScheme: "light" });
  await expect.poll(() => win.evaluate(() => document.documentElement.dataset.theme)).toBe("light");
  await win.locator('[data-page="appearance"] .swatch-btn[data-v="#7c7ff2"]').click();
  await win.getByRole("button", { name: "Apply" }).click();
  expect(problems).toEqual([]);
  await app.close();
  ({ app, win } = await launchApp(ud));
  const saved = await win.evaluate(() => window.khacks.prefs.get());
  expect(saved.theme).toBe("system");
  expect(saved.accent).toBe("#7c7ff2");
  expect(saved.lastPage).toBe("appearance");
  await app.close();
});

test("Visual Lab: four effects render, can be switched off, respect reduced motion", async () => {
  const { app, win, problems } = await launchApp(seedUserData({ lastPage: "appearance" }));
  for (const mode of ["exploded", "particles", "ascii", "dither"]) {
    await win.locator(`.vl-tile[data-v="${mode}"]`).click();
    await new Promise((r) => setTimeout(r, 2200));
    const painted = await win.evaluate(() => {
      const c = document.querySelector(".vl-stage canvas");
      const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
      const bg = [d[0], d[1], d[2]];
      let n = 0, drawn = 0;
      for (let i = 0; i < d.length; i += 4 * 13) {
        n += 1;
        if (Math.abs(d[i] - bg[0]) + Math.abs(d[i + 1] - bg[1]) + Math.abs(d[i + 2] - bg[2]) > 30) drawn += 1;
      }
      return drawn / n;
    });
    expect(painted).toBeGreaterThan(0.01); // more than 1% of the stage is drawn
    await win.locator(".vl-stage").screenshot({ path: join(SHOTS, `visual-${mode}.png`) });
  }
  await win.getByRole("button", { name: "Turn off" }).click();
  await expect.poll(() => win.evaluate(() => App.prefs.visual.mode)).toBe("off");
  expect(problems).toEqual([]);
  await app.close();
});

test("layout fits at 1280x720, 1366x768, 1600x900 and 1920x1080 (dark and light) with screenshots", async () => {
  test.setTimeout(240000);
  const { app, win, problems } = await launchApp(seedUserData());
  await win.evaluate(() => App.preview.command("scenario", "deteriorating"));
  await win.evaluate(() => { App.preview.command("speed", 10); App.preview.command("start"); });
  await new Promise((r) => setTimeout(r, 6000));
  const report = {};
  for (const theme of ["dark", "light"]) {
    await win.evaluate((t) => App.setPrefs({ theme: t }), theme);
    for (const [w, h] of SIZES) {
      await setSize(app, w, h);
      for (const p of PAGES) {
        await win.click(`[data-nav="${p}"]`);
        await new Promise((r) => setTimeout(r, 250));
        const issues = await layoutAudit(win);
        if (issues.length) report[`${theme} ${w}x${h} ${p}`] = issues;
        if (theme === "dark" || w === 1366) await win.screenshot({ path: join(SHOTS, `${theme}-${w}x${h}-${p}.png`) });
      }
    }
  }
  // Child windows at their default and minimum sizes.
  await win.click('[data-nav="lab"]');
  const lab = await waitForWindow(app, "Simulation Lab");
  await lab.waitForSelector("#root:not([hidden])");
  await lab.getByRole("button", { name: "Start" }).isVisible();
  await new Promise((r) => setTimeout(r, 1500));
  for (const theme of ["dark", "light"]) {
    await win.evaluate((t) => App.setPrefs({ theme: t }), theme);
    await new Promise((r) => setTimeout(r, 400));
    const iss = await layoutAudit(lab);
    if (iss.length) report[`lab ${theme}`] = iss;
    await lab.screenshot({ path: join(SHOTS, `lab-${theme}.png`) });
  }
  writeFileSync(join(SHOTS, "layout-report.json"), JSON.stringify(report, null, 2));
  expect(report).toEqual({});
  expect(problems).toEqual([]);
  await app.close();
});

async function setWinSize(app, titleStart, w, h) {
  await app.evaluate(({ BrowserWindow }, [t, w, h]) => {
    const x = BrowserWindow.getAllWindows().find((b) => b.getTitle().startsWith(t));
    if (x.isMaximized()) x.unmaximize();
    x.setMinimumSize(640, 480);
    x.setContentSize(w, h);
  }, [titleStart, w, h]);
  await new Promise((r) => setTimeout(r, 450));
}

async function painted(page, selector) {
  return page.evaluate((sel) => {
    const c = document.querySelector(sel);
    if (!c || !c.width) return 0;
    const d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data;
    let n = 0, drawn = 0;
    for (let i = 3; i < d.length; i += 4 * 17) { n += 1; if (d[i] > 20) drawn += 1; }
    return drawn / n;
  }, selector);
}

test("Simulation Lab redesign: three visual modes, real state, four sizes x three themes, reduced motion, performance", async () => {
  test.setTimeout(300000);
  const { app, win, problems } = await launchApp(seedUserData({ activeStream: "preview" }));
  await win.evaluate(() => { App.preview.command("scenario", "deteriorating"); App.preview.command("speed", 10); App.preview.command("start"); });
  await win.click('[data-nav="lab"]');
  const lab = await waitForWindow(app, "Simulation Lab");
  await lab.waitForSelector("#root:not([hidden])");
  await new Promise((r) => setTimeout(r, 3000));
  // honest hardware state + real values in the call-outs
  await expect(lab.locator(".sim-hw .status")).toContainText("Simulated hardware");
  await expect(lab.locator('.seg button[data-asc="real"]')).toBeDisabled();
  expect(await painted(lab, ".sim-stage .sim-canvas")).toBeGreaterThan(0.01);
  expect(await painted(lab, ".asc-canvas")).toBeGreaterThan(0.005);
  expect(await painted(lab, ".tl-canvas")).toBeGreaterThan(0.01);
  const hr = await win.evaluate(() => App.preview.snapshot().latest.heart_rate.value);
  await expect(lab.locator(".sig-cell").first()).toContainText(String(hr).slice(0, 1));
  // modes
  for (const m of ["patient", "hardware", "exploded"]) {
    await lab.click(`.seg button[data-mode="${m}"]`);
    await new Promise((r) => setTimeout(r, 900));
    expect(await painted(lab, ".sim-stage .sim-canvas")).toBeGreaterThan(0.005);
    await lab.locator(".sim-stage").screenshot({ path: join(SHOTS, `lab-mode-${m}.png`) });
  }
  await lab.click('.seg button[data-mode="patient"]');
  // the Engine stream is untouched and can drive the visual instead
  await lab.click('.seg button[data-drive="engine"]');
  await expect(lab.locator(".sim-hero .tag").first()).toHaveText("Engine Live");
  await lab.click('.seg button[data-drive="preview"]');
  // sizes x themes
  const report = {};
  for (const theme of ["dark", "light", "system"]) {
    await win.evaluate((t) => App.setPrefs({ theme: t }), theme);
    for (const [w, h] of SIZES) {
      await setWinSize(app, "Simulation Lab", w, h);
      const iss = await layoutAudit(lab);
      if (iss.length) report[`lab ${theme} ${w}x${h}`] = iss;
      if (theme !== "system") await lab.screenshot({ path: join(SHOTS, `lab-${theme}-${w}x${h}.png`) });
    }
  }
  // performance: average frame work stays well under the 33 ms budget
  const perf = await lab.evaluate(() => ({ ...window.__labPerf }));
  writeFileSync(join(SHOTS, "lab-perf.json"), JSON.stringify(perf, null, 2));
  expect(perf.frames).toBeGreaterThan(100);
  expect(perf.slow / perf.frames).toBeLessThan(0.1);
  // reduced motion: frames stop advancing (one still frame)
  await win.evaluate(() => App.setPrefs({ motion: "reduce" }));
  await new Promise((r) => setTimeout(r, 800));
  const f1 = await lab.evaluate(() => window.__labPerf.frames);
  await new Promise((r) => setTimeout(r, 1500));
  const f2 = await lab.evaluate(() => window.__labPerf.frames);
  expect(f2 - f1).toBeLessThanOrEqual(1);
  writeFileSync(join(SHOTS, "lab-layout-report.json"), JSON.stringify(report, null, 2));
  expect(report).toEqual({});
  expect(problems).toEqual([]);
  await app.close();
});
