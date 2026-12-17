/* Shared page vocabulary: measurement metadata, status wording, readouts. */
(function () {
  "use strict";
  var h = DOM.h;

  var MEAS = [
    { key: "heart_rate", label: "Heart rate", short: "HR", icon: "heart-pulse", series: 0, cssVar: "--series-hr", decimals: 0, minSpan: 10, unit: "bpm" },
    { key: "spo2", label: "SpO₂", short: "SpO₂", icon: "droplet", series: 1, cssVar: "--series-spo2", decimals: 0, minSpan: 4, unit: "%" },
    { key: "temperature", label: "Temperature", short: "Temp", icon: "thermometer", series: 2, cssVar: "--series-temp", decimals: 1, minSpan: 1, unit: "°C" },
    { key: "resp_rate", label: "Respiratory rate", short: "RR", icon: "wind", series: 3, cssVar: "--series-rr", decimals: 0, minSpan: 6, unit: "breaths/min" },
  ];

  var STREAM = {
    engine: { name: "Engine Live", tag: "engine", icon: "radio", source: "Python Engine · synthetic" },
    preview: { name: "Browser Preview", tag: "preview", icon: "flask-conical", source: "Generated in this app · synthetic" },
  };

  function engineStatus(snap) {
    switch (snap.state) {
      case "connected": return ["ok", "Connected", snap.rate ? snap.rate.toFixed(1) + " msg/s" : "waiting for data"];
      case "stale": return ["warn", "Stale", "no data for " + Telemetry.formatAge(snap.ageMs)];
      case "connecting": return ["busy", "Connecting", null];
      case "reconnecting": return ["warn", "Reconnecting", null];
      case "disconnected": return ["err", "Not connected", "Engine not reachable"];
      default: return ["idle", "Idle", null];
    }
  }
  function previewStatus(snap) {
    switch (snap.state) {
      case "running": return ["ok", "Running", snap.scenario + " · ×" + snap.speed];
      case "paused": return ["warn", "Paused", snap.elapsed.toFixed(0) + " s"];
      default: return ["idle", "Stopped", snap.samples ? "data kept" : null];
    }
  }
  function aiStatus(ai) {
    switch (ai.state) {
      case "ready": return ["ok", "Ready", null];
      case "loading": return ["warn", "Loading model", null];
      case "connecting": return ["busy", "Checking", null];
      case "analysing": return ["busy", "Analysing", null];
      case "completed": return ["ok", "Completed", null];
      case "failed": return ["err", "Failed", null];
      case "not-configured": return ["idle", "Not configured", null];
      default: return ["idle", "Offline", null];
    }
  }

  function seriesColour(m) {
    return Theme.css(m.cssVar) || "#888";
  }

  /** A readout (name, value, unit, meta) with an optional sparkline. */
  function Readout(m, opts) {
    opts = opts || {};
    this.m = m;
    this.valueEl = h("b", { class: "num", text: "—" });
    this.unitEl = h("span", { class: "unit", text: m.unit });
    this.metaEl = h("div", { class: "meta" });
    this.el = h("div", { class: "readout" + (opts.large ? " large" : ""), style: { "--series-color": "var(" + m.cssVar + ")" } }, [
      h("div", { class: "name" }, [DOM.icon(m.icon, "sm"), h("span", { class: "clip", text: m.label })]),
      h("div", { class: "value" }, [this.valueEl, this.unitEl]),
      this.metaEl,
    ]);
    if (opts.spark) {
      var sp = h("div", { class: "spark" });
      this.el.appendChild(sp);
      this.spark = new Charts.Sparkline(sp);
    }
  }
  Readout.prototype.update = function (latest, stale, metaParts) {
    var v = latest && typeof latest.value === "number" ? latest.value.toFixed(this.m.decimals) : "—";
    DOM.setText(this.valueEl, v);
    DOM.setText(this.unitEl, latest && latest.unit ? Telemetry.unitLabel(latest.unit) : this.m.unit);
    this.el.classList.toggle("stale", !!stale || !latest);
    if (metaParts) {
      var text = metaParts.filter(Boolean).join("  ·  ");
      DOM.setText(this.metaEl, text);
    }
  };

  window.Pages = {};
  window.Common = { MEAS: MEAS, STREAM: STREAM, engineStatus: engineStatus, previewStatus: previewStatus, aiStatus: aiStatus, Readout: Readout, seriesColour: seriesColour };
})();
