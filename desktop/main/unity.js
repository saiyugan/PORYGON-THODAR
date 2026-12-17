"use strict";
/**
 * Unity Simulation launcher (main process).
 *
 * Design (see docs/desktop_app_architecture.md, "Unity window"):
 *   - The Unity simulation is a SEPARATE native Windows executable built
 *     from unity/ (Unity "Windows, Mac, Linux" platform, Windows x86_64).
 *   - Expected build layout in the chosen folder:
 *         KHacksUnity.exe
 *         UnityPlayer.dll
 *         KHacksUnity_Data\
 *   - The app never embeds Unity in its own window; it starts the exe as a
 *     child process with FIXED arguments (no shell, no user-provided
 *     arguments) and tracks only that process.
 *   - The Unity build reads --khacks-engine <ws url> and connects to the
 *     Engine itself (read-only, same schema 0.1 as the dashboard).
 * There is no Unity build yet; this module reports that honestly.
 */
const fs = require("node:fs");
const { spawn } = require("node:child_process");
const { inspectUnityBuild, unityLaunchArgs } = require("./validate");

class UnityLauncher {
  constructor({ spawnImpl, fsApi, onChange } = {}) {
    this.spawn = spawnImpl || spawn;
    this.fs = fsApi || fs;
    this.onChange = onChange || (() => {});
    this.child = null;
    this.state = { process: "idle", pid: null, startedAt: null, exitCode: null, error: null };
  }

  status(dir) {
    return { build: inspectUnityBuild(dir, this.fs), process: { ...this.state } };
  }

  _set(patch) {
    this.state = { ...this.state, ...patch };
    this.onChange({ ...this.state });
  }

  launch(dir, engineUrl) {
    if (this.child) return { ok: false, error: "The Unity simulation is already running." };
    const build = inspectUnityBuild(dir, this.fs);
    if (build.state !== "available") return { ok: false, error: build.reason };
    let child;
    try {
      child = this.spawn(build.exe, unityLaunchArgs(engineUrl), {
        cwd: dir, shell: false, windowsHide: false, detached: false, stdio: "ignore",
      });
    } catch (e) {
      this._set({ process: "failed", error: `Could not start the Unity build (${(e && e.code) || "error"}).` });
      return { ok: false, error: this.state.error };
    }
    this.child = child;
    this._set({ process: "running", pid: child.pid || null, startedAt: Date.now(), exitCode: null, error: null });
    child.on("error", (e) => {
      this.child = null;
      this._set({ process: "failed", pid: null, error: `The Unity build failed to start (${(e && e.code) || "error"}).` });
    });
    child.on("exit", (code) => {
      this.child = null;
      this._set({ process: code === 0 ? "exited" : "crashed", pid: null, exitCode: code, error: code === 0 ? null : `The Unity build exited with code ${code}.` });
    });
    return { ok: true, pid: child.pid || null };
  }

  /** Stop only the process this launcher started. */
  stop() {
    if (!this.child) return { ok: false, error: "The Unity simulation is not running." };
    try {
      this.child.kill();
      return { ok: true };
    } catch {
      return { ok: false, error: "Could not stop the Unity process." };
    }
  }
}

module.exports = { UnityLauncher };
