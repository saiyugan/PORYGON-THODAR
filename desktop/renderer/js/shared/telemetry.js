/*
 * K! Hacks Dashboard v0.1 - telemetry logic (no browser APIs in this file).
 *
 * This file checks incoming Engine messages, keeps a bounded history for the
 * graphs, and works out the message rate. It has no DOM code, so the same file
 * runs in the browser (as window.Telemetry) and in Node for the unit tests.
 *
 * The message format it expects is the Engine's schema 0.1, as built by
 * build_message() and measurement() in engine/server.py:
 *
 *   {
 *     "message_type": "telemetry",
 *     "schema_version": "0.1",
 *     "sequence": 1,                              (integer, starts at 1)
 *     "timestamp_utc": "2026-12-10T01:02:03.456Z",
 *     "elapsed_seconds": 0.1,
 *     "measurements": {
 *       "heart_rate":  {"value": 82,   "unit": "bpm",         "source": "simulated", "quality": "valid"},
 *       "spo2":        {"value": 97,   "unit": "%",           "source": "simulated", "quality": "valid"},
 *       "temperature": {"value": 36.4, "unit": "degC",        "source": "simulated", "quality": "valid"},
 *       "resp_rate":   {"value": 16,   "unit": "breaths/min", "source": "simulated", "quality": "valid"}
 *     }
 *   }
 *
 * Nothing here applies clinical thresholds. Values are shown as received.
 */
