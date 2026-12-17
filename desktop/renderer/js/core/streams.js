/*
 * The two data streams, kept strictly separate:
 *
 *   EngineStream  - read-only WebSocket client for the Python Engine
 *                   (schema 0.1, ws://127.0.0.1:8765). Never sends anything.
 *   PreviewStream - Browser Preview, generated in this app by
 *                   PreviewSim.PreviewSimulator. Every reading is tagged
 *                   source "browser-preview".
 *
 * Each stream owns its own histories; nothing is ever copied between them,
 * and the app never switches streams by itself.
 * Both live in the main window; the Simulation Lab window receives
 * snapshots over a BroadcastChannel (see bus.js).
 */
(function () {
  "use strict";

  var T = window.Telemetry;
  var KEYS = ["heart_rate", "spo2", "temperature", "resp_rate"];
  var HISTORY_MS = 15 * 60 * 1000;
  var HISTORY_POINTS = 15 * 60 * 10 + 50;
  var STALE_MS = 2000;

  function Emitter() { this._h = {}; }
  Emitter.prototype.on = function (ev, fn) { (this._h[ev] = this._h[ev] || []).push(fn); return this; };
  Emitter.prototype.emit = function (ev, data) { (this._h[ev] || []).slice().forEach(function (fn) { fn(data); }); };

  function makeHistories() {
    var o = {};
    KEYS.forEach(function (k) { o[k] = new T.History(HISTORY_MS, HISTORY_POINTS); });
    return o;
  }

  // ------------------------------------------------------------------------
  function EngineStream(log) {
    Emitter.call(this);
    this.log = log;
    this.url = null;
    this.ws = null;
    this.state = "idle"; // idle | connecting | connected | reconnecting | disconnected
    this.attempt = 0;
    this.timer = null;
    this.generation = 0;
    this.histories = makeHistories();
    this.rate = new T.RateMeter(5000);
    this.seq = new T.SequenceTracker();
    this.latest = {};
    this.lastFrame = null;
    this.lastAt = null;
    this.received = 0;
    this.malformed = 0;
    this.reconnects = 0;
    this.warnings = [];
    this.lastError = null;
  }
  EngineStream.prototype = Object.create(Emitter.prototype);

  EngineStream.prototype.start = function (url) {
    if (this.url === url && (this.state === "connecting" || this.state === "connected")) return;
    this.stop(true);
    this.url = url;
    this._connect();
  };

  /** Close and cancel any reconnect timer. Guarantees a single connection loop. */
  EngineStream.prototype.stop = function (silent) {
    this.generation += 1;
    clearTimeout(this.timer);
    this.timer = null;
    if (this.ws) {
      var ws = this.ws;
      this.ws = null;
      ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null;
      try { ws.close(); } catch (e) { /* ignore */ }
    }
    if (!silent) this._setState("idle");
  };

  EngineStream.prototype._setState = function (s, detail) {
    if (this.state === s && !detail) return;
    this.state = s;
    this.emit("state", { state: s, detail: detail || null });
  };

  EngineStream.prototype._connect = function () {
    var self = this;
    var gen = ++this.generation;
    this._setState(this.attempt === 0 ? "connecting" : "reconnecting");
    var ws;
    try {
      ws = new WebSocket(this.url);
    } catch (e) {
      this.lastError = "Invalid Engine address";
      this._schedule(gen);
      return;
    }
    this.ws = ws;
    ws.onopen = function () {
      if (gen !== self.generation) return;
      self.attempt = 0;
      self.lastError = null;
      self.seq.newConnection();
      self._setState("connected");
      self.log.add("engine", "info", "Connected to the Engine at " + self.url);
    };
    ws.onmessage = function (ev) {
      if (gen !== self.generation) return;
      self._onFrame(ev.data);
    };
    ws.onerror = function () {
      if (gen !== self.generation) return;
      self.lastError = "Connection refused or interrupted";
    };
    ws.onclose = function () {
      if (gen !== self.generation) return;
      var wasConnected = self.state === "connected";
      self.ws = null;
      var t = Date.now();
      KEYS.forEach(function (k) { self.histories[k].addBreak(t); });
      if (wasConnected) self.log.add("engine", "warn", "Engine connection closed; reconnecting");
      self._schedule(gen);
    };
  };

  EngineStream.prototype._schedule = function (gen) {
    var self = this;
    if (gen !== this.generation) return;
    var delay = T.reconnectDelayMs(this.attempt);
    this.attempt += 1;
    if (this.attempt > 1) this.reconnects += 1;
    this._setState(this.attempt > 3 ? "disconnected" : "reconnecting");
    clearTimeout(this.timer);
    this.timer = setTimeout(function () {
      if (gen === self.generation) self._connect();
    }, delay);
  };

  EngineStream.prototype._onFrame = function (text) {
    var f = T.parseFrame(text);
    if (f.kind !== "telemetry") {
      if (f.kind === "malformed") {
        this.malformed += 1;
        if (this.malformed <= 3 || this.malformed % 100 === 0) this.log.add("engine", "warn", "Malformed Engine message ignored (" + f.reason + ")");
      }
      return;
    }
    var now = Date.now();
    this.received += 1;
    this.rate.record(now);
    this.lastAt = now;
    this.lastFrame = f;
    var s = this.seq.observe(f.sequence);
    if (s === "gap") this.log.add("engine", "warn", "Sequence gap: messages skipped before #" + f.sequence);
    if (s === "reset") this.log.add("engine", "info", "Sequence restarted at #" + f.sequence + " (Engine restart?)");
    if (f.warnings.length) this.warnings = f.warnings.slice(0, 5);
    var self = this;
    KEYS.forEach(function (k) {
      var m = f.measurements[k];
      if (m && m.ok) {
        self.latest[k] = { value: m.value, unit: m.unit, source: m.source, quality: m.quality, unitMismatch: !!m.unitMismatch, at: now };
        self.histories[k].push(now, m.value);
      } else {
        self.histories[k].push(now, null);
      }
    });
    this.emit("frame", f);
  };

  EngineStream.prototype.snapshot = function (now) {
    var stale = this.state === "connected" && this.lastAt !== null && now - this.lastAt > STALE_MS;
    return {
      kind: "engine",
      state: stale ? "stale" : this.state,
      url: this.url,
      rate: this.rate.rate(now),
      sequence: this.lastFrame ? this.lastFrame.sequence : null,
      timestampUtc: this.lastFrame ? this.lastFrame.timestampUtc : null,
      schema: this.lastFrame ? this.lastFrame.schemaVersion : null,
      lastAt: this.lastAt,
      ageMs: this.lastAt === null ? null : now - this.lastAt,
      received: this.received,
      malformed: this.malformed,
      gaps: this.seq.gaps,
      missing: this.seq.missing,
      resets: this.seq.resets,
      reconnects: this.reconnects,
      latest: this.latest,
      warnings: this.warnings,
      lastError: this.lastError,
    };
  };

  /** Time base of this stream for charts (ms). */
  EngineStream.prototype.now = function () { return Date.now(); };

  // ------------------------------------------------------------------------
  var SPEEDS = [1, 5, 10, 30];

  function PreviewStream(log) {
    Emitter.call(this);
    this.log = log;
    this.scenario = "normal";
    this.speed = 1;
    this.state = "stopped"; // stopped | running | paused
    this.sim = new PreviewSim.PreviewSimulator({ scenario: this.scenario });
    this.histories = makeHistories();
    this.latest = {};
    this.timer = null;
    this.samples = 0;
  }
  PreviewStream.prototype = Object.create(Emitter.prototype);
  PreviewStream.SPEEDS = SPEEDS;

  PreviewStream.prototype._clearData = function () {
    var self = this;
    KEYS.forEach(function (k) { self.histories[k].clear(); });
    this.latest = {};
    this.samples = 0;
  };

  PreviewStream.prototype._tick = function () {
    // One wall-clock tick = 0.1 s x speed of preview time.
    for (var i = 0; i < this.speed; i += 1) {
      this.sim.step();
      this.samples += 1;
      var t = Math.round(this.sim.elapsed * 1000);
      var r = this.sim.readings();
      var self = this;
      KEYS.forEach(function (k) {
        self.latest[k] = { value: r[k].value, unit: r[k].unit, source: r[k].source, quality: r[k].quality, at: Date.now() };
        self.histories[k].push(t, r[k].value);
      });
    }
    this.emit("frame", null);
  };

  PreviewStream.prototype.command = function (action, value) {
    var self = this;
    switch (action) {
      case "start":
        if (this.state === "running") return false;
        if (this.state === "stopped") {
          this.sim = new PreviewSim.PreviewSimulator({ scenario: this.scenario });
          this._clearData();
        }
        this.state = "running";
        clearInterval(this.timer);
        this.timer = setInterval(function () { self._tick(); }, 100);
        this.log.add("preview", "info", "Browser Preview " + (this.samples ? "resumed" : "started") + " (" + this.scenario + ", ×" + this.speed + ")");
        break;
      case "pause":
        if (this.state !== "running") return false;
        clearInterval(this.timer);
        this.state = "paused";
        this.log.add("preview", "info", "Browser Preview paused at " + this.sim.elapsed.toFixed(1) + " s");
        break;
      case "stop":
        if (this.state === "stopped") return false;
        clearInterval(this.timer);
        this.state = "stopped";
        this.log.add("preview", "info", "Browser Preview stopped (data kept until Reset or Start)");
        break;
      case "reset":
        clearInterval(this.timer);
        this.state = "stopped";
        this.sim = new PreviewSim.PreviewSimulator({ scenario: this.scenario });
        this._clearData();
        this.log.add("preview", "info", "Browser Preview reset");
        break;
      case "scenario":
        if (PreviewSim.SCENARIOS.indexOf(value) === -1 || value === this.scenario) return false;
        this.scenario = value;
        clearInterval(this.timer);
        this.state = "stopped";
        this.sim = new PreviewSim.PreviewSimulator({ scenario: value });
        this._clearData();
        this.log.add("preview", "info", "Browser Preview scenario set to " + value + " (preview reset)");
        break;
      case "speed":
        if (SPEEDS.indexOf(value) === -1) return false;
        this.speed = value;
        break;
      default:
        return false;
    }
    this.emit("state", this.state);
    return true;
  };

  PreviewStream.prototype.snapshot = function () {
    return {
      kind: "preview",
      state: this.state,
      scenario: this.scenario,
      speed: this.speed,
      elapsed: this.sim.elapsed,
      samples: this.samples,
      latest: this.latest,
      transitionSeconds: PreviewSim.TRANSITION_SECONDS,
    };
  };

  PreviewStream.prototype.now = function () { return Math.round(this.sim.elapsed * 1000); };

  // ------------------------------------------------------------------------
  function EventLog(max) {
    Emitter.call(this);
    this.max = max || 400;
    this.items = [];
  }
  EventLog.prototype = Object.create(Emitter.prototype);
  EventLog.prototype.add = function (category, level, message) {
    var item = { t: Date.now(), category: category, level: level, message: String(message).slice(0, 300) };
    this.items.push(item);
    if (this.items.length > this.max) this.items.splice(0, this.items.length - this.max);
    this.emit("add", item);
    return item;
  };

  window.Streams = { KEYS: KEYS, STALE_MS: STALE_MS, EngineStream: EngineStream, PreviewStream: PreviewStream, EventLog: EventLog, Emitter: Emitter };
})();
