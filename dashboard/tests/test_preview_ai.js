// Unit tests for dashboard/preview_sim.js and dashboard/ai_insights.js.
// Run from the dashboard folder:  node --test tests/test_preview_ai.js
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const P = require("../preview_sim.js");
const AI = require("../ai_insights.js");

// ---------------------------------------------------------------- preview_sim

test("profiles match engine/simulator.py v0.3", () => {
  const byName = Object.fromEntries(P.PROFILES.map((p) => [p.name, p]));
  assert.deepEqual(
    [byName.heart_rate.baseline, byName.heart_rate.minimum, byName.heart_rate.maximum, byName.heart_rate.maximumStep],
    [82, 72, 92, 0.65]);
  assert.deepEqual(
    [byName.spo2.baseline, byName.spo2.minimum, byName.spo2.maximum, byName.spo2.maximumStep], [97, 95, 99, 0.22]);
  assert.deepEqual(
    [byName.temperature.baseline, byName.temperature.minimum, byName.temperature.maximum, byName.temperature.maximumStep],
    [36.4, 36.0, 36.8, 0.018]);
  assert.deepEqual(
    [byName.resp_rate.baseline, byName.resp_rate.minimum, byName.resp_rate.maximum, byName.resp_rate.maximumStep],
    [16, 12, 20, 0.18]);
  assert.deepEqual(P.DETERIORATING_TARGETS, { heart_rate: 90, spo2: 95.5, temperature: 36.1, resp_rate: 19 });
  assert.equal(P.TRANSITION_SECONDS, 120);
  assert.equal(P.STEP_SECONDS, 0.1);
});

test("smoothstep matches 3p^2 - 2p^3 and clamps", () => {
  assert.equal(P.smoothstep(-1), 0);
  assert.equal(P.smoothstep(0), 0);
  assert.equal(P.smoothstep(0.5), 0.5);
  assert.equal(P.smoothstep(1), 1);
  assert.equal(P.smoothstep(2), 1);
  assert.ok(Math.abs(P.smoothstep(0.25) - 0.15625) < 1e-12);
});

test("roundHalfEven behaves like Python round()", () => {
  assert.equal(P.roundHalfEven(0.5, 0), 0);
  assert.equal(P.roundHalfEven(1.5, 0), 2);
  assert.equal(P.roundHalfEven(2.5, 0), 2);
  assert.equal(P.roundHalfEven(95.5, 0), 96);
  assert.equal(P.roundHalfEven(36.44, 1), 36.4);
  assert.equal(P.roundHalfEven(36.46, 1), 36.5);
});

test("unknown scenario is rejected", () => {
  assert.throws(() => new P.PreviewSimulator({ scenario: "sick" }), /Unknown scenario/);
});

test("start values per scenario", () => {
  const n = new P.PreviewSimulator({ scenario: "normal", seed: 1 }).readings();
  assert.deepEqual([n.heart_rate.value, n.spo2.value, n.temperature.value, n.resp_rate.value], [82, 97, 36.4, 16]);
  const d = new P.PreviewSimulator({ scenario: "deteriorating", seed: 1 }).readings();
  assert.deepEqual([d.heart_rate.value, d.spo2.value, d.temperature.value, d.resp_rate.value], [82, 97, 36.4, 16]);
  const r = new P.PreviewSimulator({ scenario: "recovering", seed: 1 }).readings();
  // 95.5 rounds half-to-even to 96, exactly as the Engine displays it.
  assert.deepEqual([r.heart_rate.value, r.spo2.value, r.temperature.value, r.resp_rate.value], [90, 96, 36.1, 19]);
});

test("every reading is labelled as a browser preview, never as Engine data", () => {
  const sim = new P.PreviewSimulator({ seed: 2 });
  for (let i = 0; i < 50; i += 1) { sim.step(); }
  for (const m of Object.values(sim.readings())) {
    assert.equal(m.source, "browser-preview");
    assert.equal(m.quality, "synthetic");
    assert.equal(m.sequence, undefined);
  }
});

