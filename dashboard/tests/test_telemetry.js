// Unit tests for dashboard/telemetry.js.
// Run from the dashboard folder:  node --test tests/test_telemetry.js
// (Needs Node.js 18 or newer. Node is only needed for these tests, not for the dashboard.)
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const T = require("../telemetry.js");

// A message in exactly the shape engine/server.py build_message() produces.
function engineMessage(overrides) {
  const msg = {
    message_type: "telemetry",
    schema_version: "0.1",
    sequence: 7,
    timestamp_utc: "2026-12-10T01:02:03.456Z",
    elapsed_seconds: 0.7,
    measurements: {
      heart_rate: { value: 82, unit: "bpm", source: "simulated", quality: "valid" },
      spo2: { value: 97, unit: "%", source: "simulated", quality: "valid" },
      temperature: { value: 36.4, unit: "degC", source: "simulated", quality: "valid" },
      resp_rate: { value: 16, unit: "breaths/min", source: "simulated", quality: "valid" },
    },
  };
  return Object.assign(msg, overrides || {});
}

test("a correct Engine message is read in full", () => {
  const p = T.parseFrame(JSON.stringify(engineMessage()));
  assert.equal(p.kind, "telemetry");
  assert.equal(p.schemaVersion, "0.1");
  assert.equal(p.sequence, 7);
  assert.equal(p.timestampUtc, "2026-12-10T01:02:03.456Z");
  assert.equal(p.elapsedSeconds, 0.7);
  assert.equal(p.validCount, 4);
  assert.deepEqual(p.warnings, []);
  assert.deepEqual(p.measurements.temperature, {
    ok: true, value: 36.4, unit: "degC", source: "simulated", quality: "valid",
    unitMismatch: false, problem: null,
  });
});

test("the four measurement keys match the Engine schema", () => {
  assert.deepEqual(T.MEASUREMENTS.map((m) => m.key), ["heart_rate", "spo2", "temperature", "resp_rate"]);
  assert.deepEqual(T.MEASUREMENTS.map((m) => m.expectedUnit), ["bpm", "%", "degC", "breaths/min"]);
});

test("text that is not JSON is malformed, not a crash", () => {
  for (const bad of ["", "not json", "{", "NaN", "{\"a\":}"]) {
    assert.equal(T.parseFrame(bad).kind, "malformed", bad);
  }
});

test("JSON that is not an object is malformed", () => {
  for (const bad of ["[]", "[1,2]", "42", "\"hello\"", "null", "true"]) {
    assert.equal(T.parseFrame(bad).kind, "malformed", bad);
  }
});

test("binary frames are malformed", () => {
  assert.equal(T.parseFrame(new ArrayBuffer(4)).kind, "malformed");
  assert.equal(T.parseFrame(undefined).kind, "malformed");
});

test("objects without message_type telemetry are ignored", () => {
  assert.equal(T.parseFrame("{}").kind, "ignored");
  assert.equal(T.parseFrame(JSON.stringify(engineMessage({ message_type: "status" }))).kind, "ignored");
});

test("missing measurements object gives four missing cards and a warning", () => {
  const msg = engineMessage();
  delete msg.measurements;
  const p = T.parseFrame(JSON.stringify(msg));
  assert.equal(p.kind, "telemetry");
  assert.equal(p.validCount, 0);
  for (const m of T.MEASUREMENTS) {
    assert.equal(p.measurements[m.key].ok, false);
    assert.equal(p.measurements[m.key].problem, "missing");
  }
  assert.ok(p.warnings.includes("measurements missing"));
});

test("one bad measurement does not spoil the others", () => {
  const msg = engineMessage();
  delete msg.measurements.spo2;
  msg.measurements.heart_rate.value = "82";
  msg.measurements.resp_rate = 16;
  const p = T.parseFrame(JSON.stringify(msg));
  assert.equal(p.validCount, 1);
  assert.equal(p.measurements.temperature.ok, true);
  assert.equal(p.measurements.spo2.problem, "missing");
  assert.equal(p.measurements.heart_rate.problem, "value is not a number");
  assert.equal(p.measurements.resp_rate.problem, "not an object");
});

