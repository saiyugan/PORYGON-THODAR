"use strict";
/**
 * Pure validation helpers for the main process (no Electron imports, so the
 * unit tests can run them in plain Node).
 *
 * Everything that crosses the renderer -> main boundary is checked here.
 * The renderer is treated as untrusted input even though it is our own code.
 */

const path = require("node:path");

const LOOPBACK_HOSTS = new Set(["127.0.0.1", "localhost", "::1", "[::1]"]);

/**
 * Accept only loopback service URLs of the expected scheme, with an explicit
 * port and no path/query/credentials. Returns a normalised string or null.
 *   kind "engine"   -> ws://127.0.0.1:8765
 *   kind "nemotron" -> http://127.0.0.1:8080
 *   kind "thodar"   -> http://127.0.0.1:8770 (THODAR patient-record backend)
 */
function normaliseServiceUrl(value, kind) {
  if (typeof value !== "string" || value.length > 64) return null;
  let u;
  try {
    u = new URL(value.trim());
  } catch {
    return null;
  }
  const scheme = kind === "engine" || kind === "replay" ? "ws:" : kind === "nemotron" || kind === "thodar" ? "http:" : null;
  if (!scheme || u.protocol !== scheme) return null;
  if (!LOOPBACK_HOSTS.has(u.hostname)) return null;
  if (u.username || u.password || u.search || u.hash) return null;
  if (u.pathname !== "/" && u.pathname !== "") return null;
  const port = Number(u.port);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) return null;
  const host = u.hostname === "localhost" ? "127.0.0.1" : u.hostname;
  return `${scheme}//${host}:${port}`;
}

const THEMES = ["dark", "light", "system"];
const PALETTES = ["clinical", "spectrum", "contrast", "mono", "colorblind"];
const VISUAL_MODES = ["off", "exploded", "particles", "ascii", "dither"];
const STREAMS = ["engine", "preview"];
const MOTION = ["system", "reduce", "full"];
const DENSITY = ["comfortable", "compact"];

const DEFAULT_PREFS = Object.freeze({
  version: 1,
  theme: "dark",
  accent: "#3fb6a8",
  chartPalette: "clinical",
  sidebarCollapsed: false,
  lastPage: "overview",
  activeStream: "engine",
  motion: "system",
  density: "comfortable",
  visual: Object.freeze({ mode: "off", palette: "accent", intensity: 0.5, speed: 0.5, showOnOverview: false }),
  endpoints: Object.freeze({ engine: "ws://127.0.0.1:8765", nemotron: "http://127.0.0.1:8080", replay: "ws://127.0.0.1:8766",
    thodar: "http://127.0.0.1:8770" }),
  unityBuildDir: null,
  imagingModelsDir: null,
  window: null,
});

const PAGES = ["overview", "live", "trends", "ai", "imaging", "wards", "replay", "datalab", "events", "unity", "appearance", "settings",
  "records", "patients", "account"];

function isHexColour(v) {
  return typeof v === "string" && /^#[0-9a-fA-F]{6}$/.test(v);
}
function clamp01(v, dflt) {
  return typeof v === "number" && Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : dflt;
}
function pick(v, allowed, dflt) {
  return allowed.includes(v) ? v : dflt;
}

/** Validate window bounds; reject anything absurd. */
function sanitiseBounds(b) {
  if (!b || typeof b !== "object") return null;
  const n = (x) => (Number.isInteger(x) ? x : NaN);
  const out = { x: n(b.x), y: n(b.y), width: n(b.width), height: n(b.height), maximized: b.maximized === true };
  if ([out.x, out.y, out.width, out.height].some(Number.isNaN)) return null;
  if (out.width < 800 || out.height < 560 || out.width > 10000 || out.height > 10000) return null;
  if (Math.abs(out.x) > 20000 || Math.abs(out.y) > 20000) return null;
  return out;
}

/**
 * Merge an untrusted partial preferences object onto a base, keeping only
 * known keys with valid values. Unknown keys are dropped silently.
 */
