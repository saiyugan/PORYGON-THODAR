"use strict";
/**
 * Local preferences: a small JSON file in Electron's userData folder
 * (%APPDATA%\KHacks Monitor\preferences.json on Windows).
 * Stores appearance, navigation, endpoints and window bounds only: never
 * telemetry, AI output or dataset content.
 */
const fs = require("node:fs");
const path = require("node:path");
const { DEFAULT_PREFS, mergePrefs } = require("./validate");

class PrefsStore {
  constructor(dir) {
    this.file = path.join(dir, "preferences.json");
    this.data = this._load();
  }

  _load() {
    try {
      const raw = JSON.parse(fs.readFileSync(this.file, "utf8"));
      const merged = mergePrefs(DEFAULT_PREFS, raw);
      if (typeof raw.unityBuildDir === "string" && path.isAbsolute(raw.unityBuildDir)) merged.unityBuildDir = raw.unityBuildDir;
      if (typeof raw.imagingModelsDir === "string" && path.isAbsolute(raw.imagingModelsDir)) merged.imagingModelsDir = raw.imagingModelsDir;
      return merged;
    } catch {
      return mergePrefs(DEFAULT_PREFS, {});
    }
  }

  get() {
    return JSON.parse(JSON.stringify(this.data));
  }

  /** Merge a validated patch from the renderer and save atomically. */
  update(patch) {
    const keepUnity = this.data.unityBuildDir;
    const keepModels = this.data.imagingModelsDir;
    this.data = mergePrefs(this.data, patch);
    this.data.unityBuildDir = keepUnity;
    this.data.imagingModelsDir = keepModels;
    this._save();
    return this.get();
  }

  /** Only the main process calls this, after a native folder dialog. */
  setUnityBuildDir(dir) {
    this.data.unityBuildDir = typeof dir === "string" && path.isAbsolute(dir) ? dir : null;
    this._save();
  }

  /** Only the main process calls this, after a native folder dialog. */
  setImagingModelsDir(dir) {
    this.data.imagingModelsDir = typeof dir === "string" && path.isAbsolute(dir) ? dir : null;
    this._save();
  }

  /** Back to defaults (keeps nothing). The file is overwritten, not deleted. */
  reset() {
    this.data = mergePrefs(DEFAULT_PREFS, {});
    this._save();
    return this.get();
  }

  _save() {
    fs.mkdirSync(path.dirname(this.file), { recursive: true });
    const tmp = this.file + ".tmp";
    fs.writeFileSync(tmp, JSON.stringify(this.data, null, 2));
    fs.renameSync(tmp, this.file);
  }
}

module.exports = { PrefsStore };
