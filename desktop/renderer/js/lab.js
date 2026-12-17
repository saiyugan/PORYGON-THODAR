/*
 * Simulation Lab window (v0.4 redesign).
 *
 * Sections: primary visual (digital patient / hardware path / exploded
 * module) on a dithered stage, scenario cards with rule previews and the
 * preview controls, a signal strip, the ASCII hardware-to-software path, a
 * timeline and a session panel.
 *
 * Data: snapshots from the main window over the Bus (5 Hz). The Lab controls
 * the Browser Preview only; Engine Live is read-only. The two are never mixed:
 * every visual says which stream it is showing.
 */
(function () {
  "use strict";
  var h = DOM.h;
  var RANGE = 60 * 1000;
  var S = {
    snap: null, lastSnapAt: 0, hist: { engine: {}, preview: {} }, prevSamples: 0, prevScenario: null, prevState: null,
    mode: "patient", drive: null, asc: { speed: 1, density: 1, contrast: "normal", paused: false },
    marks: [], perf: { frames: 0, slow: 0, worstMs: 0, lastMs: 0 }, lastSampleSeen: { engine: 0, preview: 0 },
  };

  function boot() {
    Icons.install();
    if (!window.khacks) { document.getElementById("boot-error").hidden = false; document.getElementById("boot-error").textContent = "Open this window from the app."; return; }
    window.khacks.prefs.get().then(function (p) {
      S.prefs = p;
      Theme.apply(p);
      window.khacks.prefs.onChange(function (pp) { S.prefs = pp; Theme.apply(pp); S.colourKey = null; });
      Common.MEAS.forEach(function (m) { S.hist.engine[m.key] = []; S.hist.preview[m.key] = []; });
      build();
      S.bus = new Bus("lab");
      S.bus.on(function (msg) { if (msg.type === "snapshot") onSnapshot(msg); });
      S.bus.send({ type: "hello", from: "lab" });
      setInterval(render, 250);
      startClock();
      document.getElementById("root").hidden = false;
      requestAnimationFrame(function () { document.getElementById("boot").classList.add("done"); });
    });
  }

  function send(action, value) { S.bus.send({ type: "preview", action: action, value: value }); }

  function seg(label, items, cur, onPick, attr) {
    var el = h("div", { class: "seg", role: "group", "aria-label": label });
    items.forEach(function (it) {
      var b = h("button", { type: "button", "aria-pressed": String(it[0] === cur), on: { click: function () { if (b.disabled) return; onPick(it[0]); } } }, it[1]);
      b.dataset[attr || "opt"] = String(it[0]);
      if (it[2]) { b.disabled = true; b.title = it[2]; }
      el.appendChild(b);
    });
    el.pick = function (v) { el.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset[attr || "opt"] === String(v))); }); };
    return el;
  }

  function panel(cls, tagEl, title, right, body) {
    return h("section", { class: "panel sim-panel " + cls }, [
      h("div", { class: "panel-head" }, [h("canvas", { class: "dither-strip", "aria-hidden": "true" })].concat(tagEl ? [tagEl] : []).concat([h("h3", { text: title })]).concat(right || [])),
      body,
    ]);
  }

  function build() {
    var root = document.getElementById("root");
    // --- header
    S.display = h("span", { class: "tag" });
    S.link = DOM.statusEl();
    // --- hero
    S.modeSeg = seg("Primary visual", [["patient", "Digital patient"], ["hardware", "Hardware path"], ["exploded", "Exploded module"]], S.mode, function (v) {
      S.mode = v; S.modeSeg.pick(v); S.ditherHero.burst(0.5, 0.5); sizeAll(); drawAll(true);
    }, "mode");
    S.driveSeg = seg("Data shown", [["preview", "Browser Preview"], ["engine", "Engine Live"]], "preview", function (v) {
      S.drive = v; S.driveSeg.pick(v);
    }, "drive");
    S.heroTag = h("span", { class: "tag" });
    S.heroCanvas = h("canvas", { class: "sim-canvas", role: "img", "aria-label": "Abstract digital patient visual" });
    S.heroDither = h("canvas", { class: "sim-dither", "aria-hidden": "true" });
    S.heroCaption = h("p", { class: "sim-caption faint" });
    var hero = panel("sim-hero", S.heroTag, "Primary visual", [S.modeSeg], h("div", { class: "sim-hero-body" }, [
      h("div", { class: "sim-stage" }, [S.heroDither, S.heroCanvas]),
      h("div", { class: "sim-hero-foot" }, [h("span", { class: "faint", text: "Values from:" }), S.driveSeg, S.heroCaption]),
    ]));

    // --- scenarios + controls
    S.scenCards = {};
    var cards = h("div", { class: "scen-cards" });
    var desc = { normal: "Steady baseline with small noise.", deteriorating: "HR and RR rise, SpO₂ and temperature fall over 120 s.", recovering: "Starts at the deteriorated values and returns to baseline." };
    PreviewSim.SCENARIOS.forEach(function (sc) {
      var cv = h("canvas", { class: "scen-curve", "aria-hidden": "true" });
      var b = h("button", { class: "scen-card", type: "button", "data-v": sc, "aria-pressed": "false", "aria-label": sc.charAt(0).toUpperCase() + sc.slice(1) + " scenario", title: desc[sc], on: { click: function () { send("scenario", sc); } } }, [
        cv, h("span", { class: "scen-name", text: sc.charAt(0).toUpperCase() + sc.slice(1) }), h("span", { class: "scen-desc", text: desc[sc] }),
      ]);
      S.scenCards[sc] = { btn: b, canvas: cv };
      cards.appendChild(b);
    });
    S.speedSeg = h("div", { class: "seg", role: "group", "aria-label": "Speed" });
    [1, 5, 10, 30].forEach(function (sp) {
      S.speedSeg.appendChild(h("button", { type: "button", "data-v": String(sp), on: { click: function () { send("speed", sp); } } }, "×" + sp));
    });
    S.start = h("button", { class: "btn primary", type: "button", on: { click: function () { send("start"); } } }, [DOM.icon("play", "sm"), h("span", { text: "Start" })]);
    S.pause = h("button", { class: "btn", type: "button", on: { click: function () { send("pause"); } } }, [DOM.icon("pause", "sm"), "Pause"]);
    S.stop = h("button", { class: "btn", type: "button", on: { click: function () { send("stop"); } } }, [DOM.icon("square", "sm"), "Stop"]);
    S.reset = h("button", { class: "btn ghost", type: "button", on: { click: function () { send("reset"); } } }, [DOM.icon("rotate-ccw", "sm"), "Reset"]);
    S.pStatus = DOM.statusEl();
    var scen = panel("sim-scen", h("span", { class: "tag preview", text: "Browser Preview" }), "Scenarios", [S.pStatus], h("div", { class: "panel-body sim-scen-body" }, [
      cards,
      h("p", { class: "faint sim-note", text: "Curves show each scenario's rule (centre line over 150 s; dashed line = end of the 120 s transition). Noise is not drawn." }),
      h("div", { class: "controls" }, [S.start, S.pause, S.stop, S.reset]),
      h("div", { class: "field" }, [h("span", { text: "Speed (preview seconds per real second)" }), S.speedSeg]),
    ]));

    // --- signals
    S.sig = Common.MEAS.map(function (m) {
      var cell = {
        m: m, value: h("b", { class: "num sig-value", text: "—" }), unit: h("span", { class: "unit", text: m.unit }),
        trend: h("span", { class: "sig-trend" }), dot: h("span", { class: "sig-dot", "aria-hidden": "true" }), spark: null,
      };
      var cv = h("div", { class: "sig-spark" });
      cell.spark = new Charts.Sparkline(cv);
      cell.el = h("div", { class: "sig-cell", style: { "--series-color": "var(" + m.cssVar + ")" } }, [
        h("div", { class: "sig-top" }, [DOM.icon(m.icon, "sm"), h("span", { class: "clip", text: m.label }), cell.dot]),
        h("div", { class: "sig-mid" }, [cell.value, cell.unit, cell.trend]),
        cv,
      ]);
      return cell;
    });
    S.sigTag = h("span", { class: "tag" });
    var sig = panel("sim-sig", S.sigTag, "Signals", [h("span", { class: "faint sim-note", text: "Trend of the displayed values over 60 s — not an ECG or PPG waveform." })],
      h("div", { class: "sig-grid" }, S.sig.map(function (c) { return c.el; })));

    // --- hardware path
    S.ascCanvas = h("canvas", { class: "asc-canvas", role: "img", "aria-label": "ASCII diagram of the data path from sensors to this app" });
    S.ascSpeed = seg("Animation speed", [[0.5, "½×"], [1, "1×"], [2, "2×"]], 1, function (v) { S.asc.speed = Number(v); S.ascSpeed.pick(v); }, "asc");
    S.ascDensity = seg("Density", [[0.85, "Compact"], [1, "Normal"], [1.2, "Large"]], 1, function (v) { S.asc.density = Number(v); S.ascDensity.pick(v); drawAll(true); }, "asc");
    S.ascContrast = seg("Contrast", [["normal", "Normal"], ["high", "High"]], "normal", function (v) { S.asc.contrast = v; S.ascContrast.pick(v); drawAll(true); }, "asc");
    S.ascSource = seg("Hardware source", [["sim", "Simulated path"], ["real", "Actual hardware", "No hardware source exists yet. See docs/esp32_integration.md."]], "sim", function () {}, "asc");
    S.ascPause = h("button", { class: "btn", type: "button", on: { click: function () { S.asc.paused = !S.asc.paused; } } }, [DOM.icon("pause", "sm"), h("span", { text: "Hold animation" })]);
    S.hwStatus = DOM.statusEl();
    var hw = panel("sim-hw", null, "Hardware → software path", [S.hwStatus], h("div", { class: "sim-hw-body" }, [
      h("div", { class: "asc-wrap" }, [S.ascCanvas]),
      h("div", { class: "controls asc-controls" }, [S.ascSource, S.ascSpeed, S.ascDensity, S.ascContrast, S.ascPause]),
    ]));

    // --- timeline + session
    S.tlCanvas = h("canvas", { class: "tl-canvas", role: "img", "aria-label": "Preview timeline" });
    S.tlText = h("p", { class: "faint num sim-note" });
    var tl = panel("sim-time", h("span", { class: "tag preview", text: "Browser Preview" }), "Timeline", [], h("div", { class: "panel-body" }, [S.tlCanvas, S.tlText]));
    S.sess = {
      shown: h("dd"), engine: h("dd"), url: h("dd", { class: "num clip" }), seq: h("dd", { class: "num" }), prev: h("dd", { class: "num" }), rate: h("dd", { class: "num" }),
    };
    S.events = h("ol", { class: "sess-events" });
    var sess = panel("sim-sess", null, "Session", [], h("div", { class: "panel-body" }, [
      h("dl", { class: "kv sess-kv" }, [
        h("dt", { text: "Main window shows" }), S.sess.shown,
        h("dt", { text: "Engine Live" }), S.sess.engine,
        h("dt", { text: "Engine address" }), S.sess.url,
        h("dt", { text: "Engine sequence" }), S.sess.seq,
        h("dt", { text: "Engine messages" }), S.sess.rate,
        h("dt", { text: "Preview" }), S.sess.prev,
      ]),
      h("h4", { class: "sess-h", text: "Recent events" }), S.events,
    ]));

    DOM.append(root, [
      h("header", { class: "window-head" }, [
        DOM.icon("flask-conical", "lg"), h("h1", { text: "Simulation Lab" }),
        h("span", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: "Main window shows:" }), S.display, S.link,
      ]),
      h("div", { class: "window-body" }, [
        h("div", { class: "notice preview" }, [DOM.icon("triangle-alert"), h("div", null, [h("strong", { text: "BROWSER-GENERATED SYNTHETIC PREVIEW. " }),
          "Preview values are generated by this app from the Engine v0.3 scenario rules. They are not Engine data and not from any patient or sensor. Engine Live is shown separately and read-only."])]),
        h("div", { class: "sim-grid" }, [hero, scen, sig, hw, tl, sess]),
      ]),
    ]);

    S.twin = new SimVisuals.PatientTwin();
    S.ascii = new SimVisuals.AsciiPipeline();
    S.ditherHero = new SimVisuals.DitherField(11);
    S.strips = Array.prototype.map.call(document.querySelectorAll(".dither-strip"), function (c, i) { return { c: c, f: new SimVisuals.DitherField(20 + i) }; });
    S.exploded = Effects.EFFECTS.exploded.make();
    // keep every canvas's backing store matched to its laid-out size
    var ro = new ResizeObserver(function () { sizeAll(); drawAll(true); S.colourKey = null; });
    [S.heroCanvas, S.ascCanvas, S.tlCanvas].forEach(function (c) { ro.observe(c); });
    Object.keys(S.scenCards).forEach(function (k) { ro.observe(S.scenCards[k].canvas); });
  }

  // ----------------------------------------------------------------- data
  function onSnapshot(msg) {
    S.snap = msg;
    S.lastSnapAt = Date.now();
    var now = Date.now(), p = msg.preview;
    if (p.samples < S.prevSamples || p.scenario !== S.prevScenario) {
      Common.MEAS.forEach(function (m) { S.hist.preview[m.key] = []; });
      if (p.scenario !== S.prevScenario && S.prevScenario !== null) S.marks = [];
    }
    if (S.prevState !== null && p.state !== S.prevState) {
      S.marks.push({ t: p.elapsed, kind: p.state });
      if (S.marks.length > 40) S.marks.shift();
      S.ditherHero.burst(0.5, 0.5);
    }
    S.prevState = p.state;
    S.prevSamples = p.samples;
    S.prevScenario = p.scenario;
    Common.MEAS.forEach(function (m) {
      var pl = p.latest[m.key];
      if (pl && p.state === "running") push(S.hist.preview[m.key], { t: Math.round(p.elapsed * 1000), v: pl.value });
      var el = msg.engine.latest[m.key];
      if (el && msg.engine.state === "connected") push(S.hist.engine[m.key], { t: now, v: el.value });
    });
  }
  function push(arr, pt) {
    if (arr.length && arr[arr.length - 1].t === pt.t) return;
    arr.push(pt);
    if (arr.length > 1200) arr.splice(0, arr.length - 1200);
  }
  function driven() {
    if (S.drive) return S.drive;
    return S.prefs.activeStream === "preview" ? "preview" : "engine";
  }
  function currentData() {
    var d = {}, k = driven(), snap = S.snap;
    Common.MEAS.forEach(function (m) {
      if (!snap) { d[m.key] = null; return; }
      var src = k === "preview" ? snap.preview : snap.engine;
      var live = k === "preview" ? src.state !== "stopped" || src.samples > 0 : src.state === "connected";
      var l = src.latest[m.key];
      d[m.key] = live && l ? { value: l.value, unit: m.unit } : null;
    });
    return d;
  }
  function trendOf(arr, m) {
    if (arr.length < 6) return { word: "not enough data", glyph: "·" };
    var n = arr.length, t0 = arr[0].t, sx = 0, sy = 0, sxx = 0, sxy = 0;
    arr.forEach(function (p) { var x = (p.t - t0) / 60000; sx += x; sy += p.v; sxx += x * x; sxy += x * p.v; });
    var den = n * sxx - sx * sx;
    var slope = den ? (n * sxy - sx * sy) / den : 0;
    var tol = m.minSpan * 0.05;
    if (Math.abs(slope) <= tol) return { word: "steady", glyph: "→" };
    return slope > 0 ? { word: "rising", glyph: "↗" } : { word: "falling", glyph: "↘" };
  }

  // --------------------------------------------------------------- canvases
  function fit(c, maxScale) {
    var r = c.getBoundingClientRect(), s = Math.min(window.devicePixelRatio || 1, maxScale || 1.5);
    var W = Math.max(1, Math.round(r.width * s)), H = Math.max(1, Math.round(r.height * s));
    if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
    return [W, H];
  }
  function sizeAll() {
    if (!S.heroCanvas) return;
    [S.heroCanvas, S.heroDither, S.ascCanvas, S.tlCanvas].forEach(function (c) { fit(c); });
    S.strips.forEach(function (s) { fit(s.c, 1); });
    Object.keys(S.scenCards).forEach(function (k) { fit(S.scenCards[k].canvas); });
    S.colourKey = null;
  }
  function colours() {
    var ser = Theme.seriesColours(S.prefs);
    return {
      bg: Theme.css("--surface"), text: Theme.css("--text"), text3: Theme.css("--text-3"), line: Theme.css("--line"),
      accent: Theme.css("--accent"), warn: Theme.css("--warn"), ok: Theme.css("--ok"), series: ser.map(function (c) { return c.trim(); }),
    };
  }
  var FONT = "'Inter Var', 'Segoe UI', sans-serif", MONO = "'JetBrains Mono Var', Consolas, monospace";

  function drawAll(still) {
    if (!S.heroCanvas) return;
    var t0 = performance.now();
    var col = colours(), dt = 1 / 30, tt = S.t || 0;
    var reduced = Theme.reducedMotion();
    still = still || reduced;
    var wh = [S.heroCanvas.width, S.heroCanvas.height], ctx = S.heroCanvas.getContext("2d");
    var data = currentData(), k = driven();
    var srcLabel = k === "preview" ? "Browser Preview · synthetic" : "Engine Live · synthetic";
    if (S.mode === "patient") {
      S.twin.draw(ctx, wh[0], wh[1], tt, { colours: col, font: FONT, mono: MONO, data: data, sourceLabel: srcLabel, density: 1, static: still, intensity: 0.8 }, still ? 0 : dt);
    } else if (S.mode === "hardware") {
      S.ascii.draw(ctx, wh[0], wh[1], tt, ascOptions(col, still, 1.25), still ? 0 : dt);
    } else {
      S.exploded.draw(ctx, wh[0], wh[1], tt, { colours: { bg: col.bg, text: col.text, series: col.series }, font: FONT, intensity: 0.6, speed: 0.5, small: false, static: still }, dt);
    }
    var running = S.snap && (S.snap.preview.state === "running" || S.snap.engine.state === "connected");
    S.ditherHero.draw(S.heroDither.getContext("2d"), S.heroDither.width, S.heroDither.height, tt,
      { colours: col, alpha: 0.075, gain: running ? 0.45 : 0.3, base: 0.06, speed: running ? 1 : 0.2, static: still }, still ? 0 : dt);
    if (S.mode !== "hardware") S.ascii.draw(S.ascCanvas.getContext("2d"), S.ascCanvas.width, S.ascCanvas.height, tt, ascOptions(col, still, S.asc.density), still ? 0 : dt);
    else drawAsciiPlaceholder(col);
    if (!S.stripsDrawn || !still) {
      S.strips.forEach(function (s) { s.f.draw(s.c.getContext("2d"), s.c.width, s.c.height, tt, { colours: col, alpha: 0.35, gain: 0.7, base: 0.3, speed: 0.4, static: still }, dt); });
      S.stripsDrawn = true;
    }
    drawTimeline(col);
    var ms = performance.now() - t0;
    S.perf.frames += 1; S.perf.lastMs = ms; S.perf.worstMs = Math.max(S.perf.worstMs, ms); if (ms > 33) S.perf.slow += 1;
  }
  function drawAsciiPlaceholder(col) {
    var c = S.ascCanvas, ctx = c.getContext("2d");
    ctx.clearRect(0, 0, c.width, c.height);
    ctx.fillStyle = col.text3; ctx.font = "500 13px " + FONT; ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText("Shown in the primary visual above.", c.width / 2, c.height / 2);
  }
  function ascOptions(col, still, density) {
    var e = S.snap ? S.snap.engine : { state: "idle" };
    var k = driven(), hrs = (k === "preview" ? S.hist.preview : S.hist.engine).heart_rate.map(function (p) { return p.v; });
    return {
      colours: col, mono: MONO, density: density, contrast: S.asc.contrast, speed: S.asc.speed, paused: S.asc.paused, static: still,
      hardware: { connected: false }, engine: { state: e.state, rate: e.rate, url: e.url },
      app: { stream: k === "preview" ? "shows Preview" : "shows Engine" }, hrSeries: hrs,
    };
  }
  function drawTimeline(col) {
    var c = S.tlCanvas, ctx = c.getContext("2d"), W = c.width, H = c.height;
    ctx.clearRect(0, 0, W, H);
    if (!S.snap) return;
    var p = S.snap.preview, T = p.transitionSeconds, span = Math.max(T * 1.25, p.elapsed * 1.1);
    var pad = 10, y = Math.round(H * 0.55), X = function (s) { return pad + (W - 2 * pad) * s / span; };
    ctx.strokeStyle = col.line; ctx.lineWidth = 6; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(W - pad, y); ctx.stroke();
    if (p.scenario !== "normal") {
      ctx.strokeStyle = col.text3; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(X(T), 4); ctx.lineTo(X(T), H - 4); ctx.stroke(); ctx.setLineDash([]);
    }
    ctx.strokeStyle = col.accent; ctx.lineWidth = 6;
    ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(Math.max(pad, X(p.elapsed)), y); ctx.stroke();
    ctx.font = "500 11px " + FONT; ctx.textBaseline = "bottom"; ctx.textAlign = "center";
    S.marks.forEach(function (m) {
      var x = X(m.t);
      ctx.fillStyle = m.kind === "running" ? col.ok : m.kind === "paused" ? col.warn : col.text3;
      ctx.beginPath(); ctx.moveTo(x, y - 7); ctx.lineTo(x - 4, y - 13); ctx.lineTo(x + 4, y - 13); ctx.closePath(); ctx.fill();
    });
    ctx.fillStyle = col.text; ctx.beginPath(); ctx.arc(X(p.elapsed), y, 7, 0, 6.283); ctx.fill();
    ctx.fillStyle = col.text3; ctx.textBaseline = "top";
    ctx.textAlign = "left"; ctx.fillText("0 s", pad, y + 10);
    ctx.textAlign = "right"; ctx.fillText(Math.round(span) + " s", W - pad, y + 10);
  }

  // one shared clock, <= 30 fps, paused when hidden; still frame under reduced motion
  function startClock() {
    var last = 0;
    S.t = 0;
    function loop(ts) {
      requestAnimationFrame(loop);
      if (document.hidden) return;
      if (Theme.reducedMotion()) { if (!S.stillDrawn) { drawAll(true); S.stillDrawn = true; } return; }
      S.stillDrawn = false;
      if (ts - last < 1000 / 30 - 1) return;
      var dt = last ? Math.min(0.1, (ts - last) / 1000) : 1 / 30;
      last = ts;
      S.t += dt;
      drawAll(false);
    }
    requestAnimationFrame(loop);
    window.__labPerf = S.perf;
  }

  // ------------------------------------------------------------------ DOM (4 Hz)
  function render() {
    var now = Date.now();
    var alive = S.snap && now - S.lastSnapAt < 2000;
    S.link.set(alive ? "ok" : "warn", alive ? "Linked to main window" : "Waiting for main window", null);
    var shown = S.prefs.activeStream === "preview" ? "preview" : "engine";
    DOM.setText(S.display, shown === "preview" ? "Browser Preview" : "Engine Live");
    S.display.className = "tag " + shown;
    var k = driven();
    S.driveSeg.pick(k);
    [S.heroTag, S.sigTag].forEach(function (t) { DOM.setText(t, k === "preview" ? "Browser Preview" : "Engine Live"); t.className = "tag " + k; });
    DOM.setText(S.heroCaption, S.mode === "patient" ? "Abstract visual. Colours do not encode severity." : S.mode === "hardware" ? "Hardware stages are simulated until a real device reports in." : "Illustrative exploded view of a wearable module (secondary visual).");
    DOM.setText(S.ascPause.lastChild, S.asc.paused ? "Run animation" : "Hold animation");
    if (!S.colourKey) {
      var col = colours();
      PreviewSim.SCENARIOS.forEach(function (sc) { var c = S.scenCards[sc]; SimVisuals.drawScenario(c.canvas.getContext("2d"), c.canvas.width, c.canvas.height, sc, col, S.snap && S.snap.preview.scenario === sc); });
      S.colourKey = "ok";
    }
    if (!S.snap) return;
    var p = S.snap.preview, e = S.snap.engine;
    PreviewSim.SCENARIOS.forEach(function (sc) { S.scenCards[sc].btn.setAttribute("aria-pressed", String(sc === p.scenario)); });
    if (S.lastScen !== p.scenario) { S.lastScen = p.scenario; S.colourKey = null; }
    S.speedSeg.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(Number(b.dataset.v) === p.speed)); });
    DOM.setText(S.start.lastChild, p.state === "paused" ? "Resume" : "Start");
    S.start.disabled = p.state === "running";
    S.pause.disabled = p.state !== "running";
    S.stop.disabled = p.state === "stopped";
    var ps = Common.previewStatus(p);
    S.pStatus.set(ps[0], ps[1], ps[2]);
    var es = Common.engineStatus(e);
    S.hwStatus.set("warn", "Simulated hardware", es[0] === "ok" ? "Engine connected" : "Engine " + es[1].toLowerCase());
    // signals
    var src = k === "preview" ? p : e, hist = S.hist[k], tNow = k === "preview" ? Math.round(p.elapsed * 1000) : now;
    var live = k === "preview" ? p.samples > 0 : e.state === "connected";
    var seen = k === "preview" ? p.samples : e.received;
    var ticked = seen !== S.lastSampleSeen[k];
    S.lastSampleSeen[k] = seen;
    S.sig.forEach(function (c) {
      var l = live ? src.latest[c.m.key] : null;
      DOM.setText(c.value, l ? Number(l.value).toFixed(c.m.decimals) : "—");
      var tr = trendOf(hist[c.m.key].filter(function (q) { return q.t > tNow - RANGE; }), c.m);
      DOM.setText(c.trend, tr.glyph + " " + tr.word);
      c.dot.classList.toggle("on", ticked && live);
      c.spark.draw(hist[c.m.key], Common.seriesColour(c.m), tNow, RANGE);
    });
    // timeline + session
    var prog = p.scenario === "normal" ? "steady baseline" : Math.min(100, Math.round(p.elapsed / p.transitionSeconds * 100)) + "% of the " + p.transitionSeconds + " s transition";
    DOM.setText(S.tlText, "Playback " + p.elapsed.toFixed(1) + " s · " + p.scenario + " · ×" + p.speed + " · " + p.samples + " samples · " + prog);
    DOM.setText(S.sess.shown, shown === "preview" ? "Browser Preview" : "Engine Live");
    DOM.setText(S.sess.engine, es[1] + (es[2] ? " · " + es[2] : ""));
    DOM.setText(S.sess.url, e.url || "—");
    DOM.setText(S.sess.seq, e.sequence === null ? "—" : "#" + e.sequence);
    DOM.setText(S.sess.rate, String(e.received) + (e.malformed ? " · " + e.malformed + " malformed" : ""));
    DOM.setText(S.sess.prev, ps[1] + " · " + p.elapsed.toFixed(0) + " s");
    var evs = (S.snap.events || []).slice(-6).reverse();
    var key = evs.map(function (x) { return x.t; }).join(",");
    if (key !== S.evKey) {
      S.evKey = key;
      S.events.textContent = "";
      if (!evs.length) S.events.appendChild(h("li", { class: "faint", text: "No preview or Engine events yet." }));
      evs.forEach(function (x) { S.events.appendChild(h("li", null, [h("time", { text: DOM.fmtClock(x.t) }), h("span", { class: "msg", text: x.message })])); });
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
