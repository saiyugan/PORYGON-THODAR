/*
 * TimeChart: a small, dependency-free canvas time-series chart.
 *   - y axis with "nice" ticks and the unit in the axis title
 *   - x axis in seconds before the newest sample of the stream ("−60 s ... now")
 *   - grid lines, gaps drawn as gaps (null points), min/max decimation per pixel
 *   - hover crosshair + tooltip (value, unit, time offset)
 *   - empty state text when there is nothing to draw
 * Colours come from CSS variables at draw time, so theme switches apply
 * immediately. Text uses the app font; nothing is drawn smaller than 11 px.
 */
(function () {
  "use strict";
  var h = DOM.h;

  function niceStep(span, target) {
    var raw = span / Math.max(1, target);
    var pow = Math.pow(10, Math.floor(Math.log10(raw)));
    var n = raw / pow;
    return (n < 1.5 ? 1 : n < 3 ? 2 : n < 7 ? 5 : 10) * pow;
  }

  function TimeChart(container, opts) {
    this.opts = opts;
    this.el = h("div", { class: "chart", style: { height: (opts.height || 220) + "px" } });
    this.canvas = h("canvas", { role: "img", "aria-label": opts.ariaLabel || opts.title || "chart" });
    this.tip = h("div", { class: "chart-tip", hidden: true });
    this.emptyEl = h("div", { class: "chart-empty", hidden: true });
    DOM.append(this.el, [this.canvas, this.tip, this.emptyEl]);
    container.appendChild(this.el);
    this.hover = null;
    var self = this;
    this.canvas.addEventListener("mousemove", function (e) {
      var r = self.canvas.getBoundingClientRect();
      self.hover = { x: e.clientX - r.left, y: e.clientY - r.top };
      self.draw();
    });
    this.canvas.addEventListener("mouseleave", function () { self.hover = null; self.tip.hidden = true; self.draw(); });
    if (typeof ResizeObserver !== "undefined") {
      new ResizeObserver(function () { self.draw(); }).observe(this.el);
    }
  }

  TimeChart.prototype.setOptions = function (patch) {
    Object.keys(patch).forEach(function (k) { this.opts[k] = patch[k]; }, this);
    this.draw();
  };

  TimeChart.prototype.draw = function () {
    var o = this.opts;
    var rect = this.el.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    var dpr = window.devicePixelRatio || 1;
    var W = Math.round(rect.width), H = Math.round(rect.height);
    if (this.canvas.width !== W * dpr || this.canvas.height !== H * dpr) {
      this.canvas.width = W * dpr;
      this.canvas.height = H * dpr;
    }
    var ctx = this.canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    var cs = getComputedStyle(this.el);
    var css = function (n) { return cs.getPropertyValue(n).trim(); };
    var fontUI = css("--font-ui");
    var cText3 = css("--text-3"), cText2 = css("--text-2"), cGrid = css("--grid"), cGridStrong = css("--grid-strong");

    var now = o.now();
    var range = o.rangeMs;
    var t0 = now - range;
    // Collect visible points per series.
    var all = [];
    var seriesPts = o.series.map(function (s) {
      var pts = (o.getPoints(s.key) || []).filter(function (p) { return p.t >= t0 - 1000; });
      pts.forEach(function (p) { if (p.v !== null) all.push(p.v); });
      return pts;
    });

    var padL = 52, padR = 14, padT = 16, padB = 30;
    var plotW = W - padL - padR, plotH = H - padT - padB;

    if (!all.length) {
      this.emptyEl.hidden = false;
      this.emptyEl.textContent = o.emptyText ? o.emptyText() : "No data yet";
      this._drawFrame(ctx, padL, padT, plotW, plotH, cGridStrong);
      return;
    }
    this.emptyEl.hidden = true;

    var lo = Math.min.apply(null, all), hi = Math.max.apply(null, all);
    var minSpan = o.minSpan || 1;
    if (hi - lo < minSpan) { var mid = (hi + lo) / 2; lo = mid - minSpan / 2; hi = mid + minSpan / 2; }
    var step = niceStep(hi - lo, Math.max(2, Math.floor(plotH / 44)));
    lo = Math.floor(lo / step) * step;
    hi = Math.ceil(hi / step) * step;
    var y = function (v) { return padT + plotH - ((v - lo) / (hi - lo)) * plotH; };
    var x = function (t) { return padL + ((t - t0) / range) * plotW; };

    // Grid + y labels.
    ctx.font = "500 11px " + fontUI;
    ctx.textBaseline = "middle";
    ctx.textAlign = "right";
    var decimals = step < 1 ? (step < 0.1 ? 2 : 1) : 0;
    for (var v = lo; v <= hi + step / 2; v += step) {
      var yy = Math.round(y(v)) + 0.5;
      ctx.strokeStyle = cGrid;
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(padL, yy); ctx.lineTo(padL + plotW, yy); ctx.stroke();
      ctx.fillStyle = cText3;
      ctx.fillText(v.toFixed(decimals), padL - 8, yy);
    }
    // x ticks (seconds before newest sample).
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    var xStep = niceStep(range / 1000, Math.max(3, Math.floor(plotW / 110))) * 1000;
    for (var s = 0; s <= range + 1; s += xStep) {
      var xx = Math.round(x(now - s)) + 0.5;
      ctx.strokeStyle = cGrid;
      ctx.beginPath(); ctx.moveTo(xx, padT); ctx.lineTo(xx, padT + plotH); ctx.stroke();
      ctx.fillStyle = cText3;
      var label = s === 0 ? "now" : "−" + fmtSeconds(s / 1000);
      ctx.fillText(label, Math.min(Math.max(xx, padL + 14), padL + plotW - 14), padT + plotH + 8);
    }
    this._drawFrame(ctx, padL, padT, plotW, plotH, cGridStrong);
    // Axis title (unit).
    if (o.yTitle) {
      ctx.save();
      ctx.translate(12, padT + plotH / 2);
      ctx.rotate(-Math.PI / 2);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = cText2;
      ctx.font = "600 11px " + fontUI;
      ctx.fillText(o.yTitle, 0, 0);
      ctx.restore();
    }

    // Series (decimated: min/max per pixel column).
    ctx.save();
    ctx.beginPath();
    ctx.rect(padL, padT - 2, plotW, plotH + 4);
    ctx.clip();
    o.series.forEach(function (s, i) {
      var pts = seriesPts[i];
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.width || 1.75;
      ctx.lineJoin = "round";
      ctx.setLineDash(s.dash || []);
      ctx.beginPath();
      var pen = false, col = null, cmin = 0, cmax = 0, last = null;
      function flush() {
        if (col === null) return;
        if (!pen) { ctx.moveTo(col, y(cmin)); pen = true; } else { ctx.lineTo(col, y(cmin)); }
        if (cmax !== cmin) ctx.lineTo(col, y(cmax));
        ctx.lineTo(col, y(last));
      }
      for (var k = 0; k < pts.length; k += 1) {
        var p = pts[k];
        if (p.v === null) { flush(); col = null; pen = false; continue; }
        var c = Math.round(x(p.t));
        if (c !== col) { flush(); col = c; cmin = cmax = p.v; }
        else { cmin = Math.min(cmin, p.v); cmax = Math.max(cmax, p.v); }
        last = p.v;
      }
      flush();
      ctx.stroke();
    });
    ctx.restore();
    ctx.setLineDash([]);

    // Hover.
    if (this.hover && this.hover.x >= padL && this.hover.x <= padL + plotW) {
      var ht = t0 + ((this.hover.x - padL) / plotW) * range;
      ctx.strokeStyle = cGridStrong;
      ctx.beginPath(); ctx.moveTo(Math.round(this.hover.x) + 0.5, padT); ctx.lineTo(Math.round(this.hover.x) + 0.5, padT + plotH); ctx.stroke();
      var lines = [];
      o.series.forEach(function (s, i) {
        var best = null;
        seriesPts[i].forEach(function (p) {
          if (p.v === null) return;
          if (!best || Math.abs(p.t - ht) < Math.abs(best.t - ht)) best = p;
        });
        if (best && Math.abs(best.t - ht) < range / 60 + 1500) {
          lines.push({ s: s, p: best });
          ctx.fillStyle = s.color;
          ctx.beginPath(); ctx.arc(x(best.t), y(best.v), 3.5, 0, Math.PI * 2); ctx.fill();
        }
      });
      if (lines.length) {
        DOM.clear(this.tip);
        DOM.append(this.tip, DOM.h("div", { class: "faint", text: "−" + fmtSeconds(Math.max(0, now - lines[0].p.t) / 1000) + " before newest sample" }));
        lines.forEach(function (l) {
          DOM.append(this.tip, DOM.h("div", null, [
            DOM.h("b", { class: "num", text: l.p.v.toFixed(o.decimals || 0) + " " + (o.unitLabel || "") }),
            DOM.h("span", { class: "faint", text: "  " + l.s.label }),
          ]));
        }, this);
        this.tip.hidden = false;
        var tw = this.tip.offsetWidth, th = this.tip.offsetHeight;
        var left = this.hover.x + 14;
        if (left + tw > W - 4) left = this.hover.x - tw - 14;
        var top = Math.max(4, Math.min(H - th - 4, this.hover.y - th / 2));
        this.tip.style.left = left + "px";
        this.tip.style.top = top + "px";
      } else {
        this.tip.hidden = true;
      }
    }
  };

  TimeChart.prototype._drawFrame = function (ctx, x, y, w, hgt, colour) {
    ctx.strokeStyle = colour;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x + 0.5, y); ctx.lineTo(x + 0.5, y + hgt + 0.5); ctx.lineTo(x + w, y + hgt + 0.5);
    ctx.stroke();
  };

  function fmtSeconds(s) {
    if (s < 60) return Math.round(s) + " s";
    var m = Math.floor(s / 60), r = Math.round(s % 60);
    return r ? m + " min " + r + " s" : m + " min";
  }

  /** Tiny line (no axes) for readouts. */
  function Sparkline(container) {
    this.canvas = DOM.h("canvas", { "aria-hidden": "true" });
    container.appendChild(this.canvas);
  }
  Sparkline.prototype.draw = function (points, colour, now, rangeMs) {
    var c = this.canvas;
    var r = c.getBoundingClientRect();
    if (r.width < 4) return;
    var dpr = window.devicePixelRatio || 1;
    var W = Math.round(r.width), H = Math.round(r.height);
    if (c.width !== W * dpr) { c.width = W * dpr; c.height = H * dpr; }
    var ctx = c.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    var t0 = now - rangeMs;
    var pts = points.filter(function (p) { return p.t >= t0 && p.v !== null; });
    if (pts.length < 2) return;
    var lo = Infinity, hi = -Infinity;
    pts.forEach(function (p) { lo = Math.min(lo, p.v); hi = Math.max(hi, p.v); });
    if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
    ctx.strokeStyle = colour;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    var prevCol = null;
    pts.forEach(function (p, i) {
      var px = ((p.t - t0) / rangeMs) * W, py = 3 + (H - 6) * (1 - (p.v - lo) / (hi - lo));
      var colN = Math.round(px);
      if (i === 0) ctx.moveTo(px, py);
      else if (colN !== prevCol) ctx.lineTo(px, py);
      prevCol = colN;
    });
    ctx.stroke();
  };

  window.Charts = { TimeChart: TimeChart, Sparkline: Sparkline, fmtSeconds: fmtSeconds };
})();
