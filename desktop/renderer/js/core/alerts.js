/*
 * Explainable, deterministic rule alerts (engineering demonstration).
 *
 * Every alert carries everything needed to understand it: the measurement,
 * the previous and current value, the change, the time window, the exact
 * rule and a plain-language explanation. Rules run in code; the language
 * model is never involved.
 *
 * These thresholds are tuned to the SYNTHETIC scenario ranges of the Engine
 * and Browser Preview (e.g. heart rate 72-92 bpm). They are NOT clinical
 * thresholds, are not validated and must not be used to monitor people.
 * NEWS2 is not computed: the streams carry no consciousness (ACVPU), no
 * air/oxygen flag and no blood pressure (see analysis/features_v2.py).
 */
(function (root) {
  "use strict";

  var RULES = [
    { id: "hr_rise", key: "heart_rate", label: "Heart rate", unit: "bpm", kind: "rise", amount: 6, windowS: 60,
      rule: "Heart rate rose by 6 bpm or more within 60 s" },
    { id: "spo2_low", key: "spo2", label: "SpO₂", unit: "%", kind: "below", amount: 96, windowS: 30,
      rule: "SpO₂ below 96 % for the last 30 s" },
    { id: "rr_rise", key: "resp_rate", label: "Respiratory rate", unit: "breaths/min", kind: "rise", amount: 2, windowS: 120,
      rule: "Respiratory rate rose by 2 breaths/min or more within 120 s" },
    { id: "temp_drop", key: "temperature", label: "Temperature", unit: "°C", kind: "fall", amount: 0.2, windowS: 120,
      rule: "Temperature fell by 0.2 °C or more within 120 s" },
  ];

  function within(points, tNow, windowS) {
    var t0 = tNow - windowS * 1000;
    return points.filter(function (p) { return p.t >= t0 && p.t <= tNow && p.v !== null && isFinite(p.v); });
  }
  function median(a) { var s = a.slice().sort(function (x, y) { return x - y; }), m = Math.floor(s.length / 2); return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }

  /**
   * points: {heart_rate:[{t(ms),v}], ...} on one time base; tNow: ms on that base.
   * Uses medians of the first and last fifth of the window so a single noisy
   * sample cannot trigger an alert.
   */
  function evaluate(points, tNow) {
    var out = [];
    RULES.forEach(function (r) {
      var w = within(points[r.key] || [], tNow, r.windowS);
      if (w.length < 5) return;
      var span = (w[w.length - 1].t - w[0].t) / 1000;
      if (span < r.windowS * 0.8) return; // not enough history yet
      var k = Math.max(1, Math.floor(w.length / 5));
      var prev = median(w.slice(0, k).map(function (p) { return p.v; }));
      var cur = median(w.slice(-k).map(function (p) { return p.v; }));
      var change = cur - prev, fired = false;
      if (r.kind === "rise") fired = change >= r.amount;
      else if (r.kind === "fall") fired = -change >= r.amount;
      else if (r.kind === "below") fired = w.every(function (p) { return p.v < r.amount; });
      if (!fired) return;
      var dec = r.key === "temperature" ? 1 : 0;
      out.push({
        id: r.id, measurement: r.label, unit: r.unit, rule: r.rule, windowS: r.windowS,
        previous: +prev.toFixed(dec), current: +cur.toFixed(dec), change: +change.toFixed(dec),
        explanation: r.kind === "below"
          ? r.label + " stayed below " + r.amount + " " + r.unit + " for " + r.windowS + " s (now " + cur.toFixed(dec) + " " + r.unit + ")."
          : r.label + " went from " + prev.toFixed(dec) + " to " + cur.toFixed(dec) + " " + r.unit + " (" + (change > 0 ? "+" : "") + change.toFixed(dec) + ") over the last " + r.windowS + " s.",
      });
    });
    return out;
  }

  var api = { RULES: RULES, evaluate: evaluate, DISCLAIMER: "Demonstration rules tuned to synthetic data; not clinical thresholds, not validated, not an alarm system." };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Alerts = api;
})(typeof window !== "undefined" ? window : globalThis);