test("null value and missing unit are rejected", () => {
  assert.equal(T.parseMeasurement({ value: null, unit: "bpm" }, "bpm").ok, false);
  assert.equal(T.parseMeasurement({ value: 80 }, "bpm").problem, "unit missing");
});

test("an unexpected unit is kept and flagged, never converted", () => {
  const m = T.parseMeasurement({ value: 97.5, unit: "degF", source: "simulated", quality: "valid" }, "degC");
  assert.equal(m.ok, true);
  assert.equal(m.value, 97.5);
  assert.equal(m.unit, "degF");
  assert.equal(m.unitMismatch, true);
});

test("source and quality are reported as given, or null when absent", () => {
  const m = T.parseMeasurement({ value: 80, unit: "bpm", source: "esp32", quality: "noisy" }, "bpm");
  assert.equal(m.source, "esp32");
  assert.equal(m.quality, "noisy");
  const n = T.parseMeasurement({ value: 80, unit: "bpm" }, "bpm");
  assert.equal(n.source, null);
  assert.equal(n.quality, null);
});

test("bad top-level fields produce warnings but keep the measurements", () => {
  const p = T.parseFrame(JSON.stringify(engineMessage({
    schema_version: "9.9", sequence: 1.5, timestamp_utc: "yesterday",
  })));
  assert.equal(p.kind, "telemetry");
  assert.equal(p.sequence, null);
  assert.equal(p.timestampUtc, null);
  assert.equal(p.validCount, 4);
  assert.equal(p.warnings.length, 3);
});

test("History keeps only the last 60 seconds", () => {
  const h = new T.History(60000, 10000);
  for (let t = 0; t <= 120000; t += 100) {
    h.push(t, 1);
  }
  assert.ok(h.points[0].t >= 60000);
  assert.equal(h.points.length, 601);
});

test("History never exceeds its point cap", () => {
  const h = new T.History(60000, 50);
  for (let i = 0; i < 500; i += 1) {
    h.push(1000, i);
  }
  assert.equal(h.points.length, 50);
  assert.equal(h.points[49].v, 499);
});

test("History breaks are not doubled", () => {
  const h = new T.History(60000, 100);
  h.addBreak(1);
  assert.equal(h.points.length, 0);
  h.push(2, 5);
  h.addBreak(3);
  h.addBreak(4);
  assert.deepEqual(h.points, [{ t: 2, v: 5 }, { t: 3, v: null }]);
});

test("RateMeter reports messages per second over its window", () => {
  const r = new T.RateMeter(5000);
  assert.equal(r.rate(0), null);
  for (let t = 0; t <= 10000; t += 100) {
    r.record(t);
  }
  assert.ok(Math.abs(r.rate(10000) - 10) < 1e-9);
  // After 6 s of silence everything has left the window.
  assert.equal(r.rate(16001), null);
});

test("SequenceTracker spots gaps and restarts", () => {
  const s = new T.SequenceTracker();
  assert.equal(s.observe(1), "first");
  assert.equal(s.observe(2), "next");
  assert.equal(s.observe(5), "gap");
  assert.equal(s.missing, 2);
  assert.equal(s.observe(1), "reset");
  assert.equal(s.resets, 1);
  s.newConnection();
  assert.equal(s.observe(300), "first");
  assert.equal(s.observe(null), "unknown");
});

test("formatting helpers", () => {
  assert.equal(T.formatValue(36.4, 1), "36.4");
  assert.equal(T.formatValue(36, 1), "36.0");
  assert.equal(T.formatValue(97, 0), "97");
  assert.equal(T.formatValue(NaN, 0), "—");
  assert.equal(T.unitLabel("degC"), "°C");
  assert.equal(T.unitLabel("bpm"), "bpm");
  assert.equal(T.formatAge(400), "0.4 s");
  assert.equal(T.formatAge(12500), "12 s");
  assert.equal(T.formatAge(185000), "3 min 05 s");
});

test("reconnect delays back off and cap at 5 s", () => {
  assert.deepEqual([0, 1, 2, 3, 4, 10].map(T.reconnectDelayMs), [500, 1000, 2000, 4000, 5000, 5000]);
});