test("bounds and step caps hold in every scenario", () => {
  for (const scenario of P.SCENARIOS) {
    for (const seed of [1, 2, 3, 4, 5]) {
      const sim = new P.PreviewSimulator({ scenario, seed });
      let prev = Object.assign({}, sim.values);
      for (let i = 0; i < 3000; i += 1) {
        sim.step();
        for (const p of P.PROFILES) {
          const v = sim.values[p.name];
          assert.ok(Number.isFinite(v));
          assert.ok(v >= p.minimum && v <= p.maximum, `${scenario} ${p.name} ${v}`);
          assert.ok(Math.abs(v - prev[p.name]) <= p.maximumStep + 1e-12, `${scenario} ${p.name} step`);
        }
        prev = Object.assign({}, sim.values);
      }
    }
  }
});

test("transition reaches its midpoint at 60 s and its end at 120 s", () => {
  const sim = new P.PreviewSimulator({ scenario: "deteriorating", seed: 3 });
  for (let i = 0; i < 600; i += 1) { sim.step(); }
  assert.ok(Math.abs(sim.elapsed - 60) < 1e-6);
  assert.ok(Math.abs(sim.centre("heart_rate") - 86) < 1e-6);
  for (let i = 0; i < 600; i += 1) { sim.step(); }
  assert.ok(Math.abs(sim.centre("heart_rate") - 90) < 1e-6);
  assert.ok(Math.abs(sim.centre("temperature") - 36.1) < 1e-6);
});

test("trends: deteriorating rises in HR/RR, recovering falls (mean of 5 seeds)", () => {
  function meanAfter(scenario, key, steps) {
    let total = 0;
    for (const seed of [11, 12, 13, 14, 15]) {
      const sim = new P.PreviewSimulator({ scenario, seed });
      for (let i = 0; i < steps; i += 1) { sim.step(); }
      // average the last 20 s of internal values
      let s = 0;
      for (let i = 0; i < 200; i += 1) { sim.step(); s += sim.values[key]; }
      total += s / 200;
    }
    return total / 5;
  }
  assert.ok(meanAfter("deteriorating", "heart_rate", 1800) > 86);
  assert.ok(meanAfter("deteriorating", "resp_rate", 1800) > 17.5);
  assert.ok(meanAfter("recovering", "heart_rate", 1800) < 86);
  assert.ok(meanAfter("recovering", "resp_rate", 1800) < 17.5);
  const normalHr = meanAfter("normal", "heart_rate", 1800);
  assert.ok(Math.abs(normalHr - 82) < 2.5, `normal HR mean ${normalHr}`);
});

test("same seed gives the same run; reset returns to the start", () => {
  const a = new P.PreviewSimulator({ scenario: "recovering", seed: 42 });
  const b = new P.PreviewSimulator({ scenario: "recovering", seed: 42 });
  for (let i = 0; i < 300; i += 1) { a.step(); b.step(); }
  assert.deepEqual(a.values, b.values);
  a.reset();
  assert.equal(a.elapsed, 0);
  assert.deepEqual(a.values, { heart_rate: 90, spo2: 95.5, temperature: 36.1, resp_rate: 19 });
});

// ---------------------------------------------------------------- ai_insights

function series(values, startT = 0, stepMs = 100) {
  return values.map((v, i) => ({ t: startT + i * stepMs, v }));
}

test("seriesStats uses only finite values inside the window", () => {
  const pts = series([80, 81, null, 82, 90]);
  pts.push({ t: 400, v: NaN });
  const s = AI.seriesStats(pts, 400, 60000);
  assert.deepEqual(s, { samples: 4, span_seconds: 0.4, first: 80, last: 90, min: 80, max: 90, mean: 83.25, change: 10, trend: "rose" });
  assert.equal(AI.seriesStats(series([1, 2]), 100000, 1000), null);
  assert.equal(AI.seriesStats([], 0, 1000), null);
});

