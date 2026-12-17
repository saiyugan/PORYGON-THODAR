// Unit tests for the main-process modules (plain Node, no Electron).
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import http from "node:http";
import { EventEmitter } from "node:events";
import { createHash } from "node:crypto";

const require = createRequire(import.meta.url);
const V = require("../../main/validate.js");
const nemotron = require("../../main/nemotron.js");
const { UnityLauncher } = require("../../main/unity.js");
const { PrefsStore } = require("../../main/prefs.js");
const ROOT = resolve(import.meta.dirname, "..", "..");

test("service URLs: loopback only, right scheme, explicit port, no path", () => {
  assert.equal(V.normaliseServiceUrl("ws://127.0.0.1:8765", "engine"), "ws://127.0.0.1:8765");
  assert.equal(V.normaliseServiceUrl("ws://localhost:8765/", "engine"), "ws://127.0.0.1:8765");
  assert.equal(V.normaliseServiceUrl("http://127.0.0.1:8080", "nemotron"), "http://127.0.0.1:8080");
  for (const bad of ["ws://192.168.1.5:8765", "wss://127.0.0.1:8765", "http://127.0.0.1:8765", "ws://127.0.0.1", "ws://127.0.0.1:80",
    "ws://user:pw@127.0.0.1:8765", "ws://127.0.0.1:8765/x", "ws://127.0.0.1:8765?a=1", "ws://evil.com:8765", "", null, 42, "x".repeat(100)]) {
    assert.equal(V.normaliseServiceUrl(bad, "engine"), null, String(bad));
  }
  assert.equal(V.normaliseServiceUrl("https://127.0.0.1:8080", "nemotron"), null);
});

test("prefs merge keeps only known, valid values and never takes unityBuildDir from the renderer", () => {
  const p = V.mergePrefs(V.DEFAULT_PREFS, {
    theme: "light", accent: "#AABBCC", chartPalette: "nope", lastPage: "settings", activeStream: "preview",
    visual: { mode: "ascii", palette: "spectrum", intensity: 7, speed: -1, showOnOverview: true },
    endpoints: { engine: "ws://10.0.0.1:8765", nemotron: "http://127.0.0.1:9000" },
    unityBuildDir: "C:\\Windows", __proto__: { polluted: true }, extra: 1, window: { x: 1, y: 2, width: 100, height: 100 },
  });
  assert.equal(p.theme, "light");
  assert.equal(p.accent, "#aabbcc");
  assert.equal(p.chartPalette, "clinical");
  assert.equal(p.lastPage, "settings");
  assert.equal(p.activeStream, "preview");
  assert.deepEqual(p.visual, { mode: "ascii", palette: "spectrum", intensity: 1, speed: 0, showOnOverview: true });
  assert.equal(p.endpoints.engine, "ws://127.0.0.1:8765");
  assert.equal(p.endpoints.nemotron, "http://127.0.0.1:9000");
  assert.equal(p.unityBuildDir, null);
  assert.equal(p.window, null); // too small to be a real window
  assert.equal("extra" in p, false);
  assert.equal({}.polluted, undefined);
});

test("PrefsStore persists atomically and resets by overwriting (never deleting)", () => {
  const dir = mkdtempSync(join(tmpdir(), "khprefs-"));
  const s = new PrefsStore(dir);
  s.update({ theme: "light" });
  s.setUnityBuildDir("relative\\path");
  assert.equal(s.get().unityBuildDir, null);
  const abs = process.platform === "win32" ? "C:\\Builds\\Unity" : "/opt/unity";
  s.setUnityBuildDir(abs);
  const s2 = new PrefsStore(dir);
  assert.equal(s2.get().theme, "light");
  assert.equal(s2.get().unityBuildDir, abs);
  s2.update({ unityBuildDir: "/etc" });
  assert.equal(s2.get().unityBuildDir, abs);
  s2.reset();
  assert.equal(new PrefsStore(dir).get().theme, "dark");
  assert.ok(existsSync(join(dir, "preferences.json")));
  writeFileSync(join(dir, "preferences.json"), "{ not json");
  assert.equal(new PrefsStore(dir).get().theme, "dark");
});

