/*
 * Simulation Lab visual system (v0.4).
 *
 *   PatientTwin   Particle Portrait as the abstract digital patient: a full
 *                 human silhouette sampled into particles with a faint mesh,
 *                 signal pathways and telemetry call-outs. ONLY two honest
 *                 mappings to data: the pulse glow beats at the displayed
 *                 heart rate, and the chest expands at the displayed
 *                 respiratory rate. Colour and particle density never encode
 *                 severity. No anatomy beyond an outline, no disease states.
 *   AsciiPipeline ASCII Animation of the device data path
 *                 sensors -> ESP32 acquisition -> preprocessing -> Wi-Fi ->
 *                 WebSocket -> this app. Hardware stages say SIMULATED unless a
 *                 real hardware source reports in (none exists yet); the
 *                 WebSocket/Engine stage shows the real Engine state.
 *   DitherField   Dither Explosion as the visual identity: a low-resolution,
 *                 Bayer-dithered texture behind panels, with a burst on
 *                 start/stop transitions. Low opacity; never behind numbers.
 *   ScenarioCurve Scenario preview cards drawn from the scenario RULE
 *                 (smoothstep centre line, noise not shown).
 *
 * All renderers draw on Canvas 2D, are driven by one shared clock in lab.js
 * (<= 30 fps, paused when hidden) and draw a single still frame under reduced
 * motion.
 */
