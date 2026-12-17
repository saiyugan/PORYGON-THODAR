"use strict";
/**
 * KHacks Monitor - Electron main process.
 *
 * Security model (see docs/desktop_app_architecture.md):
 *   - Every renderer: contextIsolation, sandbox, no Node integration,
 *     a tiny preload bridge, a strict CSP, no navigation, no new windows,
 *     no permissions, no <webview>.
 *   - Pages are served from the private app:// scheme (not file://).
 *   - Renderer network access is limited to the local Engine WebSocket.
 *     The local model is reached only through this process (nemotron.js).
 *   - Chromium background networking (component updates, pings, etc.) is
 *     switched off so the app makes no unrequested internet connections.
 *   - IPC calls are accepted only from our own windows, and every argument
 *     is validated (validate.js).
 * The Engine (engine/) is not touched or launched by this app.
 */
const path = require("node:path");
const fs = require("node:fs");
const { app, BrowserWindow, protocol, ipcMain, session, Menu, dialog, nativeTheme, shell } = require("electron");
const { resolveAppPath, normaliseServiceUrl } = require("./validate");
const { PrefsStore } = require("./prefs");
const nemotron = require("./nemotron");
const { UnityLauncher } = require("./unity");
const { ImagingModels, defaultModelsDir } = require("./imaging");
const { ThodarClient } = require("./thodar");

const APP_ORIGIN = "app://khacks";

// THODAR Field mode: the ASHA worker / nurse application in its own window.
//   electron <desktop> --thodar-field [--thodar-url=http://127.0.0.1:8772] [--demo-dir=E:\THODAR_demo]
// --demo-dir enables LOCAL DEMO MODE: role quick-select (still a real backend
// sign-in; passwords are read here from the demo folder and never sent to the
// page) and "open the QR record in the browser" for the synthetic demo patient.
function argValue(name) {
  const hit = process.argv.find((a) => a.startsWith(`--${name}=`));
  return hit ? hit.slice(name.length + 3) : null;
}
const FIELD_MODE = process.argv.includes("--thodar-field") || process.env.THODAR_APP === "field";
const FIELD_URL = argValue("thodar-url");
const DEMO_DIR = (() => {
  const d = argValue("demo-dir");
  return d && path.isAbsolute(d) && fs.existsSync(path.join(d, "demo_credentials.txt")) ? d : null;
})();
const RENDERER = path.join(__dirname, "..", "renderer");
const ICON = path.join(__dirname, "..", "build", "icon.png");

// ---- isolate test runs (Playwright) from the real profile -----------------
if (process.env.KHACKS_USER_DATA && path.isAbsolute(process.env.KHACKS_USER_DATA)) {
  app.setPath("userData", process.env.KHACKS_USER_DATA);
}
app.setAppUserModelId(FIELD_MODE ? "org.thodar.field" : "org.khacks.monitor");

// ---- no unrequested network traffic from Chromium itself ------------------
for (const sw of ["disable-background-networking", "disable-component-update", "disable-domain-reliability",
  "no-pings", "disable-breakpad", "disable-sync", "metrics-recording-only"]) {
  app.commandLine.appendSwitch(sw);
}
app.commandLine.appendSwitch("disable-features",
  "OptimizationHints,MediaRouter,DialMediaRouteProvider,AutofillServerCommunication,CertificateTransparencyComponentUpdater,Translate,InterestFeedContentSuggestions");

protocol.registerSchemesAsPrivileged([
  { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, codeCache: true } },
]);

if (!app.requestSingleInstanceLock()) {
  app.quit();
}

const MIME = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png",
  ".mjs": "text/javascript; charset=utf-8", ".wasm": "application/wasm",
};
const CSP = [
  "default-src 'none'", "script-src 'self' 'wasm-unsafe-eval'", "style-src 'self'", "font-src 'self'", "img-src 'self' data:",
  "connect-src 'self' ws://127.0.0.1:* ws://localhost:*", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'", "object-src 'none'",
].join("; ");

let prefs;
let thodar; // THODAR record backend client; holds the login token in memory only
let mainWin = null;
let fieldWin = null;
let labWin = null;
let unityWin = null;
const ourWebContents = new Set();
const diag = { blockedRequests: 0, blockedHosts: new Set(), startedAt: Date.now() };

const imaging = new ImagingModels(() => prefs.get().imagingModelsDir || defaultModelsDir());
const unity = new UnityLauncher({
  onChange: (state) => broadcast("unity:changed", state),
});

function broadcast(channel, payload) {
  for (const w of BrowserWindow.getAllWindows()) {
    if (!w.isDestroyed()) w.webContents.send(channel, payload);
  }
}

