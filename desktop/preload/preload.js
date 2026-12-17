"use strict";
/**
 * The ONLY bridge between the sandboxed pages and the main process.
 * Exposes a fixed set of functions; no raw ipcRenderer, no Node APIs.
 * Arguments are validated again in main/validate.js.
 */
const { contextBridge, ipcRenderer } = require("electron");

const listeners = new Map();
function on(channel, allowed) {
  return (fn) => {
    if (!allowed.includes(channel) || typeof fn !== "function") return () => {};
    const wrapped = (_event, payload) => fn(payload);
    ipcRenderer.on(channel, wrapped);
    listeners.set(fn, wrapped);
    return () => ipcRenderer.removeListener(channel, wrapped);
  };
}
const EVENTS = ["prefs:changed", "unity:changed", "theme:system"];

contextBridge.exposeInMainWorld("khacks", Object.freeze({
  desktop: true,
  prefs: Object.freeze({
    get: () => ipcRenderer.invoke("prefs:get"),
    set: (patch) => ipcRenderer.invoke("prefs:set", patch),
    reset: () => ipcRenderer.invoke("prefs:reset"),
    onChange: on("prefs:changed", EVENTS),
  }),
  windows: Object.freeze({
    openLab: () => ipcRenderer.invoke("win:open", "lab"),
    openUnity: () => ipcRenderer.invoke("win:open", "unity"),
  }),
  nemotron: Object.freeze({
    request: (req) => ipcRenderer.invoke("nemotron:request", req),
    cancel: (id) => ipcRenderer.invoke("nemotron:cancel", id),
  }),
  unity: Object.freeze({
    status: () => ipcRenderer.invoke("unity:status"),
    launch: () => ipcRenderer.invoke("unity:launch"),
    stop: () => ipcRenderer.invoke("unity:stop"),
    chooseFolder: () => ipcRenderer.invoke("unity:chooseFolder"),
    onChange: on("unity:changed", EVENTS),
  }),
  // THODAR patient records (backend on loopback, reached via the main process).
  thodar: Object.freeze({
    health: () => ipcRenderer.invoke("thodar:health"),
    session: () => ipcRenderer.invoke("thodar:session"),
    login: (login, password) => ipcRenderer.invoke("thodar:login", { login, password }),
    logout: () => ipcRenderer.invoke("thodar:logout"),
    call: (op, params) => ipcRenderer.invoke("thodar:call", op, params),
    openDocument: (patientId, documentId) => ipcRenderer.invoke("thodar:openDocument", { patientId, documentId }),
    mode: () => ipcRenderer.invoke("thodar:mode"),
    demoAccounts: () => ipcRenderer.invoke("thodar:demoAccounts"),
    demoLogin: (login) => ipcRenderer.invoke("thodar:demoLogin", login),
    openQrDemo: () => ipcRenderer.invoke("thodar:openQrDemo"),
  }),
  imaging: Object.freeze({
    list: () => ipcRenderer.invoke("imaging:list"),
    load: (name) => ipcRenderer.invoke("imaging:load", name),
    chooseFolder: () => ipcRenderer.invoke("imaging:chooseFolder"),
  }),
  system: Object.freeze({
    info: () => ipcRenderer.invoke("app:info"),
    diagnostics: () => ipcRenderer.invoke("diag:get"),
    onThemeChange: on("theme:system", EVENTS),
  }),
}));