(function (root) {
  "use strict";

  var EXPECTED_SCHEMA_VERSION = "0.1";

  // Display information for the four schema 0.1 measurements. "expectedUnit" is
  // only used to flag a surprise; the dashboard always shows the unit it receives.
  var MEASUREMENTS = [
    { key: "heart_rate", label: "Heart rate", expectedUnit: "bpm", decimals: 0, minSpan: 10 },
    { key: "spo2", label: "SpO₂", expectedUnit: "%", decimals: 0, minSpan: 4 },
    { key: "temperature", label: "Temperature", expectedUnit: "degC", decimals: 1, minSpan: 1 },
    { key: "resp_rate", label: "Respiratory rate", expectedUnit: "breaths/min", decimals: 0, minSpan: 6 },
  ];

  var UNIT_LABELS = { degC: "°C" };

  function isPlainObject(value) {
    return value !== null && typeof value === "object" && !Array.isArray(value);
  }

  function isFiniteNumber(value) {
    return typeof value === "number" && isFinite(value);
  }

  function isNonEmptyString(value) {
    return typeof value === "string" && value.length > 0;
  }

  /**
   * Check one measurement object. Returns {ok, value, unit, source, quality,
   * unitMismatch, problem}. A bad measurement never throws; it comes back with
   * ok=false and a short "problem" text for the card.
   */
  function parseMeasurement(raw, expectedUnit) {
    if (raw === undefined) {
      return { ok: false, problem: "missing" };
    }
    if (!isPlainObject(raw)) {
      return { ok: false, problem: "not an object" };
    }
    if (!isFiniteNumber(raw.value)) {
      return { ok: false, problem: "value is not a number" };
    }
    if (!isNonEmptyString(raw.unit)) {
      return { ok: false, problem: "unit missing" };
    }
    return {
      ok: true,
      value: raw.value,
      unit: raw.unit,
      source: isNonEmptyString(raw.source) ? raw.source : null,
      quality: isNonEmptyString(raw.quality) ? raw.quality : null,
      unitMismatch: raw.unit !== expectedUnit,
      problem: null,
    };
  }

  /**
   * Parse one WebSocket text frame.
   *
   * Returns one of:
   *   {kind: "malformed", reason}   - not JSON, or JSON that is not an object
   *   {kind: "ignored", reason}     - valid JSON object but not a telemetry message
   *   {kind: "telemetry", ...}      - a telemetry message; individual
   *                                   measurements may still be invalid
   */
  function parseFrame(text) {
    if (typeof text !== "string") {
      return { kind: "malformed", reason: "binary or non-text frame" };
    }
    var data;
    try {
      data = JSON.parse(text);
    } catch (error) {
      return { kind: "malformed", reason: "not valid JSON" };
    }
    if (!isPlainObject(data)) {
      return { kind: "malformed", reason: "JSON is not an object" };
    }
    if (data.message_type !== "telemetry") {
      return { kind: "ignored", reason: "message_type is not \"telemetry\"" };
    }

    var warnings = [];
    var schemaVersion = typeof data.schema_version === "string" ? data.schema_version : null;
    if (schemaVersion !== EXPECTED_SCHEMA_VERSION) {
      warnings.push("unexpected schema_version " + JSON.stringify(data.schema_version));
    }

    var sequence = null;
    if (typeof data.sequence === "number" && Math.floor(data.sequence) === data.sequence && data.sequence >= 0) {
      sequence = data.sequence;
    } else {
      warnings.push("sequence missing or not a whole number");
    }

    var timestampUtc = null;
    if (isNonEmptyString(data.timestamp_utc) && !isNaN(Date.parse(data.timestamp_utc))) {
      timestampUtc = data.timestamp_utc;
    } else {
      warnings.push("timestamp_utc missing or unreadable");
    }

    var elapsedSeconds = isFiniteNumber(data.elapsed_seconds) ? data.elapsed_seconds : null;

    var rawMeasurements = isPlainObject(data.measurements) ? data.measurements : null;
    if (rawMeasurements === null) {
      warnings.push("measurements missing");
    }

    var measurements = {};
    var validCount = 0;
    MEASUREMENTS.forEach(function (spec) {
      var parsed = rawMeasurements === null
        ? { ok: false, problem: "missing" }
        : parseMeasurement(rawMeasurements[spec.key], spec.expectedUnit);
      measurements[spec.key] = parsed;
      if (parsed.ok) {
        validCount += 1;
      }
    });

    return {
      kind: "telemetry",
      schemaVersion: schemaVersion,
      sequence: sequence,
      timestampUtc: timestampUtc,
      elapsedSeconds: elapsedSeconds,
      measurements: measurements,
      validCount: validCount,
      warnings: warnings,
    };
  }

  /**
   * Bounded time-series history for one measurement.
   * Points are {t, v}; t is the dashboard's receive time in milliseconds.
   * A {t, v: null} point marks a break, so the graph does not draw a line
   * across a disconnection or an Engine restart.
   */
  function History(windowMs, maxPoints) {
    this.windowMs = windowMs;
    this.maxPoints = maxPoints;
    this.points = [];
  }

  History.prototype.push = function (t, v) {
    this.points.push({ t: t, v: v });
    this.prune(t);
  };

  History.prototype.addBreak = function (t) {
    var last = this.points[this.points.length - 1];
    if (last && last.v !== null) {
      this.points.push({ t: t, v: null });
    }
  };

  History.prototype.prune = function (now) {
    var cutoff = now - this.windowMs;
    var drop = 0;
    while (drop < this.points.length && this.points[drop].t < cutoff) {
      drop += 1;
    }
    var excess = this.points.length - drop - this.maxPoints;
    if (excess > 0) {
      drop += excess;
    }
    if (drop > 0) {
      this.points.splice(0, drop);
    }
  };

  History.prototype.clear = function () {
    this.points = [];
  };

  /** Counts messages received in a trailing window to estimate messages/second. */
  function RateMeter(windowMs) {
    this.windowMs = windowMs;
    this.times = [];
  }

  RateMeter.prototype.record = function (t) {
    this.times.push(t);
    this.prune(t);
  };

  RateMeter.prototype.prune = function (now) {
    var cutoff = now - this.windowMs;
    var drop = 0;
    while (drop < this.times.length && this.times[drop] < cutoff) {
      drop += 1;
    }
    if (drop > 0) {
      this.times.splice(0, drop);
    }
  };

  /**
   * Messages per second over the window, or null when there is not enough data
   * yet to give a meaningful number (fewer than 2 messages or under 1 second).
   */
  RateMeter.prototype.rate = function (now) {
    this.prune(now);
    if (this.times.length < 2) {
      return null;
    }
    var span = this.times[this.times.length - 1] - this.times[0];
    if (span < 1000) {
      return null;
    }
    return (this.times.length - 1) / (span / 1000);
  };

  RateMeter.prototype.clear = function () {
    this.times = [];
  };

  /**
   * Follows the sequence numbers of a connection.
   * Returns "first", "next", "gap" (numbers skipped), or "reset" (the number went
   * down or repeated, as it does when the Engine restarts).
   */
  function SequenceTracker() {
    this.last = null;
    this.gaps = 0;
    this.missing = 0;
    this.resets = 0;
  }

  SequenceTracker.prototype.observe = function (sequence) {
    if (sequence === null) {
      return "unknown";
    }
    var previous = this.last;
    this.last = sequence;
    if (previous === null) {
      return "first";
    }
    if (sequence === previous + 1) {
      return "next";
    }
    if (sequence > previous + 1) {
      this.gaps += 1;
      this.missing += sequence - previous - 1;
      return "gap";
    }
    this.resets += 1;
    return "reset";
  };

  /** Starts a new connection: the next sequence number is treated as the first. */
  SequenceTracker.prototype.newConnection = function () {
    this.last = null;
  };

  function unitLabel(unit) {
    return Object.prototype.hasOwnProperty.call(UNIT_LABELS, unit) ? UNIT_LABELS[unit] : unit;
  }

  function formatValue(value, decimals) {
    if (!isFiniteNumber(value)) {
      return "—";
    }
    return value.toFixed(decimals);
  }

  /** "0.4 s", "12 s", "3 min 05 s" */
  function formatAge(ms) {
    if (!isFiniteNumber(ms) || ms < 0) {
      return "—";
    }
    var seconds = ms / 1000;
    if (seconds < 10) {
      return seconds.toFixed(1) + " s";
    }
    if (seconds < 60) {
      return Math.floor(seconds) + " s";
    }
    var minutes = Math.floor(seconds / 60);
    var rest = Math.floor(seconds % 60);
    return minutes + " min " + (rest < 10 ? "0" : "") + rest + " s";
  }

  /** Next reconnection delay: 0.5 s, 1 s, 2 s, 4 s, then 5 s. */
  function reconnectDelayMs(attempt) {
    var base = 500 * Math.pow(2, Math.max(0, attempt));
    return Math.min(base, 5000);
  }

  var api = {
    EXPECTED_SCHEMA_VERSION: EXPECTED_SCHEMA_VERSION,
    MEASUREMENTS: MEASUREMENTS,
    parseFrame: parseFrame,
    parseMeasurement: parseMeasurement,
    History: History,
    RateMeter: RateMeter,
    SequenceTracker: SequenceTracker,
    unitLabel: unitLabel,
    formatValue: formatValue,
    formatAge: formatAge,
    reconnectDelayMs: reconnectDelayMs,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.Telemetry = api;
  }
})(this);