function themeBackground() {
  const t = prefs.get().theme;
  const dark = t === "dark" || (t === "system" && nativeTheme.shouldUseDarkColors);
  return dark ? "#0e1013" : "#f5f6f8";
}

function devUnityDefault() {
  if (process.env.KHACKS_UNITY_BUILD_DIR && path.isAbsolute(process.env.KHACKS_UNITY_BUILD_DIR)) return process.env.KHACKS_UNITY_BUILD_DIR;
  if (app.isPackaged) return null;
  return path.resolve(__dirname, "..", "..", "unity", "Build");
}
function unityDir() {
  return prefs.get().unityBuildDir || devUnityDefault();
}

function secureWebPreferences() {
  return {
    preload: path.join(__dirname, "..", "preload", "preload.js"),
    contextIsolation: true,
    nodeIntegration: false,
    sandbox: true,
    webSecurity: true,
    webviewTag: false,
    spellcheck: false,
    devTools: process.env.KHACKS_DEVTOOLS === "1",
  };
}

function track(win) {
  const id = win.webContents.id;
  ourWebContents.add(id);
  win.on("closed", () => ourWebContents.delete(id));
}

function createMainWindow() {
  const p = prefs.get();
  const b = p.window;
  mainWin = new BrowserWindow({
    title: "K! Hacks Monitor",
    width: b ? b.width : 1440,
    height: b ? b.height : 900,
    x: b ? b.x : undefined,
    y: b ? b.y : undefined,
    minWidth: 1024,
    minHeight: 640,
    show: false,
    backgroundColor: themeBackground(),
    icon: ICON,
    webPreferences: secureWebPreferences(),
  });
  track(mainWin);
  if (b && b.maximized) mainWin.maximize();
  mainWin.once("ready-to-show", () => mainWin.show());
  const saveBounds = () => {
    if (!mainWin || mainWin.isDestroyed() || mainWin.isMinimized()) return;
    const nb = mainWin.getNormalBounds();
    prefs.update({ window: { ...nb, maximized: mainWin.isMaximized() } });
  };
  mainWin.on("close", saveBounds);
  mainWin.on("closed", () => {
    mainWin = null;
    for (const w of [labWin, unityWin]) if (w && !w.isDestroyed()) w.close();
  });
  mainWin.loadURL(`${APP_ORIGIN}/index.html`);
}

function createFieldWindow() {
  fieldWin = new BrowserWindow({
    title: "THODAR Field — ASHA worker & nurse" + (DEMO_DIR ? " (demo, synthetic data)" : ""),
    width: 1366, height: 880, minWidth: 900, minHeight: 640, show: false,
    backgroundColor: "#f4f6f8", icon: ICON, webPreferences: secureWebPreferences(),
  });
  track(fieldWin);
  fieldWin.once("ready-to-show", () => fieldWin.show());
  fieldWin.on("closed", () => { fieldWin = null; });
  fieldWin.loadURL(`${APP_ORIGIN}/field.html`);
}

function demoAccounts() {
  if (!DEMO_DIR) return [];
  return fs.readFileSync(path.join(DEMO_DIR, "demo_credentials.txt"), "utf8").split(/\r?\n/)
    .filter((l) => l && !l.startsWith("#")).map((l) => l.split(", "))
    .filter((p) => p.length >= 4).map(([login, password, role, ...name]) => ({ login, password, role, name: name.join(", ") }));
}

function createChildWindow(kind) {
  const spec = kind === "lab"
    ? { title: "Simulation Lab — K! Hacks Monitor", width: 1040, height: 760, minWidth: 880, minHeight: 600, page: "lab.html" }
    : { title: "Unity Simulation — K! Hacks Monitor", width: 760, height: 600, minWidth: 640, minHeight: 520, page: "unity.html" };
  const existing = kind === "lab" ? labWin : unityWin;
  if (existing && !existing.isDestroyed()) {
    if (existing.isMinimized()) existing.restore();
    existing.focus();
    return;
  }
  const win = new BrowserWindow({
    title: spec.title, width: spec.width, height: spec.height, minWidth: spec.minWidth, minHeight: spec.minHeight,
    show: false, backgroundColor: themeBackground(), icon: ICON, webPreferences: secureWebPreferences(),
  });
  track(win);
  win.once("ready-to-show", () => win.show());
  win.loadURL(`${APP_ORIGIN}/${spec.page}`);
  if (kind === "lab") {
    labWin = win;
    win.on("closed", () => { labWin = null; });
  } else {
    unityWin = win;
    win.on("closed", () => { unityWin = null; });
  }
}