function mergePrefs(base, patch) {
  const p = patch && typeof patch === "object" ? patch : {};
  const out = JSON.parse(JSON.stringify(base || DEFAULT_PREFS));
  if ("theme" in p) out.theme = pick(p.theme, THEMES, out.theme);
  if ("accent" in p && isHexColour(p.accent)) out.accent = p.accent.toLowerCase();
  if ("chartPalette" in p) out.chartPalette = pick(p.chartPalette, PALETTES, out.chartPalette);
  if ("sidebarCollapsed" in p) out.sidebarCollapsed = p.sidebarCollapsed === true;
  if ("lastPage" in p) out.lastPage = pick(p.lastPage, PAGES, out.lastPage);
  if ("activeStream" in p) out.activeStream = pick(p.activeStream, STREAMS, out.activeStream);
  if ("motion" in p) out.motion = pick(p.motion, MOTION, out.motion);
  if ("density" in p) out.density = pick(p.density, DENSITY, out.density);
  if (p.visual && typeof p.visual === "object") {
    const v = p.visual;
    out.visual = {
      mode: pick(v.mode, VISUAL_MODES, out.visual.mode),
      palette: typeof v.palette === "string" && (v.palette === "accent" || PALETTES.includes(v.palette)) ? v.palette : out.visual.palette,
      intensity: clamp01(v.intensity, out.visual.intensity),
      speed: clamp01(v.speed, out.visual.speed),
      showOnOverview: "showOnOverview" in v ? v.showOnOverview === true : out.visual.showOnOverview,
    };
  }
  if (p.endpoints && typeof p.endpoints === "object") {
    const e = normaliseServiceUrl(p.endpoints.engine, "engine");
    const m = normaliseServiceUrl(p.endpoints.nemotron, "nemotron");
    const r = normaliseServiceUrl(p.endpoints.replay, "replay");
    if (e) out.endpoints.engine = e;
    if (m) out.endpoints.nemotron = m;
    const t = normaliseServiceUrl(p.endpoints.thodar, "thodar");
    if (t) out.endpoints.thodar = t;
    if (r) out.endpoints.replay = r;
  }
  if (!out.endpoints.replay) out.endpoints.replay = DEFAULT_PREFS.endpoints.replay;
  if (!out.endpoints.thodar) out.endpoints.thodar = DEFAULT_PREFS.endpoints.thodar;
  if ("window" in p) out.window = sanitiseBounds(p.window);
  // unityBuildDir and imagingModelsDir are NOT settable from the renderer; only the main process
  // sets it after the user picks a folder in a native dialog.
  return out;
}

/** Nemotron proxy request from the renderer. Only two fixed endpoints. */
function validateNemotronRequest(req) {
  if (!req || typeof req !== "object") return { ok: false, error: "bad request" };
  if (req.path === "/health" && req.method === "GET") return { ok: true, path: "/health", method: "GET", body: null };
  if (req.path === "/v1/chat/completions" && req.method === "POST") {
    if (typeof req.body !== "string" || req.body.length > 64 * 1024) return { ok: false, error: "body too large or not text" };
    try {
      const b = JSON.parse(req.body);
      if (!b || !Array.isArray(b.messages) || b.messages.length > 4) return { ok: false, error: "unexpected body" };
      if (typeof b.max_tokens !== "number" || b.max_tokens > 1024) return { ok: false, error: "max_tokens too high" };
    } catch {
      return { ok: false, error: "body is not JSON" };
    }
    return { ok: true, path: req.path, method: "POST", body: req.body };
  }
  return { ok: false, error: "endpoint not allowed" };
}

const UNITY_EXE = "KHacksUnity.exe";
const UNITY_DATA = "KHacksUnity_Data";

/**
 * Check a folder for a Unity Windows player build named KHacksUnity.
 * fsApi is injected for tests: { existsSync, statSync }.
 * Returns { state: "available" | "not-configured" | "missing", reason, exe }.
 */
function inspectUnityBuild(dir, fsApi) {
  if (!dir) return { state: "not-configured", reason: "No Unity build folder has been chosen yet." };
  if (typeof dir !== "string" || !path.isAbsolute(dir)) return { state: "missing", reason: "The saved build folder is not an absolute path." };
  const exe = path.join(dir, UNITY_EXE);
  const checks = [
    [dir, "The build folder does not exist."],
    [exe, `${UNITY_EXE} was not found in the build folder.`],
    [path.join(dir, "UnityPlayer.dll"), "UnityPlayer.dll is missing (incomplete Unity build)."],
    [path.join(dir, UNITY_DATA), `${UNITY_DATA} folder is missing (incomplete Unity build).`],
  ];
  for (const [p, reason] of checks) {
    if (!fsApi.existsSync(p)) return { state: "missing", reason, exe: null };
  }
  if (!fsApi.statSync(exe).isFile()) return { state: "missing", reason: `${UNITY_EXE} is not a file.`, exe: null };
  return { state: "available", reason: "A KHacksUnity Windows build was found.", exe };
}

/** Fixed launch arguments: the documented interface for the future Unity build. */
function unityLaunchArgs(engineUrl) {
  const e = normaliseServiceUrl(engineUrl, "engine") || DEFAULT_PREFS.endpoints.engine;
  return ["-screen-fullscreen", "0", "-screen-width", "1280", "-screen-height", "720", "--khacks-engine", e, "--khacks-launcher", "1"];
}

/** Safe static-file resolution for the app:// protocol. Returns null on escape. */
function resolveAppPath(rendererRoot, urlPathname) {
  let decoded;
  try {
    decoded = decodeURIComponent(urlPathname || "/");
  } catch {
    return null;
  }
  if (decoded.includes("\0")) return null;
  const rel = decoded === "/" ? "index.html" : decoded.replace(/^\/+/, "");
  const full = path.resolve(rendererRoot, rel);
  const rootWithSep = path.resolve(rendererRoot) + path.sep;
  return full.startsWith(rootWithSep) ? full : null;
}

module.exports = {
  DEFAULT_PREFS,
  PAGES,
  THEMES,
  PALETTES,
  VISUAL_MODES,
  UNITY_EXE,
  UNITY_DATA,
  normaliseServiceUrl,
  mergePrefs,
  sanitiseBounds,
  validateNemotronRequest,
  inspectUnityBuild,
  unityLaunchArgs,
  resolveAppPath,
};
