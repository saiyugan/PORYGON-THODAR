/*
 * Image preprocessing for the Imaging Lab: a JavaScript port of exactly what
 * imaging/khimg/imageio.py does with Pillow, so a model sees the same input in
 * the app as in training and evaluation.
 *
 *  1. decode (the browser decodes PNG/JPEG/BMP to 8-bit RGBA; colour-space
 *     conversion is switched off so pixel values are not altered)
 *  2. 16-bit PNGs: a 0.5-99.5 percentile window (Python does this on the
 *     16-bit values; here it is applied to the browser's 8-bit decode - an
 *     approximation stated on screen)
 *  3. colour mode: "L" uses Pillow's integer formula
 *     L = (R*19595 + G*38470 + B*7471 + 0x8000) >> 16
 *  4. resize the whole image to size x size with Pillow's BILINEAR resampling
 *     (triangle filter widened by the scale factor, 22-bit fixed-point
 *     coefficients, horizontal pass then vertical pass, each rounded to 8 bits)
 *  5. /255, minus mean, divided by std; grey repeated to 3 channels; CHW.
 */
(function (root) {
  "use strict";

  var PRECISION_BITS = 32 - 8 - 2;

  function coefficients(inSize, outSize) {
    var scale = inSize / outSize;
    var filterscale = Math.max(scale, 1.0);
    var support = 1.0 * filterscale;
    var ksize = Math.ceil(support) * 2 + 1;
    var bounds = new Int32Array(outSize * 2);
    var kk = new Float64Array(outSize * ksize);
    var ss = 1.0 / filterscale;
    for (var xx = 0; xx < outSize; xx += 1) {
      var center = (xx + 0.5) * scale;
      var xmin = Math.trunc(center - support + 0.5);
      if (xmin < 0) xmin = 0;
      var xmax = Math.trunc(center + support + 0.5);
      if (xmax > inSize) xmax = inSize;
      xmax -= xmin;
      var w = 0;
      var k = xx * ksize;
      for (var x = 0; x < xmax; x += 1) {
        var t = Math.abs((x + xmin - center + 0.5) * ss);
        var v = t < 1.0 ? 1.0 - t : 0.0;
        kk[k + x] = v;
        w += v;
      }
      for (x = 0; x < xmax; x += 1) if (w !== 0) kk[k + x] /= w;
      for (; x < ksize; x += 1) kk[k + x] = 0;
      bounds[xx * 2] = xmin;
      bounds[xx * 2 + 1] = xmax;
    }
    // fixed point, as Pillow's normalize_coeffs_8bpc
    var ki = new Int32Array(kk.length);
    for (var i = 0; i < kk.length; i += 1) {
      var c = kk[i] * (1 << PRECISION_BITS);
      ki[i] = c < 0 ? Math.trunc(c - 0.5) : Math.trunc(c + 0.5);
    }
    return { ksize: ksize, bounds: bounds, k: ki };
  }

  function clip8(v) {
    var x = Math.floor(v / (1 << PRECISION_BITS)); // arithmetic >> PRECISION_BITS
    return x < 0 ? 0 : x > 255 ? 255 : x;
  }

  /** Resize one 8-bit channel plane (Uint8Array w*h) to outW x outH. */
  function resizePlane(src, w, h, outW, outH) {
    var tmp = src, tw = w;
    if (outW !== w) {
      var cx = coefficients(w, outW);
      tmp = new Uint8Array(outW * h);
      var init = 1 << (PRECISION_BITS - 1);
      for (var y = 0; y < h; y += 1) {
        for (var xx = 0; xx < outW; xx += 1) {
          var xmin = cx.bounds[xx * 2], xmax = cx.bounds[xx * 2 + 1], kb = xx * cx.ksize, s = init;
          for (var x = 0; x < xmax; x += 1) s += src[y * w + xmin + x] * cx.k[kb + x];
          tmp[y * outW + xx] = clip8(s);
        }
      }
      tw = outW;
    }
    if (outH === h) return tmp;
    var cy = coefficients(h, outH), out = new Uint8Array(tw * outH);
    var init2 = 1 << (PRECISION_BITS - 1);
    for (var yy = 0; yy < outH; yy += 1) {
      var ymin = cy.bounds[yy * 2], ymax = cy.bounds[yy * 2 + 1], kb2 = yy * cy.ksize;
      for (var x2 = 0; x2 < tw; x2 += 1) {
        var s2 = init2;
        for (var j = 0; j < ymax; j += 1) s2 += tmp[(ymin + j) * tw + x2] * cy.k[kb2 + j];
        out[yy * tw + x2] = clip8(s2);
      }
    }
    return out;
  }

  /** PNG bit depth from the IHDR chunk (bytes 24), or null for non-PNG. */
  function pngBitDepth(bytes) {
    var sig = [137, 80, 78, 71, 13, 10, 26, 10];
    for (var i = 0; i < 8; i += 1) if (bytes[i] !== sig[i]) return null;
    return bytes[24];
  }

  /** RGBA (Uint8ClampedArray) -> planes for mode "L" (1 plane) or "RGB" (3). */
  function toPlanes(rgba, w, h, mode, window16) {
    var n = w * h, planes;
    if (mode === "L") {
      var L = new Uint8Array(n);
      for (var i = 0; i < n; i += 1) {
        var r = rgba[4 * i], g = rgba[4 * i + 1], b = rgba[4 * i + 2];
        L[i] = (r * 19595 + g * 38470 + b * 7471 + 0x8000) >> 16;
      }
      planes = [L];
    } else {
      planes = [new Uint8Array(n), new Uint8Array(n), new Uint8Array(n)];
      for (var j = 0; j < n; j += 1) { planes[0][j] = rgba[4 * j]; planes[1][j] = rgba[4 * j + 1]; planes[2][j] = rgba[4 * j + 2]; }
    }
    if (window16) planes = planes.map(percentileWindow);
    return planes;
  }

  function percentileWindow(p) {
    var hist = new Uint32Array(256);
    for (var i = 0; i < p.length; i += 1) hist[p[i]] += 1;
    function pct(q) {
      var target = q * (p.length - 1), acc = 0;
      for (var v = 0; v < 256; v += 1) { acc += hist[v]; if (acc > target) return v; }
      return 255;
    }
    var lo = pct(0.005), hi = pct(0.995), span = Math.max(hi - lo, 1e-6), out = new Uint8Array(p.length);
    for (i = 0; i < p.length; i += 1) out[i] = Math.max(0, Math.min(255, Math.floor((p[i] - lo) / span * 255)));
    return out;
  }

  /**
   * Full pipeline. Returns {tensor: Float32Array(3*S*S), view: Uint8Array planes resized (for display)}.
   */
  function preprocess(rgba, w, h, opts) {
    var S = opts.size, planes = toPlanes(rgba, w, h, opts.mode, opts.window16);
    var resized = planes.map(function (p) { return resizePlane(p, w, h, S, S); });
    var t = new Float32Array(3 * S * S);
    for (var c = 0; c < 3; c += 1) {
      var src = resized[opts.mode === "L" ? 0 : c], m = opts.mean[c], sd = opts.std[c], off = c * S * S;
      for (var i = 0; i < S * S; i += 1) t[off + i] = (src[i] / 255 - m) / sd;
    }
    return { tensor: t, view: resized };
  }

  var api = { coefficients: coefficients, resizePlane: resizePlane, toPlanes: toPlanes, preprocess: preprocess,
    pngBitDepth: pngBitDepth, percentileWindow: percentileWindow };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.ImagingPre = api;
})(typeof window !== "undefined" ? window : globalThis);