// ---- IPC ------------------------------------------------------------------
function fromUs(event) {
  const url = event.senderFrame && event.senderFrame.url;
  return ourWebContents.has(event.sender.id) && typeof url === "string" && url.startsWith(APP_ORIGIN + "/");
}
function handle(channel, fn) {
  ipcMain.handle(channel, async (event, ...args) => {
    if (!fromUs(event)) throw new Error("rejected");
    return fn(event, ...args);
  });
}

function registerIpc() {
  handle("prefs:get", () => prefs.get());
  handle("prefs:set", (_e, patch) => {
    const next = prefs.update(patch);
    if (!FIELD_MODE) thodar.setBaseUrl(next.endpoints.thodar);
    broadcast("prefs:changed", next);
    return next;
  });
  handle("prefs:reset", () => {
    const next = prefs.reset();
    if (!FIELD_MODE) thodar.setBaseUrl(next.endpoints.thodar);
    broadcast("prefs:changed", next);
    return next;
  });
  handle("win:open", (_e, kind) => {
    if (kind !== "lab" && kind !== "unity") return false;
    createChildWindow(kind);
    return true;
  });
  handle("nemotron:request", (_e, req) => nemotron.request(prefs.get().endpoints.nemotron, req, req && req.timeoutMs));
  handle("nemotron:cancel", (_e, id) => (typeof id === "string" ? nemotron.cancel(id) : false));
  handle("unity:status", () => ({ dir: unityDir(), ...unity.status(unityDir()) }));
  handle("unity:launch", () => unity.launch(unityDir(), prefs.get().endpoints.engine));
  handle("unity:stop", () => unity.stop());
  handle("unity:chooseFolder", async (event) => {
    const parent = BrowserWindow.fromWebContents(event.sender);
    const r = await dialog.showOpenDialog(parent, {
      title: "Choose the Unity build folder (the one containing KHacksUnity.exe)",
      properties: ["openDirectory"],
    });
    if (r.canceled || !r.filePaths[0]) return { changed: false };
    prefs.setUnityBuildDir(r.filePaths[0]);
    return { changed: true, dir: r.filePaths[0], ...unity.status(r.filePaths[0]) };
  });
  handle("unity:openDocs", () => {
    const doc = path.resolve(__dirname, "..", "..", "docs", "desktop_app_architecture.md");
    if (!app.isPackaged && fs.existsSync(doc)) shell.showItemInFolder(doc);
    return true;
  });
  // THODAR records: the page never sees the token, only session facts and data.
  handle("thodar:health", () => thodar.health());
  handle("thodar:session", () => thodar.session());
  handle("thodar:login", (_e, creds) => (creds && typeof creds === "object"
    ? thodar.login(creds.login, creds.password) : { ok: false, status: 0, kind: "validation", message: "Enter a login name and password." }));
  handle("thodar:logout", () => thodar.logout());
  handle("thodar:call", (_e, op, params) => thodar.call(op, params));
  // Open a record document with the system viewer: bytes go to a fresh temp
  // file (random name, fixed extension for the allowed type), never to the page.
  handle("thodar:openDocument", async (_e, params) => {
    const r = await thodar.fetchDocument(params);
    if (!r.ok) return r;
    const dir = fs.mkdtempSync(path.join(app.getPath("temp"), "thodar-doc-"));
    const file = path.join(dir, "document" + r.extension);
    fs.writeFileSync(file, r.data);
    const err = await shell.openPath(file);
    return err ? { ok: false, status: 0, kind: "server", message: "No program could open the document." } : { ok: true, status: 200 };
  });
  handle("thodar:mode", () => ({ field: FIELD_MODE, demo: !!DEMO_DIR, server: thodar.session().server }));
  handle("thodar:demoAccounts", () => demoAccounts().filter((a) => a.role !== "patient")
    .map(({ login, role, name }) => ({ login, role, name })));
  handle("thodar:demoLogin", (_e, login) => {
    const acc = demoAccounts().find((a) => a.login === login && a.role !== "patient");
    return acc ? thodar.login(acc.login, acc.password)
      : { ok: false, status: 0, kind: "validation", message: "Demo mode is off or the account is unknown." };
  });
  handle("thodar:openQrDemo", async () => {
    if (!DEMO_DIR) return { ok: false, message: "Demo mode is off." };
    const url = fs.readFileSync(path.join(DEMO_DIR, "demo_qr_link.txt"), "utf8").trim();
    if (!/^http:\/\/127\.0\.0\.1:\d{4,5}\/r\/[A-Za-z0-9_-]{20,64}$/.test(url)) return { ok: false, message: "The demo QR link is not a local link." };
    await shell.openExternal(url);  // the ordinary browser, as a phone camera would open it
    return { ok: true };
  });
  handle("imaging:list", () => imaging.list());
  handle("imaging:load", (_e, name) => imaging.load(name));
  handle("imaging:chooseFolder", async (event) => {
    const parent = BrowserWindow.fromWebContents(event.sender);
    const r = await dialog.showOpenDialog(parent, {
      title: "Choose the folder that contains trained imaging models",
      properties: ["openDirectory"],
    });
    if (r.canceled || !r.filePaths[0]) return { changed: false };
    prefs.setImagingModelsDir(r.filePaths[0]);
    return { changed: true, ...imaging.list() };
  });
  handle("app:info", () => ({
    name: "KHacks Monitor",
    version: app.getVersion(),
    electron: process.versions.electron,
    chromium: process.versions.chrome,
    node: process.versions.node,
    platform: `${process.platform} ${process.arch}`,
    packaged: app.isPackaged,
    prefsFile: "preferences.json in the app's user-data folder",
  }));
  handle("diag:get", () => ({
    blockedRequests: diag.blockedRequests,
    blockedHosts: [...diag.blockedHosts].slice(0, 10),
    uptimeSeconds: Math.round((Date.now() - diag.startedAt) / 1000),
    windows: BrowserWindow.getAllWindows().length,
  }));
}

