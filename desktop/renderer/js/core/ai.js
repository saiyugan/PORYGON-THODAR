/*
 * Nemotron controller for the desktop app.
 *
 * Reuses the dashboard's AIInsights logic unchanged (bounded summary,
 * JSON-schema request, reply validation, numerical consistency check,
 * synthetic-data notice). Only the transport differs: requests go through
 * the preload bridge to the main process, which talks to the loopback
 * llama-server. The renderer itself has no http:// network access.
 *
 * States: not-configured | offline | connecting | loading | ready |
 *         analysing | completed | failed
 * The controller lives in the main window, so analysis keeps running when
 * the user navigates to other pages.
 */
(function () {
  "use strict";
  var AI = window.AIInsights;
  var WINDOW_MS = 60 * 1000;
  var TIMEOUT_MS = 180 * 1000;

  /** fetch()-compatible shim over the IPC bridge (supports AbortSignal). */
  function ipcFetch(url, opts) {
    opts = opts || {};
    var path = new URL(url).pathname;
    var id = "r" + Math.random().toString(36).slice(2, 12);
    if ((opts.method || "GET") === "POST") ipcFetch.lastPostId = id;
    return new Promise(function (resolve, reject) {
      var aborted = false;
      if (opts.signal) {
        if (opts.signal.aborted) return reject(new DOMException("aborted", "AbortError"));
        opts.signal.addEventListener("abort", function () {
          aborted = true;
          window.khacks.nemotron.cancel(id);
          reject(new DOMException("aborted", "AbortError"));
        });
      }
      window.khacks.nemotron.request({
        id: id, path: path, method: opts.method || "GET", body: opts.body || null, timeoutMs: TIMEOUT_MS + 5000,
      }).then(function (r) {
        if (aborted) return;
        if (r.status === 0) {
          if (r.aborted) return reject(new DOMException("aborted", "AbortError"));
          return reject(new TypeError(r.error || "Failed to fetch"));
        }
        resolve({
          ok: r.ok, status: r.status,
          json: function () { return new Promise(function (res, rej) { try { res(JSON.parse(r.text)); } catch (e) { rej(e); } }); },
        });
      }, reject);
    });
  }

  function AIController(app) {
    Streams.Emitter.call(this);
    this.app = app;
    this.state = "connecting";
    this.detail = null;
    this.result = null;
    this.summary = null;
    this.warnings = [];
    this.startedAt = null;
    this.finishedAt = null;
    this.streamKind = "engine";
    this.controller = null;
    this.lastCheck = null;
  }
  AIController.prototype = Object.create(Streams.Emitter.prototype);

  AIController.prototype._set = function (state, detail) {
    this.state = state;
    this.detail = detail || null;
    this.emit("change", this);
  };

  AIController.prototype.baseUrl = function () {
    var p = this.app.prefs;
    return p && p.endpoints ? p.endpoints.nemotron : null;
  };

  AIController.prototype.check = function () {
    var self = this;
    if (this.state === "analysing") return Promise.resolve();
    var base = this.baseUrl();
    if (!base) { this._set("not-configured", "No Nemotron address is set (Settings \u2192 Connections)."); return Promise.resolve(); }
    this._set("connecting");
    return AI.checkHealth(ipcFetch, base, "app:", 4000).then(function (h) {
      self.lastCheck = Date.now();
      if (self.state === "analysing") return;
      if (h.state === "ready") self._set("ready", "Model loaded at " + base);
      else if (h.state === "loading") self._set("loading", "Server is up; the model is still loading.");
      else self._set("offline", "Nemotron is not running at " + base + " (" + (h.detail || "no answer") + "). Start C:\\AI\\Start_Nemotron.bat \u2014 the rest of the app works without it.");
      self.app.log.add("ai", h.state === "ready" ? "info" : "warn", "Nemotron check: " + h.state);
    });
  };

  AIController.prototype.analyse = function (streamKind) {
    var self = this;
    if (this.state === "analysing") return Promise.resolve();
    var stream = streamKind === "preview" ? this.app.preview : this.app.engine;
    var now = stream.now();
    var histories = {};
    Streams.KEYS.forEach(function (k) { histories[k] = stream.histories[k].points; });
    var context = streamKind === "preview"
      ? { scenario: stream.scenario, speed: stream.speed, preview_seconds: Math.round(stream.sim.elapsed) }
      : { first_sequence: null, last_sequence: stream.lastFrame ? stream.lastFrame.sequence : null };
    var summary = AI.buildSummary({
      streamLabel: streamKind === "preview" ? "Browser Simulation Preview (synthetic)" : "Engine Live (synthetic Engine telemetry)",
      histories: histories, latest: stream.latest, now: now, windowMs: WINDOW_MS, context: context,
    });
    this.streamKind = streamKind;
    if (!summary) {
      this._set("failed", "No " + (streamKind === "preview" ? "Browser Preview" : "Engine Live") + " data in the last 60 s to analyse.");
      return Promise.resolve();
    }
    this.summary = summary;
    this.result = null;
    this.warnings = [];
    this.startedAt = Date.now();
    this.finishedAt = null;
    this.cancelled = false;
    this._set("analysing");
    this.app.log.add("ai", "info", "Analysis started on " + summary.data_stream);
    return AI.analyse(ipcFetch, this.baseUrl(), "app:", summary, TIMEOUT_MS).then(function (res) {
      self.finishedAt = Date.now();
      if (self.cancelled) {
        self._set("failed", "Cancelled. No result was kept.");
        self.app.log.add("ai", "info", "Analysis cancelled by the user");
        return;
      }
      if (!res.ok) {
        self.result = null;
        self._set("failed", res.error);
        self.app.log.add("ai", "warn", "Analysis failed: " + res.error);
        return;
      }
      self.result = res;
      self.warnings = AI.checkConsistency([res.summary].concat(res.observations), summary);
      self._set("completed");
      self.app.log.add("ai", self.warnings.length ? "warn" : "info",
        "Analysis completed in " + res.seconds.toFixed(1) + " s" + (self.warnings.length ? " with " + self.warnings.length + " wording warning(s)" : ""));
    });
  };

  /**
   * Cancel the running analysis: the main-process proxy drops the HTTP
   * request (llama-server may still finish generating in the background,
   * but its reply is discarded).
   */
  AIController.prototype.cancel = function () {
    if (this.state !== "analysing") return;
    this.cancelled = true;
    if (ipcFetch.lastPostId) window.khacks.nemotron.cancel(ipcFetch.lastPostId);
  };

  window.AIController = AIController;
  window.ipcFetch = ipcFetch;
})();