(function () {
  "use strict";

  function hexToRgb(hex) {
    if (!hex || hex[0] !== "#") return [128, 128, 128];
    var n = parseInt(hex.slice(1, 7), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function rgba(c, a) { return "rgba(" + c[0] + "," + c[1] + "," + c[2] + "," + a + ")"; }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function rng(seed) {
    var s = seed >>> 0;
    return function () { s = (s + 0x6d2b79f5) >>> 0; var t = Math.imul(s ^ (s >>> 15), s | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  }

  // ------------------------------------------------------------ silhouette
  // Signed-distance primitives in a unit box (x 0..1, y 0..1), y down.
  function sdCircle(px, py, cx, cy, r) { return Math.hypot(px - cx, py - cy) - r; }
  function sdCapsule(px, py, ax, ay, bx, by, r) {
    var pax = px - ax, pay = py - ay, bax = bx - ax, bay = by - ay;
    var hh = clamp((pax * bax + pay * bay) / (bax * bax + bay * bay), 0, 1);
    return Math.hypot(pax - bax * hh, pay - bay * hh) - r;
  }
  function sdEllipse(px, py, cx, cy, rx, ry) {
    var k = Math.hypot((px - cx) / rx, (py - cy) / ry);
    return (k - 1) * Math.min(rx, ry);
  }
  var BODY = [
    function (x, y) { return sdEllipse(x, y, 0.5, 0.105, 0.052, 0.064); },          // head
    function (x, y) { return sdCapsule(x, y, 0.5, 0.16, 0.5, 0.2, 0.026); },         // neck
    function (x, y) { return sdCapsule(x, y, 0.43, 0.235, 0.57, 0.235, 0.035); },    // shoulders
    function (x, y) { return sdEllipse(x, y, 0.5, 0.34, 0.088, 0.12); },             // chest
    function (x, y) { return sdEllipse(x, y, 0.5, 0.47, 0.075, 0.07); },             // abdomen
    function (x, y) { return sdEllipse(x, y, 0.5, 0.535, 0.082, 0.05); },            // pelvis
    function (x, y) { return sdCapsule(x, y, 0.415, 0.245, 0.37, 0.4, 0.024); },     // upper arm L
    function (x, y) { return sdCapsule(x, y, 0.37, 0.4, 0.345, 0.54, 0.02); },       // forearm L
    function (x, y) { return sdCircle(x, y, 0.34, 0.565, 0.02); },                   // hand L
    function (x, y) { return sdCapsule(x, y, 0.585, 0.245, 0.63, 0.4, 0.024); },     // upper arm R
    function (x, y) { return sdCapsule(x, y, 0.63, 0.4, 0.655, 0.54, 0.02); },       // forearm R
    function (x, y) { return sdCircle(x, y, 0.66, 0.565, 0.02); },                   // hand R
    function (x, y) { return sdCapsule(x, y, 0.465, 0.56, 0.455, 0.75, 0.033); },    // thigh L
    function (x, y) { return sdCapsule(x, y, 0.455, 0.75, 0.45, 0.93, 0.025); },     // shin L
    function (x, y) { return sdCapsule(x, y, 0.535, 0.56, 0.545, 0.75, 0.033); },    // thigh R
    function (x, y) { return sdCapsule(x, y, 0.545, 0.75, 0.55, 0.93, 0.025); },     // shin R
  ];
  function sdBody(x, y) {
    var d = 1e9;
    for (var i = 0; i < BODY.length; i += 1) d = Math.min(d, BODY[i](x, y));
    return d;
  }
  var ANCHORS = {
    temperature: [0.5, 0.075],   // forehead
    heart_rate: [0.47, 0.33],    // left chest (heart)
    resp_rate: [0.535, 0.37],    // chest / lungs
    spo2: [0.66, 0.575],         // fingertip
  };
  var PATHS = [ // signal pathways from the heart (unit coords)
    [[0.47, 0.33], [0.43, 0.25], [0.37, 0.4], [0.345, 0.54], [0.34, 0.57]],
    [[0.47, 0.33], [0.57, 0.25], [0.63, 0.4], [0.655, 0.54], [0.66, 0.57]],
    [[0.47, 0.33], [0.5, 0.2], [0.5, 0.11]],
    [[0.47, 0.33], [0.48, 0.5], [0.46, 0.75], [0.45, 0.92]],
    [[0.47, 0.33], [0.52, 0.5], [0.54, 0.75], [0.55, 0.92]],
  ];

  function PatientTwin() { this.key = ""; this.pts = null; this.links = null; this.beat = 0; this.breath = 0; this.pulses = []; this.lastBeat = 0; }
  PatientTwin.prototype._build = function (bw, bh, density) {
    var r = rng(2026), pts = [];
    var want = Math.round(clamp(bw * bh / 90, 900, 3600) * density);
    var tries = 0;
    while (pts.length < want && tries < want * 40) {
      tries += 1;
      var x = 0.3 + r() * 0.4, y = 0.03 + r() * 0.92;
      var d = sdBody(x, y);
      if (d > 0) continue;
      var edge = d > -0.008;
      if (!edge && r() > 0.38) continue; // denser outline, lighter interior
      pts.push({ ux: x, uy: y, edge: edge, ph: r() * 6.283, amp: 0.4 + r() * 0.8, torso: y > 0.22 && y < 0.5 && Math.abs(x - 0.5) < 0.1 });
    }
    // mesh: each point links to up to 2 neighbours within a small radius (grid hash)
    var cell = 0.018, grid = {}, links = [];
    pts.forEach(function (p, i) { var k = Math.floor(p.ux / cell) + ":" + Math.floor(p.uy / cell); (grid[k] = grid[k] || []).push(i); });
    pts.forEach(function (p, i) {
      if (!p.edge && i % 3) return;
      var gx = Math.floor(p.ux / cell), gy = Math.floor(p.uy / cell), best = [];
      for (var dx = -1; dx <= 1; dx += 1) for (var dy = -1; dy <= 1; dy += 1) {
        (grid[(gx + dx) + ":" + (gy + dy)] || []).forEach(function (j) {
          if (j <= i) return;
          var q = pts[j], d2 = (q.ux - p.ux) * (q.ux - p.ux) + (q.uy - p.uy) * (q.uy - p.uy);
          if (d2 < cell * cell) best.push([d2, j]);
        });
      }
      best.sort(function (a, b) { return a[0] - b[0]; });
      best.slice(0, 2).forEach(function (b) { links.push([i, b[1]]); });
    });
    this.pts = pts;
    this.links = links;
  };
  /**
   * o: {colours:{bg,text,text3,line,accent,series[4]}, font, mono, data:{heart_rate,spo2,temperature,resp_rate}
   *     (each {value,unit} or null), sourceLabel, density, static, intensity}
   */
  PatientTwin.prototype.draw = function (ctx, W, H, t, o, dt) {
    var key = Math.round(W / 40) + "x" + Math.round(H / 40) + ":" + o.density;
    if (key !== this.key) { this._build(W, H, o.density); this.key = key; }
    var ink = hexToRgb(o.colours.text), acc = hexToRgb(o.colours.accent), line = hexToRgb(o.colours.line);
    var ser = o.colours.series.map(hexToRgb);
    ctx.clearRect(0, 0, W, H);
    // fit the unit body box (x .3-.7, y .03-.95) into the canvas, leaving room for call-outs
    var S = Math.min(H / 0.98, W / 0.95);
    var ox = W / 2 - 0.5 * S, oy = (H - 0.95 * S) / 2 - 0.02 * S;
    var X = function (u) { return ox + u * S; }, Y = function (v) { return oy + v * S; };
    // technical grid
    ctx.strokeStyle = rgba(line, 0.55);
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (var gx = 0; gx <= 10; gx += 1) { var xx = Math.round(X(0.25 + gx * 0.05)) + 0.5; ctx.moveTo(xx, Y(0.02)); ctx.lineTo(xx, Y(0.96)); }
    for (var gy = 0; gy <= 18; gy += 1) { var yy = Math.round(Y(0.02 + gy * 0.0525)) + 0.5; ctx.moveTo(X(0.25), yy); ctx.lineTo(X(0.75), yy); }
    ctx.stroke();
    // rhythm from data (honest mapping: timing only)
    var hr = o.data.heart_rate && o.data.heart_rate.value, rr = o.data.resp_rate && o.data.resp_rate.value;
    if (!o.static) {
      if (hr) this.beat += dt * hr / 60;
      if (rr) this.breath += dt * rr / 60;
    }
    var beatPh = this.beat % 1, beatK = hr ? Math.exp(-beatPh * 7) : 0;
    var breathK = rr ? 0.5 - 0.5 * Math.cos(this.breath * 6.283) : 0;
    if (hr && !o.static && Math.floor(this.beat) !== this.lastBeat) {
      this.lastBeat = Math.floor(this.beat);
      for (var pi = 0; pi < PATHS.length; pi += 1) this.pulses.push({ path: pi, s: 0 });
    }
    // mesh
    var pts = this.pts, self = this;
    var pos = new Float32Array(pts.length * 2);
    for (var i = 0; i < pts.length; i += 1) {
      var p = pts[i];
      var jit = o.static ? 0 : 0.0016 * p.amp * o.intensity;
      var ux = p.ux + Math.sin(t * 0.9 + p.ph) * jit, uy = p.uy + Math.cos(t * 0.7 + p.ph) * jit;
      if (p.torso) ux = 0.5 + (ux - 0.5) * (1 + 0.035 * breathK);
      pos[2 * i] = X(ux); pos[2 * i + 1] = Y(uy);
    }
    ctx.strokeStyle = rgba(ink, 0.11);
    ctx.beginPath();
    this.links.forEach(function (l) { ctx.moveTo(pos[2 * l[0]], pos[2 * l[0] + 1]); ctx.lineTo(pos[2 * l[1]], pos[2 * l[1] + 1]); });
    ctx.stroke();
    // particles
    var rad = Math.max(0.8, S / 520);
    for (i = 0; i < pts.length; i += 1) {
      ctx.fillStyle = pts[i].edge ? rgba(ink, 0.78) : rgba(ink, 0.34);
      ctx.fillRect(pos[2 * i] - rad / 2, pos[2 * i + 1] - rad / 2, rad, rad);
    }
    // heart glow (accent, not a severity colour)
    var hx = X(ANCHORS.heart_rate[0]), hy = Y(ANCHORS.heart_rate[1]);
    if (hr) {
      var g = ctx.createRadialGradient(hx, hy, 0, hx, hy, S * (0.035 + 0.02 * beatK));
      g.addColorStop(0, rgba(acc, 0.55 * (0.4 + 0.6 * beatK)));
      g.addColorStop(1, rgba(acc, 0));
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(hx, hy, S * 0.06, 0, 6.283); ctx.fill();
    }
    // signal pathways
    ctx.lineWidth = Math.max(1, S / 700);
    PATHS.forEach(function (path) {
      ctx.strokeStyle = rgba(acc, 0.22);
      ctx.beginPath();
      path.forEach(function (q, k) { if (k) ctx.lineTo(X(q[0]), Y(q[1])); else ctx.moveTo(X(q[0]), Y(q[1])); });
      ctx.stroke();
    });
    this.pulses = this.pulses.filter(function (pu) {
      if (!o.static) pu.s += dt * 0.9;
      if (pu.s > 1) return false;
      var path = PATHS[pu.path], seg = (path.length - 1) * pu.s, k = Math.floor(seg), f = seg - k;
      var a = path[k], b = path[Math.min(k + 1, path.length - 1)];
      var px = X(a[0] + (b[0] - a[0]) * f), py = Y(a[1] + (b[1] - a[1]) * f);
      ctx.fillStyle = rgba(acc, 0.9 * (1 - pu.s));
      ctx.beginPath(); ctx.arc(px, py, Math.max(1.5, S / 260), 0, 6.283); ctx.fill();
      return true;
    });
    // call-outs
    var fs = Math.max(11, Math.round(S / 46));
    var labels = [
      { k: "temperature", name: "Temperature", side: -1, ly: 0.09, c: ser[2] },
      { k: "heart_rate", name: "Heart rate", side: 1, ly: 0.27, c: ser[0] },
      { k: "resp_rate", name: "Respiratory rate", side: -1, ly: 0.4, c: ser[3] },
      { k: "spo2", name: "SpO₂", side: 1, ly: 0.62, c: ser[1] },
    ];
    labels.forEach(function (L) {
      var an = ANCHORS[L.k], ax = X(an[0]), ay = Y(an[1]);
      // keep every call-out below the two lines of technical labels at the top
      var headerBottom = 10 + fs * 0.8 * 1.15 * 2 + 6;
      var lx = L.side < 0 ? X(0.27) : X(0.73), ly = Math.max(Y(L.ly), headerBottom + Math.round(fs * 1.25) + 6);
      lx = clamp(lx, 8, W - 8);
      ctx.strokeStyle = rgba(L.c, 0.75);
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(L.side < 0 ? ax - S * 0.03 : ax + S * 0.03, ly); ctx.lineTo(lx, ly); ctx.stroke();
      ctx.fillStyle = rgba(L.c, 1);
      ctx.beginPath(); ctx.arc(ax, ay, Math.max(2, S / 260), 0, 6.283); ctx.fill();
      var d = o.data[L.k];
      var val = d ? String(d.value) + " " + d.unit : "—";
      ctx.textAlign = L.side < 0 ? "right" : "left";
      ctx.textBaseline = "bottom";
      ctx.font = "600 " + Math.round(fs * 1.25) + "px " + o.mono;
      ctx.fillStyle = rgba(ink, 0.95);
      var tx = L.side < 0 ? lx - 4 : lx + 4;
      ctx.fillText(val, tx, ly - 2);
      ctx.font = "500 " + Math.round(fs * 0.85) + "px " + o.font;
      ctx.fillStyle = rgba(ink, 0.6);
      ctx.textBaseline = "top";
      ctx.fillText(L.name.toUpperCase(), tx, ly + 3);
    });
    // technical labels
    ctx.textAlign = "left"; ctx.textBaseline = "top";
    ctx.font = "600 " + Math.round(fs * 0.8) + "px " + o.mono;
    ctx.fillStyle = rgba(ink, 0.55);
    ctx.fillText("DIGITAL PATIENT · ABSTRACT VISUAL", 10, 10);
    ctx.fillText((o.sourceLabel || "no source").toUpperCase(), 10, 10 + fs * 1.15);
    ctx.textAlign = "right";
    ctx.fillText(hr ? "PULSE GLOW = DISPLAYED HR" : "NO HR DATA", W - 10, 10);
    ctx.fillText(rr ? "CHEST MOTION = DISPLAYED RR" : "NO RR DATA", W - 10, 10 + fs * 1.15);
  };

  // ----------------------------------------------------------------- ASCII
  var SPARK = "▁▂▃▄▅▆▇█";
  function AsciiPipeline() { this.t = 0; }
  /**
   * o: {colours, mono, density (0.8-1.4), contrast ('normal'|'high'), speed, paused, static,
   *     hardware: {connected:false}, engine:{state,rate,url}, app:{stream}, hrSeries:[numbers]}
   */
  AsciiPipeline.prototype.draw = function (ctx, W, H, t, o, dt) {
    var ink = hexToRgb(o.colours.text), acc = hexToRgb(o.colours.accent), dim = hexToRgb(o.colours.text3);
    var warn = hexToRgb(o.colours.warn), ok = hexToRgb(o.colours.ok);
    ctx.clearRect(0, 0, W, H);
    // the character grid is the font's own advance, so box lines join up
    var fsz = Math.max(10, Math.round(12.5 * o.density * Math.min(1.6, Math.max(0.8, W / 900))));
    ctx.font = "500 " + fsz + "px " + o.mono;
    var cw = ctx.measureText("M").width, ch = Math.round(fsz * 1.25);
    var cols = Math.floor(W / cw), rows = Math.floor(H / ch);
    ctx.textBaseline = "top"; ctx.textAlign = "left";
    var hi = o.contrast === "high";
    var C = function (c, a) { return rgba(c, hi ? Math.min(1, a * 1.5) : a); };
    function put(x, y, s, col, a) {   // one glyph per grid cell, so mixed fonts cannot drift
      ctx.fillStyle = C(col, a);
      var chars = Array.from(s);
      for (var q = 0; q < chars.length; q += 1) if (chars[q] !== " ") ctx.fillText(chars[q], (x + q) * cw, y * ch);
    }
    if (!o.static && !o.paused) this.t += dt * o.speed;
    var engineOk = o.engine.state === "connected";
    var stages = [
      { title: "SENSORS", lines: ["PPG HR/SpO₂", "temp probe", "resp sensor"], hw: true },
      { title: "ESP32", lines: ["ADC + I²C", "timestamp"], hw: true },
      { title: "PREPROCESS", lines: ["filter", "QC flags"], hw: true },
      { title: "WI-FI", lines: ["802.11 b/g/n", "LAN only"], hw: true },
      { title: "WEBSOCKET", lines: [o.engine.url ? o.engine.url.replace("ws://", "") : "127.0.0.1", "schema 0.1"], hw: false },
      { title: "MONITOR APP", lines: ["K! Hacks", o.app.stream], hw: false },
    ];
    var n = stages.length, perRow = cols >= n * 18 ? n : Math.ceil(n / 2);
    var boxW = Math.max(14, Math.floor((cols - 2) / perRow) - 4), boxH = 7;
    var rowsUsed = Math.ceil(n / perRow);
    var top = Math.max(1, Math.floor((rows - rowsUsed * (boxH + 3) - 3) / 2));
    var self = this;
    var packetsPerSec = engineOk ? Math.min(12, o.engine.rate || 1) : 0.6;
    stages.forEach(function (st, i) {
      var r = Math.floor(i / perRow), c = i % perRow;
      var x = 1 + c * (boxW + 4), y = top + r * (boxH + 3);
      var status, scol;
      if (st.hw) { status = o.hardware.connected ? "LIVE" : "SIMULATED"; scol = o.hardware.connected ? ok : warn; }
      else if (i === 4) { status = engineOk ? "CONNECTED" : (o.engine.state || "OFFLINE").toUpperCase(); scol = engineOk ? ok : warn; }
      else { status = "ACTIVE"; scol = ok; }
      var bc = st.hw && !o.hardware.connected ? dim : ink;
      put(x, y, "┌" + "─".repeat(boxW - 2) + "┐", bc, 0.85);
      for (var k = 1; k < boxH - 1; k += 1) { put(x, y + k, "│", bc, 0.85); put(x + boxW - 1, y + k, "│", bc, 0.85); }
      put(x, y + boxH - 1, "└" + "─".repeat(boxW - 2) + "┘", bc, 0.85);
      put(x + 2, y + 1, st.title.slice(0, boxW - 4), acc, 1);
      st.lines.forEach(function (ln, j) { put(x + 2, y + 2 + j, ln.slice(0, boxW - 4), ink, 0.75); });
      if (i === 0 && o.hrSeries && o.hrSeries.length > 2) {
        var s = o.hrSeries.slice(-(boxW - 4)), mn = Math.min.apply(null, s), mx = Math.max.apply(null, s);
        put(x + 2, y + 5, s.map(function (v) { return SPARK[Math.round((v - mn) / Math.max(1e-6, mx - mn) * 7)]; }).join(""), acc, 0.8);
      }
      put(x + 1, y + boxH, ("[" + status + "]").slice(0, boxW), scol, 1);
      // connector to next stage
      if (i < n - 1) {
        var sameRow = (i + 1) % perRow !== 0;
        if (sameRow) {
          var cx0 = x + boxW, cy = y + 3, len = 4;
          put(cx0, cy, "─".repeat(len - 1) + "▶", dim, 0.8);
          var ph = (self.t * packetsPerSec * 0.35 + i * 0.17) % 1;
          put(cx0 + Math.floor(ph * (len - 1)), cy, "●", st.hw && !o.hardware.connected ? warn : acc, 1);
        } else {
          var vx = x + Math.floor(boxW / 2), vy = y + boxH + 1, fx = 1 + Math.floor(boxW / 2);
          put(vx, vy, "\u2502", dim, 0.8);
          put(fx, vy + 1, "\u250c" + "\u2500".repeat(Math.max(0, vx - fx - 1)) + "\u2518", dim, 0.8);
          var php = (self.t * packetsPerSec * 0.35 + i * 0.17) % 1;
          put(vx - Math.floor(php * Math.max(1, vx - fx)), vy + 1, "\u25cf", warn, 1);
        }
      }
    });
    var foot = o.hardware.connected ? ["Physical sensor connected."] :
      ["SIMULATED HARDWARE PATH — no physical sensor is connected.", "Hardware stages are illustrative; WebSocket and app stages are real."];
    var fy = Math.min(rows - foot.length, top + rowsUsed * (boxH + 3) - 1);
    foot.forEach(function (ln, j) { put(1, fy + j, ln.slice(0, cols - 2), warn, 0.95); });
  };

  // ---------------------------------------------------------------- Dither
  var BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
  function DitherField(seed) { this.r = rng(seed || 7); this.bursts = []; this.buf = null; this.blobs = null; }
  DitherField.prototype.burst = function (x, y) { this.bursts.push({ x: x === undefined ? 0.5 : x, y: y === undefined ? 0.5 : y, age: 0 }); };
  DitherField.prototype.draw = function (ctx, W, H, t, o, dt) {
    var px = 4, bw = Math.max(8, Math.ceil(W / px)), bh = Math.max(8, Math.ceil(H / px));
    if (!this.buf || this.buf.width !== bw || this.buf.height !== bh) {
      this.buf = new OffscreenCanvasOrCanvas(bw, bh);
      var r = this.r;
      this.blobs = [0, 1, 2, 3].map(function () { return { x: r(), y: r(), sx: 0.02 + r() * 0.03, sy: 0.02 + r() * 0.03, ph: r() * 6.28, s: 0.18 + r() * 0.2 }; });
    }
    var bctx = this.buf.getContext("2d");
    var img = bctx.createImageData(bw, bh), d = img.data;
    var col = hexToRgb(o.colours.accent), alpha = Math.round(255 * clamp(o.alpha || 0.16, 0, 0.5));
    var tt = o.static ? 0 : t * (o.speed || 1);
    var blobs = this.blobs, bursts = this.bursts;
    if (!o.static) bursts.forEach(function (b) { b.age += dt; });
    this.bursts = bursts.filter(function (b) { return b.age < 1.6; });
    for (var y = 0; y < bh; y += 1) {
      for (var x = 0; x < bw; x += 1) {
        var u = x / bw, v = y / bh, f = 0;
        for (var k = 0; k < blobs.length; k += 1) {
          var b = blobs[k];
          var bx = b.x + Math.sin(tt * b.sx * 6.28 + b.ph) * 0.18, by = b.y + Math.cos(tt * b.sy * 6.28 + b.ph) * 0.18;
          var dd = ((u - bx) * (u - bx) + (v - by) * (v - by)) / (b.s * b.s);
          f += Math.exp(-dd);
        }
        for (k = 0; k < this.bursts.length; k += 1) {
          var bu = this.bursts[k], rad = bu.age * 0.9, dist = Math.hypot((u - bu.x) * bw / bh, v - bu.y);
          f += Math.exp(-Math.pow((dist - rad) / 0.05, 2)) * (1 - bu.age / 1.6) * 1.4;
        }
        f = f * (o.gain || 0.55) + (o.base || 0.1) * (1 - v);
        var thr = (BAYER[(y & 3) * 4 + (x & 3)] + 0.5) / 16;
        var i4 = (y * bw + x) * 4;
        if (f > thr) { d[i4] = col[0]; d[i4 + 1] = col[1]; d[i4 + 2] = col[2]; d[i4 + 3] = alpha; }
      }
    }
    bctx.putImageData(img, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(this.buf, 0, 0, bw * px, bh * px);
  };
  function OffscreenCanvasOrCanvas(w, h) {
    if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h);
    var c = document.createElement("canvas"); c.width = w; c.height = h; return c;
  }

  // ---------------------------------------------------------- Scenario rule
  function scenarioCurves(scenario) {
    var P = PreviewSim.PROFILES, T = PreviewSim.TRANSITION_SECONDS, tgt = PreviewSim.DETERIORATING_TARGETS;
    return P.map(function (p) {
      var a = p.baseline, b = p.baseline;
      if (scenario === "deteriorating") b = tgt[p.name];
      if (scenario === "recovering") { a = tgt[p.name]; b = p.baseline; }
      var pts = [];
      for (var s = 0; s <= 150; s += 3) pts.push([s, a + PreviewSim.smoothstep(s / T) * (b - a)]);
      return { name: p.name, min: p.minimum, max: p.maximum, pts: pts };
    });
  }
  function drawScenario(ctx, W, H, scenario, colours, active) {
    ctx.clearRect(0, 0, W, H);
    var ink = hexToRgb(colours.text), ser = colours.series.map(hexToRgb), line = hexToRgb(colours.line);
    var T = PreviewSim.TRANSITION_SECONDS, pad = 4;
    var xT = pad + (W - 2 * pad) * (T / 150);
    ctx.strokeStyle = rgba(line, 1);
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(Math.round(xT) + 0.5, pad); ctx.lineTo(Math.round(xT) + 0.5, H - pad); ctx.stroke();
    ctx.setLineDash([]);
    scenarioCurves(scenario).forEach(function (c, i) {
      ctx.strokeStyle = rgba(ser[i], active ? 0.95 : 0.6);
      ctx.lineWidth = active ? 2 : 1.5;
      ctx.beginPath();
      c.pts.forEach(function (q, k) {
        var x = pad + (W - 2 * pad) * q[0] / 150;
        var y = H - pad - (H - 2 * pad) * ((q[1] - c.min) / (c.max - c.min));
        if (k) ctx.lineTo(x, y); else ctx.moveTo(x, y);
      });
      ctx.stroke();
    });
    ctx.fillStyle = rgba(ink, 0.5);
  }

  window.SimVisuals = {
    PatientTwin: PatientTwin, AsciiPipeline: AsciiPipeline, DitherField: DitherField,
    scenarioCurves: scenarioCurves, drawScenario: drawScenario, sdBody: sdBody, ANCHORS: ANCHORS,
  };
})();