// ---- hardening for every web contents ---------------------------------------
app.on("web-contents-created", (_e, contents) => {
  contents.setWindowOpenHandler(() => ({ action: "deny" }));
  contents.on("will-navigate", (ev, url) => {
    if (!url.startsWith(APP_ORIGIN + "/")) ev.preventDefault();
  });
  contents.on("will-redirect", (ev, url) => {
    if (!url.startsWith(APP_ORIGIN + "/")) ev.preventDefault();
  });
  contents.on("will-attach-webview", (ev) => ev.preventDefault());
});

function allowedRequest(url) {
  if (url.startsWith(APP_ORIGIN + "/") || url.startsWith("devtools://") || url.startsWith("data:")) return true;
  try {
    const u = new URL(url);
    return (u.protocol === "ws:") && (u.hostname === "127.0.0.1" || u.hostname === "localhost");
  } catch {
    return false;
  }
}

function hardenSession(ses) {
  // The spell-checker would otherwise download a dictionary from Google
  // (redirector.gvt1.com) on first run; we have no free-text editing.
  ses.setSpellCheckerEnabled(false);
  if (typeof ses.setSpellCheckerDictionaryDownloadURL === "function") ses.setSpellCheckerDictionaryDownloadURL("http://127.0.0.1:9/");
  ses.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  ses.setPermissionCheckHandler(() => false);
  ses.webRequest.onBeforeRequest((details, cb) => {
    if (allowedRequest(details.url)) return cb({});
    diag.blockedRequests += 1;
    try { diag.blockedHosts.add(new URL(details.url).host); } catch { /* ignore */ }
    cb({ cancel: true });
  });
  ses.on("will-download", (ev) => ev.preventDefault());
}

app.whenReady().then(() => {
  prefs = new PrefsStore(app.getPath("userData"));
  thodar = new ThodarClient({ baseUrl: (FIELD_MODE && FIELD_URL) || prefs.get().endpoints.thodar });
  Menu.setApplicationMenu(null);
  hardenSession(session.defaultSession);
  protocol.handle("app", async (request) => {
    const u = new URL(request.url);
    if (u.host !== "khacks") return new Response("Not found", { status: 404 });
    const file = resolveAppPath(RENDERER, u.pathname);
    if (!file || !fs.existsSync(file) || !fs.statSync(file).isFile()) return new Response("Not found", { status: 404 });
    const type = MIME[path.extname(file).toLowerCase()] || "application/octet-stream";
    const headers = { "Content-Type": type, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" };
    if (type.startsWith("text/html")) headers["Content-Security-Policy"] = CSP;
    return new Response(fs.readFileSync(file), { status: 200, headers });
  });
  registerIpc();
  nativeTheme.on("updated", () => broadcast("theme:system", nativeTheme.shouldUseDarkColors));
  if (FIELD_MODE) createFieldWindow(); else createMainWindow();
});

app.on("second-instance", () => {
  if (fieldWin) {
    if (fieldWin.isMinimized()) fieldWin.restore();
    fieldWin.focus();
  }
  if (mainWin) {
    if (mainWin.isMinimized()) mainWin.restore();
    mainWin.focus();
  }
});

app.on("window-all-closed", () => {
  unity.stop();
  app.quit();
});

module.exports = { allowedRequest, normaliseServiceUrl };
