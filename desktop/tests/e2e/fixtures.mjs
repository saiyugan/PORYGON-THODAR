// Shared fixtures for the desktop end-to-end tests.
//  - startEngine(): runs the REAL engine/server.py (read-only use) on a test
//    port, so the user's own Engine on 8765 is never touched.
//  - startFakeLlama(): a tiny llama-server stand-in that returns SYNTHETIC
//    replies (no model, no real data), including deliberately wrong wording.
//  - launchApp(): starts the Electron app (dev tree or a packaged .exe) with
//    an isolated, pre-seeded user-data folder.
import { _electron as electron } from "@playwright/test";
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import http from "node:http";

const here = dirname(fileURLToPath(import.meta.url));
export const DESKTOP = resolve(here, "..", "..");
export const PROJECT = resolve(DESKTOP, "..");
export const ENGINE_PORT = 8799;
export const LLAMA_PORT = 8099;

export function startEngine(port = ENGINE_PORT, scenario = "normal") {
  const py = process.platform === "win32" ? "python" : "python3";
  const child = spawn(py, ["-B", "server.py"], {
    cwd: join(PROJECT, "engine"),
    env: { ...process.env, ENGINE_PORT: String(port), ENGINE_SCENARIO: scenario, PYTHONDONTWRITEBYTECODE: "1" },
    stdio: "ignore",
  });
  return new Promise((res) => setTimeout(() => res(child), 1500));
}

/** mode: "good" (valid reply, wrong HR wording, no limitations) | "malformed" | "slow" */
export function startFakeLlama(port = LLAMA_PORT) {
  const state = { mode: "good", requests: [], maxBody: 0 };
  const server = http.createServer((req, res) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      const body = Buffer.concat(chunks).toString("utf8");
      state.requests.push({ path: req.url, method: req.method, origin: req.headers.origin || null, bytes: body.length });
      state.maxBody = Math.max(state.maxBody, body.length);
      if (req.url === "/health") {
        res.writeHead(200, { "Content-Type": "application/json" });
        return res.end(JSON.stringify({ status: "ok" }));
      }
      if (req.url === "/v1/chat/completions") {
        const send = () => {
          if (state.mode === "malformed") {
            res.writeHead(200, { "Content-Type": "application/json" });
            return res.end(JSON.stringify({ choices: [{ message: { content: "this is not json {" } }] }));
          }
          // Deliberately contradict the measured heart-rate trend, so the
          // app's consistency check must catch it.
          let hrTrend = "unchanged";
          try {
            const msg = JSON.parse(body).messages[1].content;
            const summary = JSON.parse(msg.slice(msg.indexOf("{")));
            hrTrend = summary.measurements.heart_rate.stats.trend;
          } catch { /* keep default */ }
          const wrong = hrTrend === "rose" ? "fell" : "rose";
          const content = JSON.stringify({
            summary: `SYNTHETIC TEST REPLY: heart_rate ${wrong} over the window.`,
            observations: [`heart_rate ${wrong}`],
            data_limitations: [],
          });
          res.writeHead(200, { "Content-Type": "application/json" });
          res.end(JSON.stringify({ choices: [{ message: { content } }], usage: { prompt_tokens: 600, completion_tokens: 60 } }));
        };
        return setTimeout(send, state.mode === "slow" ? 8000 : 1200);
      }
      res.writeHead(404);
      res.end();
    });
  });
  return new Promise((res) => server.listen(port, "127.0.0.1", () => res({ server, state })));
}

export function seedUserData(prefs = {}) {
  const dir = mkdtempSync(join(tmpdir(), "khacks-e2e-"));
  mkdirSync(dir, { recursive: true });
  const base = {
    version: 1, theme: "dark", accent: "#3fb6a8", chartPalette: "clinical", sidebarCollapsed: false, lastPage: "overview",
    activeStream: "engine", motion: "system", density: "comfortable",
    visual: { mode: "off", palette: "accent", intensity: 0.5, speed: 0.5, showOnOverview: false },
    endpoints: { engine: `ws://127.0.0.1:${ENGINE_PORT}`, nemotron: `http://127.0.0.1:${LLAMA_PORT}` },
    unityBuildDir: null, window: null,
  };
  writeFileSync(join(dir, "preferences.json"), JSON.stringify({ ...base, ...prefs }, null, 2));
  return dir;
}

export async function launchApp(userData, extraEnv = {}) {
  const exe = process.env.KHACKS_APP_EXE; // packaged build, if testing one
  const args = [];
  if (process.platform === "linux") args.push("--no-sandbox");
  if (!exe) args.push(DESKTOP);
  const app = await electron.launch({
    executablePath: exe || undefined,
    args,
    env: { ...process.env, NODE_OPTIONS: "", KHACKS_USER_DATA: userData, ...extraEnv },
  });
  const win = await app.firstWindow();
  const problems = [];
  const watch = (page) => {
    page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
    page.on("pageerror", (e) => problems.push("pageerror: " + e.message));
  };
  watch(win);
  app.on("window", watch);
  await win.waitForSelector("#shell:not([hidden])", { timeout: 20000 });
  await win.waitForFunction(() => document.getElementById("boot").classList.contains("done"));
  return { app, win, problems };
}

/** Elements whose text is cut off without an intended ellipsis, plus page-level horizontal overflow. */
export async function layoutAudit(page) {
  return page.evaluate(() => {
    const issues = [];
    const sc = document.querySelector(".content") || document.querySelector(".window-body");
    if (sc && sc.scrollWidth > sc.clientWidth + 1) issues.push(`horizontal overflow ${sc.scrollWidth} > ${sc.clientWidth}`);
    if (document.documentElement.scrollWidth > window.innerWidth + 1) issues.push("document wider than window");
    const all = document.querySelectorAll("button, h1, h2, h3, .status, .tag, .nav-item .label, .readout .value, .kv dd, td, th, .link-card b, .pill, label, .notice");
    for (const el of all) {
      if (el.closest("[hidden]") || el.offsetParent === null) continue;
      if (el.classList.contains("clip") || el.closest(".clip")) continue;
      const cs = getComputedStyle(el);
      const clipsX = el.scrollWidth > el.clientWidth + 1 && cs.overflowX !== "visible";
      const clipsY = el.scrollHeight > el.clientHeight + 2 && cs.overflowY !== "visible" && cs.overflowY !== "auto";
      if (clipsX || clipsY) issues.push(`${el.tagName.toLowerCase()}.${[...el.classList].join(".")}: "${(el.textContent || "").trim().slice(0, 40)}"`);
      // text escaping its parent box horizontally
      const r = el.getBoundingClientRect(), p = el.parentElement && el.parentElement.getBoundingClientRect();
      if (p && r.width > 0 && (r.right > p.right + 2 || r.left < p.left - 2) && !el.closest(".chart") && getComputedStyle(el.parentElement).overflowX === "visible") {
        if (!el.closest(".table-wrap") && !el.closest("[data-tip]")) issues.push(`escapes parent: ${el.tagName.toLowerCase()} "${(el.textContent || "").trim().slice(0, 30)}"`);
      }
    }
    return issues.slice(0, 20);
  });
}

export const PAGES = ["overview", "live", "trends", "wards", "replay", "ai", "imaging", "datalab", "events", "unity", "appearance", "settings"];
export const SIZES = [[1280, 720], [1366, 768], [1600, 900], [1920, 1080]];