test("buildSummary is bounded, marks missing measurements, keeps only plain context", () => {
  const histories = {
    heart_rate: series(Array.from({ length: 600 }, (_, i) => 80 + (i % 5))),
    spo2: series(Array.from({ length: 600 }, () => 97)),
    temperature: [],
    resp_rate: series([16, 17]),
  };
  const summary = AI.buildSummary({
    streamLabel: "Engine Live",
    histories,
    latest: { heart_rate: { value: 84, unit: "bpm", source: "simulated", quality: "valid" } },
    now: 59900,
    windowMs: 60000,
    context: { latest_sequence: 600, note: "x".repeat(500), bad: { nested: true }, nan: NaN },
  });
  assert.equal(summary.synthetic, true);
  assert.equal(summary.measurements.temperature.available, false);
  assert.equal(summary.measurements.heart_rate.unit, "bpm");
  assert.equal(summary.measurements.spo2.unit, null);   // never guessed
  assert.equal(summary.context.note.length, 120);
  assert.equal(summary.context.bad, undefined);
  assert.equal(summary.context.nan, undefined);
  // Bounded: 600 raw points become a few numbers.
  assert.ok(JSON.stringify(summary).length < 2000);
  assert.equal(AI.buildSummary({ histories: {}, now: 0, windowMs: 60000 }), null);
});

test("buildRequest: system rules, JSON schema, thinking off, small token budget", () => {
  const req = AI.buildRequest({ data_stream: "x", measurements: {} });
  assert.equal(req.messages[0].role, "system");
  assert.match(req.messages[0].content, /Do NOT diagnose/);
  assert.match(req.messages[0].content, /SYNTHETIC/);
  assert.equal(req.response_format.type, "json_schema");
  assert.deepEqual(req.response_format.json_schema.schema.required, ["summary", "observations", "data_limitations"]);
  assert.deepEqual(req.chat_template_kwargs, { enable_thinking: false });
  assert.ok(req.max_tokens <= 400);
});

function reply(content, usage) {
  return { choices: [{ message: { role: "assistant", content } }], usage };
}

test("parseResponse accepts a valid reply and caps lengths", () => {
  const r = AI.parseResponse(reply(JSON.stringify({
    summary: "Heart rate rose from 82 to 88 bpm.",
    observations: ["a", "b", "c", "d", "e", "f", "g", "h", 5, ""],
    data_limitations: ["y".repeat(1000)],
  }), { prompt_tokens: 300, completion_tokens: 80 }));
  assert.equal(r.ok, true);
  assert.equal(r.observations.length, 6);
  assert.equal(r.dataLimitations[0].length, 300);
  assert.deepEqual(r.usage, { prompt_tokens: 300, completion_tokens: 80 });
});

test("parseResponse rejects empty, non-JSON and wrong shapes", () => {
  assert.equal(AI.parseResponse(null).ok, false);
  assert.equal(AI.parseResponse({ choices: [] }).ok, false);
  assert.equal(AI.parseResponse(reply("")).ok, false);
  assert.equal(AI.parseResponse(reply("Sure! Here is a summary")).ok, false);
  assert.equal(AI.parseResponse(reply("[1,2]")).ok, false);
  assert.equal(AI.parseResponse(reply(JSON.stringify({ summary: "", observations: [], data_limitations: [] }))).ok, false);
  assert.equal(AI.parseResponse(reply(JSON.stringify({ summary: "ok", observations: "no", data_limitations: [] }))).ok, false);
});

test("parseResponse keeps HTML as plain text (rendering uses textContent) and strips control characters", () => {
  const r = AI.parseResponse(reply(JSON.stringify({
    summary: "<img src=x onerror=alert(1)>\u0007bell",
    observations: ["<script>alert(1)</script>"],
    data_limitations: [],
  })));
  assert.equal(r.ok, true);
  assert.equal(r.summary, "<img src=x onerror=alert(1)> bell");
  assert.equal(r.observations[0], "<script>alert(1)</script>");
});

