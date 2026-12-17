/*
 * K! Hacks Dashboard v0.2 - Browser Simulation Preview (no browser APIs here).
 *
 * A JavaScript port of the *behaviour* of engine/simulator.py (Engine v0.3):
 * the same demonstration profiles, bounds, step caps, mean reversion, the
 * same three scenarios and the same 120-second smoothstep transition.
 *
 * It is NOT the Engine:
 *   - it runs entirely in the browser and needs no Engine;
 *   - it uses a different random number generator, so its numbers are never
 *     identical to the Engine's, only statistically alike;
 *   - its samples have no WebSocket sequence numbers or Engine timestamps;
 *   - every value it produces is tagged source "browser-preview".
 *
 * These are synthetic, illustrative trajectories, not clinical models.
 */
(function (root) {
  "use strict";

  var REFERENCE_DT = 0.1;              // seconds per step, as in simulator.py
  var TRANSITION_SECONDS = 120.0;      // DEFAULT_TRANSITION_SECONDS in simulator.py
  var SCENARIOS = ["normal", "deteriorating", "recovering"];
  var SOURCE_LABEL = "browser-preview";

  // Copied from engine/simulator.py PROFILES (Engine v0.3). Demonstration values only.
  var PROFILES = [
    { name: "heart_rate", unit: "bpm", baseline: 82, minimum: 72, maximum: 92, precision: 0,
      meanReversion: 0.02, noiseStddev: 0.22, maximumStep: 0.65 },
    { name: "spo2", unit: "%", baseline: 97, minimum: 95, maximum: 99, precision: 0,
      meanReversion: 0.01, noiseStddev: 0.06, maximumStep: 0.22 },
    { name: "temperature", unit: "degC", baseline: 36.4, minimum: 36.0, maximum: 36.8, precision: 1,
      meanReversion: 0.005, noiseStddev: 0.006, maximumStep: 0.018 },
    { name: "resp_rate", unit: "breaths/min", baseline: 16, minimum: 12, maximum: 20, precision: 0,
      meanReversion: 0.01, noiseStddev: 0.09, maximumStep: 0.18 },
  ];

  // DETERIORATING_TARGETS in simulator.py.
  var DETERIORATING_TARGETS = { heart_rate: 90.0, spo2: 95.5, temperature: 36.1, resp_rate: 19.0 };

  function smoothstep(progress) {
    var p = Math.min(1, Math.max(0, progress));
    return p * p * (3 - 2 * p);
  }

  /** Round half to even, like Python's round(), to `digits` decimal places. */
  function roundHalfEven(value, digits) {
    var factor = Math.pow(10, digits);
    var scaled = value * factor;
    var floor = Math.floor(scaled);
    var diff = scaled - floor;
    var result;
    if (Math.abs(diff - 0.5) < 1e-9) {
      result = (floor % 2 === 0) ? floor : floor + 1;
    } else {
      result = Math.round(scaled);
    }
    return result / factor;
  }

  /** Small seedable PRNG (mulberry32) so tests are reproducible. */
  function makeRng(seed) {
    var state = (seed >>> 0) || 0x9e3779b9;
    return function () {
      state = (state + 0x6d2b79f5) >>> 0;
      var t = state;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /** Standard normal sample (Box-Muller) from a uniform generator. */
  function gaussian(uniform) {
    var u = 0;
    while (u === 0) { u = uniform(); }
    var v = uniform();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  }

  function PreviewSimulator(options) {
    options = options || {};
    var scenario = options.scenario || "normal";
    if (SCENARIOS.indexOf(scenario) === -1) {
      throw new Error("Unknown scenario " + JSON.stringify(scenario) + "; choose one of: " + SCENARIOS.join(", "));
    }
    this.dt = REFERENCE_DT;
    this.transitionSeconds = options.transitionSeconds || TRANSITION_SECONDS;
    this.uniform = makeRng(options.seed === undefined ? Date.now() : options.seed);
    this.scenario = scenario;
    this.reset();
  }

  /** Back to the scenario's starting values, preview time 0. */
  PreviewSimulator.prototype.reset = function () {
    var self = this;
    this.elapsed = 0;
    this.start = {};
    this.end = {};
    this.values = {};
    PROFILES.forEach(function (p) {
      var baseline = p.baseline;
      var target = DETERIORATING_TARGETS[p.name];
      if (self.scenario === "deteriorating") {
        self.start[p.name] = baseline;
        self.end[p.name] = target;
      } else if (self.scenario === "recovering") {
        self.start[p.name] = target;
        self.end[p.name] = baseline;
      } else {
        self.start[p.name] = baseline;
        self.end[p.name] = baseline;
      }
      self.values[p.name] = self.start[p.name];
    });
  };

  PreviewSimulator.prototype.centre = function (name) {
    var progress = smoothstep(this.elapsed / this.transitionSeconds);
    return this.start[name] + progress * (this.end[name] - this.start[name]);
  };

  /** Current displayed readings (rounded and bounded like the Engine's). */
  PreviewSimulator.prototype.readings = function () {
    var out = {};
    var self = this;
    PROFILES.forEach(function (p) {
      var rounded = roundHalfEven(self.values[p.name], p.precision);
      out[p.name] = {
        value: Math.min(p.maximum, Math.max(p.minimum, rounded)),
        unit: p.unit,
        source: SOURCE_LABEL,
        quality: "synthetic",
      };
    });
    return out;
  };

  /** Advance preview time by one 0.1 s step. */
  PreviewSimulator.prototype.step = function () {
    this.elapsed += this.dt;
    var self = this;
    PROFILES.forEach(function (p) {
      var current = self.values[p.name];
      var target = self.scenario === "normal" ? p.baseline : self.centre(p.name);
      var pull = Math.min(1, p.meanReversion) * (target - current);
      var noise = gaussian(self.uniform) * p.noiseStddev;
      if (!isFinite(noise)) { noise = 0; }
      var change = Math.min(p.maximumStep, Math.max(-p.maximumStep, pull + noise));
      self.values[p.name] = Math.min(p.maximum, Math.max(p.minimum, current + change));
    });
  };

  var api = {
    SCENARIOS: SCENARIOS,
    PROFILES: PROFILES,
    DETERIORATING_TARGETS: DETERIORATING_TARGETS,
    TRANSITION_SECONDS: TRANSITION_SECONDS,
    STEP_SECONDS: REFERENCE_DT,
    SOURCE_LABEL: SOURCE_LABEL,
    smoothstep: smoothstep,
    roundHalfEven: roundHalfEven,
    makeRng: makeRng,
    PreviewSimulator: PreviewSimulator,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.PreviewSim = api;
  }
})(this);