test("Nemotron request validation: two endpoints, bounded body", () => {
  assert.equal(V.validateNemotronRequest({ path: "/health", method: "GET" }).ok, true);
  assert.equal(V.validateNemotronRequest({ path: "/v1/models", method: "GET" }).ok, false);
  assert.equal(V.validateNemotronRequest({ path: "/health", method: "POST" }).ok, false);
  const good = JSON.stringify({ messages: [{}, {}], max_tokens: 350 });
  assert.equal(V.validateNemotronRequest({ path: "/v1/chat/completions", method: "POST", body: good }).ok, true);
  assert.equal(V.validateNemotronRequest({ path: "/v1/chat/completions", method: "POST", body: JSON.stringify({ messages: [], max_tokens: 99999 }) }).ok, false);
  assert.equal(V.validateNemotronRequest({ path: "/v1/chat/completions", method: "POST", body: "x".repeat(70000) }).ok, false);
  assert.equal(V.validateNemotronRequest({ path: "/v1/chat/completions", method: "POST", body: "nope" }).ok, false);
});

test("Nemotron proxy: talks to loopback, handles refusal, timeout, cancel and size cap", async () => {
  let mode = "ok";
  const server = http.createServer((req, res) => {
    if (mode === "hang") return; // never answers
    if (mode === "huge") { res.writeHead(200); res.end("x".repeat(nemotron.MAX_RESPONSE_BYTES + 10)); return; }
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ status: "ok", origin: req.headers.origin || null }));
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const r1 = await nemotron.request(base, { path: "/health", method: "GET" }, 2000);
  assert.equal(r1.ok, true);
  assert.equal(JSON.parse(r1.text).origin, null);
  assert.equal((await nemotron.request("http://10.1.1.1:8080", { path: "/health", method: "GET" })).ok, false);
  mode = "hang";
  const t = await nemotron.request(base, { path: "/health", method: "GET" }, 1000);
  assert.equal(t.error, "timeout");
  const pending = nemotron.request(base, { id: "abc", path: "/health", method: "GET" }, 10000);
  setTimeout(() => nemotron.cancel("abc"), 100);
  assert.equal((await pending).error, "cancelled");
  mode = "huge";
  assert.match((await nemotron.request(base, { path: "/health", method: "GET" }, 2000)).error, /too large/);
  server.close();
  const refused = await nemotron.request("http://127.0.0.1:1", { path: "/health", method: "GET" }, 2000);
  assert.equal(refused.ok, false);
  assert.equal(refused.status, 0);
});

function fakeFs(files) {
  return { existsSync: (p) => files.has(p), statSync: (p) => ({ isFile: () => !p.endsWith("_Data") && files.has(p) }) };
}

test("Unity build detection explains exactly what is missing", () => {
  const dir = process.platform === "win32" ? "C:\\U" : "/u";
  const j = (n) => join(dir, n);
  assert.equal(V.inspectUnityBuild(null, fakeFs(new Set())).state, "not-configured");
  assert.equal(V.inspectUnityBuild("relative", fakeFs(new Set())).state, "missing");
  assert.match(V.inspectUnityBuild(dir, fakeFs(new Set())).reason, /does not exist/);
  assert.match(V.inspectUnityBuild(dir, fakeFs(new Set([dir]))).reason, /KHacksUnity.exe was not found/);
  assert.match(V.inspectUnityBuild(dir, fakeFs(new Set([dir, j("KHacksUnity.exe")]))).reason, /UnityPlayer.dll/);
  assert.match(V.inspectUnityBuild(dir, fakeFs(new Set([dir, j("KHacksUnity.exe"), j("UnityPlayer.dll")]))).reason, /_Data/);
  const ok = V.inspectUnityBuild(dir, fakeFs(new Set([dir, j("KHacksUnity.exe"), j("UnityPlayer.dll"), j("KHacksUnity_Data")])));
  assert.equal(ok.state, "available");
  assert.equal(ok.exe, j("KHacksUnity.exe"));
});