test("isLoopbackUrl and normaliseBaseUrl", () => {
  assert.equal(AI.isLoopbackUrl("http://127.0.0.1:8080"), true);
  assert.equal(AI.isLoopbackUrl("http://localhost:8080"), true);
  assert.equal(AI.isLoopbackUrl("http://[::1]:8080"), true);
  assert.equal(AI.isLoopbackUrl("http://192.168.1.5:8080"), false);
  assert.equal(AI.isLoopbackUrl("not a url"), false);
  assert.equal(AI.normaliseBaseUrl("http://127.0.0.1:8080/"), "http://127.0.0.1:8080");
  assert.equal(AI.normaliseBaseUrl("javascript:alert(1)"), null);
  assert.equal(AI.normaliseBaseUrl("http://127.0.0.1:8080/v1/chat"), null);
  assert.equal(AI.normaliseBaseUrl(""), null);
});

test("fetchOptions adds targetAddressSpace only for https pages calling http loopback", () => {
  assert.equal(AI.fetchOptions("http://127.0.0.1:8080", "https:", {}).targetAddressSpace, "loopback");
  assert.equal(AI.fetchOptions("http://127.0.0.1:8080", "http:", {}).targetAddressSpace, undefined);
  assert.equal(AI.fetchOptions("http://127.0.0.1:8080", "file:", {}).targetAddressSpace, undefined);
  assert.equal(AI.fetchOptions("http://192.168.0.2:8080", "https:", {}).targetAddressSpace, undefined);
});

function fakeFetch(handler) {
  return (url, opts) => Promise.resolve().then(() => handler(url, opts));
}
function jsonRes(status, body) {
  return { status, ok: status >= 200 && status < 300, json: () => Promise.resolve(body) };
}

test("checkHealth maps ready, loading and offline", async () => {
  assert.deepEqual(await AI.checkHealth(fakeFetch(() => jsonRes(200, { status: "ok" })), "http://127.0.0.1:8080", "http:", 1000), { state: "ready" });
  assert.deepEqual(await AI.checkHealth(fakeFetch(() => jsonRes(503, {})), "http://127.0.0.1:8080", "http:", 1000), { state: "loading" });
  const off = await AI.checkHealth(fakeFetch(() => { throw new TypeError("Failed to fetch"); }), "http://127.0.0.1:8080", "http:", 1000);
  assert.equal(off.state, "offline");
  let seen = null;
  await AI.checkHealth(fakeFetch((url, opts) => { seen = { url, opts }; return jsonRes(200, { status: "ok" }); }), "http://127.0.0.1:8080", "https:", 1000);
  assert.equal(seen.url, "http://127.0.0.1:8080/health");
  assert.equal(seen.opts.targetAddressSpace, "loopback");
});

test("analyse posts once to /v1/chat/completions and never rejects", async () => {
  let calls = 0;
  const ok = await AI.analyse(fakeFetch((url, opts) => {
    calls += 1;
    assert.equal(url, "http://127.0.0.1:8080/v1/chat/completions");
    assert.equal(opts.method, "POST");
    const body = JSON.parse(opts.body);
    assert.equal(body.response_format.type, "json_schema");
    return jsonRes(200, reply(JSON.stringify({ summary: "s", observations: [], data_limitations: [] })));
  }), "http://127.0.0.1:8080", "http:", { measurements: {} }, 5000);
  assert.equal(calls, 1);
  assert.equal(ok.ok, true);
  assert.ok(typeof ok.seconds === "number");
  const bad = await AI.analyse(fakeFetch(() => jsonRes(500, {})), "http://127.0.0.1:8080", "http:", {}, 5000);
  assert.equal(bad.ok, false);
  const down = await AI.analyse(fakeFetch(() => { throw new TypeError("Failed to fetch"); }), "http://127.0.0.1:8080", "http:", {}, 5000);
  assert.equal(down.ok, false);
  assert.match(down.error, /Could not reach/);
});

