/*
 * Visual Lab effects (decorative only; never used to show clinical values).
 *
 *   exploded  - Explosive View: an exploded view of an illustrative wearable
 *               sensor module; layers separate and re-assemble with eased,
 *               restrained motion and leader-line labels.
 *   particles - Particle Portrait: a head-and-shoulders silhouette sampled into
 *               particles that settle onto it, drift gently and move away from
 *               the pointer.
 *   ascii     - ASCII Animation: a real-time shaded 3D torus rasterised into a
 *               character grid (luminance ramp), not an image.
 *   dither    - Dither Explosion: radial particle bursts rendered into a small
 *               buffer, ordered-dithered (Bayer 4x4) to a 4-colour palette and
 *               scaled up with crisp pixels.
 *
 * Performance rules: Canvas 2D only (no WebGL context churn), internal
 * resolution capped, frame rate capped at 30 fps, rendering stops when the
 * canvas is off-screen or the window is hidden, and a single static frame is
 * drawn when reduced motion is on.
 */
(function () {
  "use strict";

  function hexToRgb(hex) {
    var n = parseInt(hex.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function mix(a, b, t) { return a.map(function (v, i) { return Math.round(v + (b[i] - v) * t); }); }
  function rgb(c, a) { return a === undefined ? "rgb(" + c.join(",") + ")" : "rgba(" + c.join(",") + "," + a + ")"; }
  function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  // -------------------------------------------------------------- exploded
  function Exploded() {}
  Exploded.prototype.draw = function (ctx, W, H, t, o) {
    var bg = hexToRgb(o.colours.bg), cols = o.colours.series.map(hexToRgb), ink = hexToRgb(o.colours.text);
    ctx.fillStyle = o.colours.bg; ctx.fillRect(0, 0, W, H);
    // Cycle: exploded hold -> assemble -> assembled hold -> explode. Starts exploded.
    var cycle = 9 / (0.4 + o.speed * 1.6);
    var ph = ((t / cycle) + 0.05) % 1;
    var e = ph < 0.4 ? 1 : ph < 0.55 ? 1 - ease((ph - 0.4) / 0.15) : ph < 0.75 ? 0 : ph < 0.9 ? ease((ph - 0.75) / 0.15) : 1;
    if (o.static) e = 1;
    var scale = Math.min(W / 360, H / 250);
    var gap = (8 + 30 * o.intensity) * e * scale;
    var R = 92 * scale;
    var cx = o.small ? W * 0.5 : W * 0.4;
    var fs = Math.max(11, Math.round(12 * Math.min(1.4, scale)));
    if (!o.small) {
      // Keep the label column inside the canvas: shift the model left if needed.
      ctx.font = "500 " + fs + "px " + o.font;
      var widest = ["Top cover", "Optical window (PPG)", "Main board (ESP32)", "Battery", "Base with skin contact"]
        .reduce(function (m, n) { return Math.max(m, ctx.measureText(n).width); }, 0);
      var room = W - 16 - widest - 34 * scale - R;
      if (cx > room) cx = Math.max(R + 12, room);
    }
    var shell = mix(bg, ink, 0.32), shellDark = mix(bg, ink, 0.16);
    var layers = [
      { name: "Top cover", h: 7, w: 1.0, top: shell, side: shellDark },
      { name: "Optical window (PPG)", h: 3, w: 0.36, top: mix(cols[1 % cols.length], [255, 255, 255], 0.35), side: cols[1 % cols.length], alpha: 0.8 },
      { name: "Main board (ESP32)", h: 4, w: 0.9, top: mix(cols[0], bg, 0.25), side: mix(cols[0], bg, 0.55), pcb: true },
      { name: "Battery", h: 10, w: 0.72, top: mix(cols[2 % cols.length], [255, 255, 255], 0.1), side: mix(cols[2 % cols.length], bg, 0.45), cell: true },
      { name: "Base with skin contact", h: 7, w: 1.0, top: shell, side: shellDark },
    ];
    var total = layers.reduce(function (a, l) { return a + l.h * scale; }, 0) + gap * (layers.length - 1);
    var y = H * 0.52 - total / 2;
    // Assembly axis (dashed), behind the parts.
    ctx.save();
    ctx.setLineDash([4 * scale, 5 * scale]);
    ctx.strokeStyle = rgb(ink, 0.18 * (0.3 + e));
    ctx.beginPath(); ctx.moveTo(cx, y - 24 * scale); ctx.lineTo(cx, y + total + 30 * scale); ctx.stroke();
    ctx.restore();
    // Soft ground shadow.
    var g = ctx.createRadialGradient(cx, y + total + 18 * scale, 1, cx, y + total + 18 * scale, R * 1.2);
    g.addColorStop(0, rgb([0, 0, 0], 0.35)); g.addColorStop(1, rgb([0, 0, 0], 0));
    ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(cx, y + total + 18 * scale, R * 1.2, R * 0.3, 0, 0, Math.PI * 2); ctx.fill();
    var anchors = [];
    for (var i = 0; i < layers.length; i += 1) {
      var L = layers[i], th = L.h * scale, rx = R * L.w, ry = rx * 0.36, a = L.alpha || 1;
      ctx.fillStyle = rgb(L.side, a);
      ctx.beginPath();
      ctx.ellipse(cx, y + th, rx, ry, 0, 0, Math.PI);
      ctx.lineTo(cx - rx, y);
      ctx.ellipse(cx, y, rx, ry, 0, Math.PI, 0, true);
      ctx.closePath(); ctx.fill();
      ctx.fillStyle = rgb(L.top, a);
      ctx.beginPath(); ctx.ellipse(cx, y, rx, ry, 0, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = rgb(ink, 0.14); ctx.lineWidth = 1; ctx.stroke();
      if (L.pcb) {
        ctx.fillStyle = rgb(mix(L.side, [0, 0, 0], 0.4), 0.95);
        ctx.save(); ctx.translate(cx, y); ctx.scale(1, 0.36);
        ctx.fillRect(-rx * 0.3, -rx * 0.22, rx * 0.34, rx * 0.34);
        ctx.fillRect(rx * 0.16, -rx * 0.05, rx * 0.22, rx * 0.16);
        ctx.fillRect(-rx * 0.62, rx * 0.1, rx * 0.16, rx * 0.1);
        ctx.restore();
      }
      if (L.cell) {
        ctx.strokeStyle = rgb(mix(L.top, [0, 0, 0], 0.35), 0.8);
        ctx.beginPath(); ctx.ellipse(cx, y, rx * 0.55, ry * 0.55, 0, 0, Math.PI * 2); ctx.stroke();
      }
      if (i === 1) {
        ctx.fillStyle = rgb([255, 255, 255], 0.45);
        ctx.beginPath(); ctx.ellipse(cx - rx * 0.25, y - ry * 0.25, rx * 0.22, ry * 0.15, 0, 0, Math.PI * 2); ctx.fill();
      }
      anchors.push({ x: cx + rx, y: y + th / 2, name: L.name });
      y += th + gap;
    }
    if (!o.small && e > 0.35) {
      var la = Math.min(1, (e - 0.35) / 0.4);
      ctx.font = "500 " + fs + "px " + o.font;
      ctx.textBaseline = "middle";
      var lx = cx + R + 34 * scale;
      anchors.forEach(function (an) {
        ctx.strokeStyle = rgb(ink, 0.35 * la);
        ctx.beginPath(); ctx.moveTo(an.x + 6, an.y); ctx.lineTo(lx - 8, an.y); ctx.stroke();
        ctx.fillStyle = rgb(ink, 0.5 * la);
        ctx.beginPath(); ctx.arc(an.x + 6, an.y, 2.5, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = rgb(ink, 0.88 * la);
        ctx.fillText(an.name, lx, an.y);
      });
      ctx.fillStyle = rgb(ink, 0.45 * la);
      ctx.font = "500 " + Math.max(11, fs - 1) + "px " + o.font;
      ctx.textBaseline = "top";
      ctx.fillText("Illustrative concept, not a real design", 14, 12);
    }
  };

  // ------------------------------------------------------------- particles
  function Particles() { this.pts = null; this.key = ""; this.pointer = null; }
  Particles.prototype._targets = function (W, H, density) {
    var off = document.createElement("canvas");
    var S = 160;
    off.width = S; off.height = S;
    var c = off.getContext("2d");
    c.fillStyle = "#fff";
    c.beginPath(); c.ellipse(80, 58, 30, 37, 0, 0, Math.PI * 2); c.fill();          // head
    c.fillRect(70, 88, 20, 16);                                                        // neck
    c.beginPath(); c.moveTo(18, 160); c.bezierCurveTo(22, 112, 52, 100, 80, 100);       // shoulders
    c.bezierCurveTo(108, 100, 138, 112, 142, 160); c.closePath(); c.fill();
    var data = c.getImageData(0, 0, S, S).data;
    var step = Math.max(2, Math.round(5 - density * 3));
    var out = [];
    var sc = Math.min(W, H) / S * 0.92, ox = (W - S * sc) / 2, oy = (H - S * sc) / 2 + H * 0.02;
    for (var yy = 0; yy < S; yy += step) {
      for (var xx = 0; xx < S; xx += step) {
        if (data[(yy * S + xx) * 4 + 3] > 128) out.push([ox + xx * sc, oy + yy * sc, yy / S]);
      }
    }
    return out;
  };
  Particles.prototype.draw = function (ctx, W, H, t, o, dt) {
    var key = W + "x" + H + ":" + o.intensity.toFixed(2);
    if (key !== this.key) {
      this.key = key;
      var tg = this._targets(W, H, o.intensity);
      this.pts = tg.map(function (p) {
        var a = Math.random() * Math.PI * 2, r = Math.min(W, H) * (0.08 + Math.random() * 0.25);
        return { tx: p[0], ty: p[1], g: p[2], x: p[0] + Math.cos(a) * r, y: p[1] + Math.sin(a) * r, vx: 0, vy: 0, ph: Math.random() * 6.28, s: 0.7 + Math.random() * 0.8, a: 0.55 + Math.random() * 0.45 };
      });
      if (o.static) this.pts.forEach(function (p) { p.x = p.tx; p.y = p.ty; });
    }
    var bg = o.colours.bg, cols = o.colours.series.map(hexToRgb);
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    var k = 0.06 + o.speed * 0.06, damp = 0.8, drift = 0.6 + o.speed;
    var ptr = this.pointer;
    var size = Math.max(1.4, Math.min(W, H) / 200);
    for (var i = 0; i < this.pts.length; i += 1) {
      var p = this.pts[i];
      if (!o.static) {
        var wx = p.tx + Math.sin(t * drift + p.ph) * 1.6, wy = p.ty + Math.cos(t * drift * 0.8 + p.ph) * 1.6;
        p.vx = (p.vx + (wx - p.x) * k) * damp;
        p.vy = (p.vy + (wy - p.y) * k) * damp;
        if (ptr) {
          var dx = p.x - ptr.x, dy = p.y - ptr.y, d2 = dx * dx + dy * dy;
          if (d2 < 3600) { var f = (3600 - d2) / 3600 * 3; p.vx += dx / Math.sqrt(d2 + 1) * f; p.vy += dy / Math.sqrt(d2 + 1) * f; }
        }
        p.x += p.vx; p.y += p.vy;
      }
      var c = mix(cols[0], cols[1 % cols.length], p.g);
      ctx.fillStyle = rgb(c, p.a);
      ctx.fillRect(p.x, p.y, size * p.s, size * p.s);
    }
  };

  // ----------------------------------------------------------------- ascii
  var RAMP = " .,:;-=+*#%@";
  function Ascii() {}
  Ascii.prototype.draw = function (ctx, W, H, t, o) {
    var bg = o.colours.bg, col = hexToRgb(o.colours.series[0]), col2 = hexToRgb(o.colours.series[1 % o.colours.series.length]);
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    var cell = o.small ? 7 : Math.round(15 - o.intensity * 6); // finer grid = more detail
    var cw = cell * 0.62, cols = Math.floor(W / cw), rows = Math.floor(H / cell);
    var A = (o.static ? 0.9 : t * (0.5 + o.speed * 1.5)), B = A * 0.55;
    var cA = Math.cos(A), sA = Math.sin(A), cB = Math.cos(B), sB = Math.sin(B);
    var zbuf = new Float32Array(cols * rows), lum = new Float32Array(cols * rows);
    var R1 = 1, R2 = 2.1, K2 = 5.5, K1 = Math.min(cols * 0.62, rows) * K2 * 0.34 / (R1 + R2) * 1.6;
    for (var th = 0; th < 6.283; th += 0.07) {
      var ct = Math.cos(th), st = Math.sin(th);
      for (var ph = 0; ph < 6.283; ph += 0.025) {
        var cp = Math.cos(ph), sp = Math.sin(ph);
        var cx = R2 + R1 * ct, cy = R1 * st;
        var x = cx * (cB * cp + sA * sB * sp) - cy * cA * sB;
        var y = cx * (sB * cp - sA * cB * sp) + cy * cA * cB;
        var z = K2 + cA * cx * sp + cy * sA;
        var ooz = 1 / z;
        var xp = Math.floor(cols / 2 + K1 * ooz * x / 0.62 * 0.5), yp = Math.floor(rows / 2 - K1 * ooz * y * 0.5);
        if (xp < 0 || yp < 0 || xp >= cols || yp >= rows) continue;
        var L = cp * ct * sB - cA * ct * sp - sA * st + cB * (cA * st - ct * sA * sp);
        var idx = xp + yp * cols;
        if (ooz > zbuf[idx]) { zbuf[idx] = ooz; lum[idx] = L; }
      }
    }
    ctx.font = "500 " + cell + "px " + o.mono;
    ctx.textBaseline = "top";
    for (var r = 0; r < rows; r += 1) {
      for (var c = 0; c < cols; c += 1) {
        var i = c + r * cols;
        if (!zbuf[i]) continue;
        var l = Math.max(0, lum[i]) / 1.42;
        var ch = RAMP[Math.max(1, Math.min(RAMP.length - 1, Math.round(l * (RAMP.length - 1))))];
        ctx.fillStyle = rgb(mix(col2, col, l), 0.35 + l * 0.65);
        ctx.fillText(ch, c * cw, r * cell);
      }
    }
  };

  // ---------------------------------------------------------------- dither
  var BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
  function Dither() { this.parts = []; this.buf = null; this.acc = null; this.lastBurst = -10; }
  Dither.prototype.draw = function (ctx, W, H, t, o, dt) {
    var bw = o.small ? 96 : 200, bh = Math.max(40, Math.round(bw * H / W));
    if (!this.acc || this.acc.length !== bw * bh) { this.acc = new Float32Array(bw * bh); this.buf = new ImageData(bw, bh); this.parts = []; }
    var acc = this.acc;
    var interval = 2.6 / (0.4 + o.speed * 1.6);
    if (o.static && !this.parts.length) { this._burst(bw, bh, o); for (var s = 0; s < 18; s += 1) this._step(bw, bh, 1 / 30, acc, o); }
    if (!o.static && t - this.lastBurst > interval) { this.lastBurst = t; this._burst(bw, bh, o); }
    if (!o.static) this._step(bw, bh, Math.min(0.05, dt || 1 / 30), acc, o);
    var pal = [hexToRgb(o.colours.bg)].concat(o.colours.series.slice(0, 3).map(hexToRgb));
    var d = this.buf.data;
    for (var y = 0; y < bh; y += 1) {
      for (var x = 0; x < bw; x += 1) {
        var i = x + y * bw;
        var v = Math.min(1, acc[i]) * (pal.length - 1);
        var thr = BAYER[(x & 3) + ((y & 3) << 2)] / 16;
        var lvl = Math.min(pal.length - 1, Math.floor(v + thr));
        var c = pal[lvl], j = i * 4;
        d[j] = c[0]; d[j + 1] = c[1]; d[j + 2] = c[2]; d[j + 3] = 255;
      }
    }
    var off = this._off || (this._off = document.createElement("canvas"));
    off.width = bw; off.height = bh;
    off.getContext("2d").putImageData(this.buf, 0, 0);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(off, 0, 0, W, H);
  };
  Dither.prototype._burst = function (bw, bh, o) {
    var n = Math.round(120 + o.intensity * 520), cx = bw * (0.3 + Math.random() * 0.4), cy = bh * (0.35 + Math.random() * 0.3);
    for (var i = 0; i < n; i += 1) {
      var a = Math.random() * Math.PI * 2, sp = (10 + Math.random() * 60) * (0.5 + o.intensity);
      this.parts.push({ x: cx, y: cy, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 1 });
    }
    if (this.parts.length > 2500) this.parts.splice(0, this.parts.length - 2500);
  };
  Dither.prototype._step = function (bw, bh, dt, acc, o) {
    for (var k = 0; k < acc.length; k += 1) acc[k] *= 0.9;
    var keep = [];
    for (var i = 0; i < this.parts.length; i += 1) {
      var p = this.parts[i];
      p.vx *= 0.97; p.vy = p.vy * 0.97 + 6 * dt;
      p.x += p.vx * dt; p.y += p.vy * dt;
      p.life -= dt * 0.45;
      if (p.life <= 0 || p.x < 0 || p.y < 0 || p.x >= bw || p.y >= bh) continue;
      var idx = (p.x | 0) + (p.y | 0) * bw;
      acc[idx] += 0.55 * p.life;
      keep.push(p);
    }
    this.parts = keep;
  };

  var EFFECTS = {
    exploded: { name: "Explosive View", text: "Exploded view of an illustrative wearable sensor module; layers separate and re-assemble.", make: function () { return new Exploded(); } },
    particles: { name: "Particle Portrait", text: "A portrait silhouette built from particles that settle, drift and avoid the pointer.", make: function () { return new Particles(); } },
    ascii: { name: "ASCII Animation", text: "A shaded 3D torus rendered live into a character grid.", make: function () { return new Ascii(); } },
    dither: { name: "Dither Explosion", text: "Particle bursts, ordered-dithered to a four-colour palette.", make: function () { return new Dither(); } },
  };

  /**
   * Runs one effect on one canvas. Paced to <= fps, stops when off-screen or
   * the window is hidden, draws one still frame for reduced motion.
   */
  function Runner(canvas, mode, getOptions, opts) {
    this.canvas = canvas;
    this.mode = mode;
    this.effect = EFFECTS[mode].make();
    this.getOptions = getOptions;
    this.fps = (opts && opts.fps) || 30;
    this.small = !!(opts && opts.small);
    this.maxScale = (opts && opts.maxScale) || 1;
    this.visible = true;
    this.running = false;
    this.raf = null;
    this.t = 0;
    this.last = 0;
    this.frames = 0;
    var self = this;
    if (typeof IntersectionObserver !== "undefined") {
      this.io = new IntersectionObserver(function (es) { self.visible = es[0].isIntersecting; self._kick(); });
      this.io.observe(canvas);
    }
    this._onVis = function () { self._kick(); };
    document.addEventListener("visibilitychange", this._onVis);
    canvas.addEventListener("pointermove", function (e) {
      if (!self.effect.pointer && self.mode !== "particles") return;
      var r = canvas.getBoundingClientRect();
      self.effect.pointer = { x: (e.clientX - r.left) * self._scale(), y: (e.clientY - r.top) * self._scale() };
    });
    canvas.addEventListener("pointerleave", function () { self.effect.pointer = null; });
  }
  Runner.prototype._scale = function () { return Math.min(window.devicePixelRatio || 1, this.maxScale); };
  Runner.prototype._options = function (still) {
    var o = this.getOptions();
    o.small = this.small;
    o.static = still;
    return o;
  };
  Runner.prototype.frame = function (still) {
    var r = this.canvas.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return;
    var s = this._scale();
    var W = Math.round(r.width * s), H = Math.round(r.height * s);
    if (this.canvas.width !== W || this.canvas.height !== H) { this.canvas.width = W; this.canvas.height = H; }
    var ctx = this.canvas.getContext("2d");
    this.effect.draw(ctx, W, H, this.t, this._options(still), 1 / this.fps);
    this.frames += 1;
  };
  Runner.prototype.start = function () { this.running = true; this._kick(); };
  Runner.prototype.stop = function () { this.running = false; cancelAnimationFrame(this.raf); this.raf = null; };
  Runner.prototype.destroy = function () {
    this.stop();
    if (this.io) this.io.disconnect();
    document.removeEventListener("visibilitychange", this._onVis);
  };
  Runner.prototype._kick = function () {
    var self = this;
    var still = Theme.reducedMotion();
    if (!this.running || !this.visible || document.hidden) { cancelAnimationFrame(this.raf); this.raf = null; return; }
    if (still) { cancelAnimationFrame(this.raf); this.raf = null; this.frame(true); return; }
    if (this.raf) return;
    var loop = function (ts) {
      self.raf = null;
      if (!self.running || !self.visible || document.hidden || Theme.reducedMotion()) { self._kick(); return; }
      if (ts - self.last >= 1000 / self.fps - 1) {
        var dt = self.last ? Math.min(0.1, (ts - self.last) / 1000) : 1 / self.fps;
        self.last = ts;
        self.t += dt;
        self.frame(false);
      }
      self.raf = requestAnimationFrame(loop);
    };
    this.raf = requestAnimationFrame(loop);
  };

  window.Effects = { EFFECTS: EFFECTS, Runner: Runner, MODES: Object.keys(EFFECTS) };
})();