test("Unity launcher: fixed args, no shell, single instance, exit and spawn errors handled", () => {
  const dir = process.platform === "win32" ? "C:\\U" : "/u";
  const fs = fakeFs(new Set([dir, join(dir, "KHacksUnity.exe"), join(dir, "UnityPlayer.dll"), join(dir, "KHacksUnity_Data")]));
  const calls = [];
  const events = [];
  let child;
  const spawnImpl = (cmd, args, opts) => { calls.push({ cmd, args, opts }); child = new EventEmitter(); child.pid = 4242; child.kill = () => child.emit("exit", 0); return child; };
  const L = new UnityLauncher({ spawnImpl, fsApi: fs, onChange: (s) => events.push(s.process) });
  assert.equal(L.launch(dir, "ws://127.0.0.1:8765").ok, true);
  assert.equal(calls[0].opts.shell, false);
  assert.deepEqual(calls[0].args, V.unityLaunchArgs("ws://127.0.0.1:8765"));
  assert.equal(L.launch(dir, "ws://127.0.0.1:8765").ok, false);
  child.emit("exit", 3);
  assert.equal(L.state.process, "crashed");
  assert.match(L.state.error, /code 3/);
  assert.equal(L.stop().ok, false);
  L.launch(dir, "ws://127.0.0.1:8765");
  child.emit("error", Object.assign(new Error("x"), { code: "ENOENT" }));
  assert.equal(L.state.process, "failed");
  const L2 = new UnityLauncher({ spawnImpl: () => { throw Object.assign(new Error("x"), { code: "EACCES" }); }, fsApi: fs });
  assert.equal(L2.launch(dir, "ws://127.0.0.1:8765").ok, false);
  assert.deepEqual(events.slice(0, 2), ["running", "crashed"]);
  // Even a hostile engine URL cannot inject arguments.
  assert.deepEqual(V.unityLaunchArgs("ws://127.0.0.1:8765 --evil"), V.unityLaunchArgs("ws://127.0.0.1:8765"));
});

test("app:// file resolution cannot escape the renderer folder", () => {
  const r = join(ROOT, "renderer");
  assert.equal(V.resolveAppPath(r, "/"), join(r, "index.html"));
  assert.equal(V.resolveAppPath(r, "/js/app.js"), join(r, "js", "app.js"));
  for (const bad of ["/../main/main.js", "/..%2Fmain%2Fmain.js", "/%2e%2e/package.json", "/js/../../preload/preload.js", "/%00", "/%E0%A4%A"]) {
    assert.equal(V.resolveAppPath(r, bad), null, bad);
  }
});

test("shared modules in renderer are identical to the dashboard sources", () => {
  for (const f of ["telemetry.js", "preview_sim.js", "ai_insights.js"]) {
    const a = readFileSync(join(ROOT, "..", "dashboard", f));
    const b = readFileSync(join(ROOT, "renderer", "js", "shared", f));
    assert.equal(createHash("sha256").update(a).digest("hex"), createHash("sha256").update(b).digest("hex"), f);
  }
});

test("bundled dataset catalogue holds metadata/aggregates only and the Challenge 2019 licence stays unresolved", () => {
  const cat = JSON.parse(readFileSync(join(ROOT, "renderer", "data", "catalog.json"), "utf8"));
  assert.equal(cat.datasets.length, 15);
  const text = JSON.stringify(cat);
  for (const forbidden of ["subject_id", "hadm_id", "stay_id\"", "patientunitstayid", "p000001", "khacks-data", "\\\\raw\\\\"]) {
    assert.equal(text.includes(forbidden), false, forbidden);
  }
  const c = cat.datasets.find((d) => d.id === "challenge2019");
  assert.equal(c.licence.verified, false);
  assert.equal(c.licence.name, "UNRESOLVED");
  for (const d of cat.datasets.filter((x) => x.population === "healthy_volunteers")) {
    assert.ok(d.restrictions.some((r) => r.includes("NOT patient data")), d.id);
  }
});

test("renderer pages never use innerHTML with data (only the build-time icon sprite)", () => {
  const files = ["app.js", "lab.js", "unitywin.js", "core/dom.js", "core/streams.js", "core/ai.js", "core/theme.js", "core/bus.js", "ui/chart.js", "visual/effects.js",
    "pages/common.js", "pages/overview.js", "pages/live.js", "pages/trends.js", "pages/ai.js", "pages/datalab.js", "pages/events.js", "pages/unity.js", "pages/appearance.js", "pages/settings.js"];
  for (const f of files) {
    const src = readFileSync(join(ROOT, "renderer", "js", f), "utf8");
    assert.equal(/innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function/.test(src), false, f);
  }
});