test("seriesStats words the trend itself", () => {
  assert.equal(AI.seriesStats(series([85, 84, 82]), 200, 60000).trend, "fell");
  assert.equal(AI.seriesStats(series([16, 17]), 100, 60000).trend, "rose");
  assert.equal(AI.seriesStats(series([97, 96, 97]), 200, 60000).trend, "unchanged");
});

test("checkConsistency flags wording that contradicts the measured trend", () => {
  const st = (f, l) => ({ available: true, stats: { first: f, last: l, trend: l > f ? "rose" : l < f ? "fell" : "unchanged" } });
  const summary = { measurements: { heart_rate: st(85, 82), spo2: st(97, 97), temperature: st(36.4, 36.5), resp_rate: { available: false } } };
  // This is the real sentence Nemotron 3 Nano 4B produced in the Windows test (10 Dec 2026).
  const real = "heart_rate rose from 85 to 82 bpm, spo2 remained constant at 97%, temperature rose from 36.4 to 36.5 degC";
  const w = AI.checkConsistency([real], summary);
  assert.equal(w.length, 1);
  assert.match(w[0], /heart_rate rose, but the measured values fell \(85 → 82\)/);
  // Correct wording passes; ambiguous clauses (two directions, two measurements) are ignored.
  assert.deepEqual(AI.checkConsistency(["Heart rate fell from 85 to 82 bpm and SpO2 was steady.", "Temperature increased slightly."], summary), []);
  assert.deepEqual(AI.checkConsistency(["heart rate rose then fell"], summary), []);
  // A measurement that was not sent at all is called out.
  assert.match(AI.checkConsistency(["Respiratory rate increased."], summary)[0], /no resp_rate data was sent/);
  assert.deepEqual(AI.checkConsistency([], summary), []);
});

test("system prompt tells the model to use the trend word", () => {
  assert.match(AI.SYSTEM_PROMPT, /trend/);
});

test("synthetic data always gets a synthetic-data limitation (added by the app if the model omits it)", () => {
  const ok = (lims) => ({ ok: true, summary: "x", observations: [], dataLimitations: lims });
  // The real 10 Dec 2026 run returned no limitations for synthetic data.
  const r1 = AI.ensureSyntheticLimitation(ok([]), { synthetic: true });
  assert.equal(r1.dataLimitations[0], AI.SYNTHETIC_NOTICE);
  assert.match(r1.dataLimitations[0], /^\[Added by the app\]/);
  assert.equal(r1.syntheticNoticeAdded, true);
  // If the model already said so, nothing is added.
  const r2 = AI.ensureSyntheticLimitation(ok(["The data is simulated, not from a patient."]), { synthetic: true });
  assert.equal(r2.dataLimitations.length, 1);
  assert.equal(r2.syntheticNoticeAdded, false);
  // Never more than 4 items; failed results and non-synthetic summaries untouched.
  const r3 = AI.ensureSyntheticLimitation(ok(["a", "b", "c", "d"]), { synthetic: true });
  assert.equal(r3.dataLimitations.length, 4);
  assert.equal(r3.dataLimitations[0], AI.SYNTHETIC_NOTICE);
  assert.deepEqual(AI.ensureSyntheticLimitation({ ok: false, error: "e" }, { synthetic: true }), { ok: false, error: "e" });
  assert.deepEqual(AI.ensureSyntheticLimitation(ok([]), { synthetic: false }).dataLimitations, []);
  assert.match(AI.SYSTEM_PROMPT, /synthetic \(simulated\)/);
});

test("analyse() applies the synthetic notice to real replies", async () => {
  const body = { choices: [{ message: { content: JSON.stringify({ summary: "Heart rate fell.", observations: ["HR fell"], data_limitations: [] }) } }] };
  const res = await AI.analyse(async () => ({ ok: true, status: 200, json: async () => body }), "http://127.0.0.1:8080", "http:", { synthetic: true, measurements: {} }, 5000);
  assert.equal(res.ok, true);
  assert.equal(res.dataLimitations[0], AI.SYNTHETIC_NOTICE);
});
