/*
 * K! Hacks Dashboard v0.1 - a small canvas line chart with no dependencies.
 *
 * It draws one measurement over the last 60 seconds. The x axis is "seconds
 * ago" (0 = now, at the right edge). The y axis scales to the data in view,
 * with a minimum span so that tiny random wobbles are not blown up to fill
 * the whole chart. Grid lines sit on round values (steps of 1, 2 or 5
 * times a power of ten). The unit is printed in the panel caption above the
 * chart. There are no threshold lines or coloured zones: the chart
 * shows the values as they arrived, nothing more.
 */
(function (root) {
  "use strict";

  function LineChart(canvas, options) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.windowMs = options.windowMs;
    this.minSpan = options.minSpan;
    this.lineColor = options.lineColor;
    this.cssWidth = 0;
    this.cssHeight = 0;
  }

  /** Match the canvas's pixel size to its on-screen size (sharp on high-DPI screens). */
  LineChart.prototype.resize = function () {
    var rect = this.canvas.getBoundingClientRect();
    var ratio = root.devicePixelRatio || 1;
    var width = Math.max(1, Math.round(rect.width));
    var height = Math.max(1, Math.round(rect.height));
    if (width === this.cssWidth && height === this.cssHeight && this.canvas.width === Math.round(width * ratio)) {
      return;
    }
    this.cssWidth = width;
    this.cssHeight = height;
    this.canvas.width = Math.round(width * ratio);
    this.canvas.height = Math.round(height * ratio);
    this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  };

  /** A "nice" grid step (1, 2 or 5 times a power of ten) giving about 4 intervals. */
  function niceStep(span) {
    var raw = span / 4;
    var power = Math.pow(10, Math.floor(Math.log10(raw)));
    var options = [1, 2, 5, 10];
    for (var i = 0; i < options.length; i += 1) {
      if (options[i] * power >= raw) {
        return options[i] * power;
      }
    }
    return 10 * power;
  }

  /** Decimal places needed to print multiples of a step without noise. */
  function stepDecimals(step) {
    return step >= 1 ? 0 : Math.min(3, Math.ceil(-Math.log10(step) - 1e-9));
  }

  LineChart.prototype.yRange = function (points, now) {
    var cutoff = now - this.windowMs;
    var min = Infinity;
    var max = -Infinity;
    for (var i = 0; i < points.length; i += 1) {
      var p = points[i];
      if (p.v === null || p.t < cutoff) {
        continue;
      }
      if (p.v < min) { min = p.v; }
      if (p.v > max) { max = p.v; }
    }
    if (min === Infinity) {
      return null;
    }
    // Pad the data a little, never show less than minSpan, then snap the
    // edges outwards to round grid values.
    var centre = (max + min) / 2;
    var shown = Math.max((max - min) * 1.2, this.minSpan);
    var step = niceStep(shown);
    var lo = Math.floor((centre - shown / 2) / step) * step;
    var hi = Math.ceil((centre + shown / 2) / step) * step;
    return { min: lo, max: hi, step: step, decimals: stepDecimals(step) };
  };

  LineChart.prototype.draw = function (points, now, styles) {
    this.resize();
    var ctx = this.ctx;
    var w = this.cssWidth;
    var h = this.cssHeight;
    var left = 46;
    var right = 10;
    var top = 8;
    var bottom = 24;
    var plotW = Math.max(1, w - left - right);
    var plotH = Math.max(1, h - top - bottom);

    ctx.clearRect(0, 0, w, h);
    ctx.font = "11px " + styles.font;
    ctx.lineWidth = 1;

    var range = this.yRange(points, now);

    // Horizontal grid lines and y labels, one per grid step.
    ctx.strokeStyle = styles.grid;
    ctx.fillStyle = styles.muted;
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    if (range) {
      var lines = Math.round((range.max - range.min) / range.step);
      for (var s = 0; s <= lines; s += 1) {
        var gridValue = range.min + s * range.step;
        var y = top + plotH * (1 - s / lines);
        ctx.beginPath();
        ctx.moveTo(left, Math.round(y) + 0.5);
        ctx.lineTo(left + plotW, Math.round(y) + 0.5);
        ctx.stroke();
        ctx.fillText(gridValue.toFixed(range.decimals), left - 6, y);
      }
    } else {
      for (var e = 0; e <= 4; e += 1) {
        var emptyY = top + (plotH * e) / 4;
        ctx.beginPath();
        ctx.moveTo(left, Math.round(emptyY) + 0.5);
        ctx.lineTo(left + plotW, Math.round(emptyY) + 0.5);
        ctx.stroke();
      }
    }

    // x labels: 60 s ago ... now.
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    var seconds = this.windowMs / 1000;
    for (var mark = seconds; mark >= 0; mark -= 15) {
      var x = left + plotW * (1 - mark / seconds);
      ctx.fillText(mark === 0 ? "now" : "-" + mark + " s", x, top + plotH + 6);
    }

    if (!range) {
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("Waiting for data", left + plotW / 2, top + plotH / 2);
      return;
    }

    // The data line. A null point lifts the pen, so gaps stay visible.
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, plotW, plotH);
    ctx.clip();
    ctx.strokeStyle = this.lineColor;
    ctx.lineWidth = 1.75;
    ctx.lineJoin = "round";
    ctx.beginPath();
    var penDown = false;
    for (var i = 0; i < points.length; i += 1) {
      var p = points[i];
      if (p.v === null) {
        penDown = false;
        continue;
      }
      // Points just older than the window are still drawn; the clip hides them,
      // so the line runs cleanly into the left edge.
      var px = left + plotW * (1 - (now - p.t) / this.windowMs);
      var py = top + plotH * (1 - (p.v - range.min) / (range.max - range.min));
      if (penDown) {
        ctx.lineTo(px, py);
      } else {
        ctx.moveTo(px, py);
        penDown = true;
      }
    }
    ctx.stroke();
    ctx.restore();
  };

  root.LineChart = LineChart;
})(this);
