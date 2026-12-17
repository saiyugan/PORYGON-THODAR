/*
 * Theme, accent, chart palettes, motion and density.
 * Applied the same way in every window (main, Simulation Lab, Unity).
 */
(function () {
  "use strict";

  // Series order: heart_rate, spo2, temperature, resp_rate.
  // Each palette has dark- and light-theme variants tuned for >= 3:1 contrast
  // against the chart background; "mono" relies on dash patterns instead.
  var PALETTES = {
    clinical: { name: "Clinical", note: "Calm, distinct hues (default)",
      dark: ["#f08a7c", "#62b0f0", "#e6bd55", "#5fcf97"], light: ["#c4412f", "#1f6fbf", "#93680a", "#1c8752"] },
    spectrum: { name: "Spectrum", note: "Cool-to-warm, high separation",
      dark: ["#8e94ff", "#3fcff4", "#f4ad52", "#ee6f86"], light: ["#4a50d6", "#0a7fa6", "#a8620a", "#c02d4c"] },
    contrast: { name: "High contrast", note: "Maximum luminance difference",
      dark: ["#ffd166", "#38e8b4", "#ff6b8b", "#7fc8ff"], light: ["#7a5200", "#007a55", "#b0123a", "#0b5ea8"] },
    colorblind: { name: "Colour-blind safe", note: "Okabe–Ito hues",
      dark: ["#e69f00", "#56b4e9", "#cc79a7", "#2fbf8f"], light: ["#a86f00", "#0f72b0", "#a3487e", "#007a5a"] },
    mono: { name: "Monochrome", note: "One hue; series told apart by line style",
      dark: ["#e7e9ec", "#b4bac3", "#8b929d", "#6c7380"], light: ["#14171c", "#3d434d", "#5f6672", "#808794"] },
  };
  var DASHES = { mono: [[], [7, 4], [2, 3], [10, 3, 2, 3]] };

  var ACCENTS = [
    { name: "Teal", value: "#3fb6a8" },
    { name: "Azure", value: "#4c8dff" },
    { name: "Indigo", value: "#7c7ff2" },
    { name: "Amber", value: "#d9a441" },
    { name: "Coral", value: "#e07a5f" },
    { name: "Graphite", value: "#9aa3ad" },
  ];

  function hexToRgb(hex) {
    var n = parseInt(hex.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function luminance(hex) {
    return hexToRgb(hex).map(function (c) {
      c /= 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    }).reduce(function (acc, c, i) { return acc + c * [0.2126, 0.7152, 0.0722][i]; }, 0);
  }
  /** WCAG 2.x contrast ratio between two #rrggbb colours. */
  function contrast(a, b) {
    var la = luminance(a), lb = luminance(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }
  /** Text colour for text placed ON the accent (buttons). */
  function inkFor(accent) {
    return contrast(accent, "#0b0d10") >= contrast(accent, "#ffffff") ? "#0b0d10" : "#ffffff";
  }

  var systemDark = window.matchMedia("(prefers-color-scheme: dark)");
  var systemReduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  var current = null;

  function resolvedTheme(prefs) {
    if (prefs.theme === "system") return systemDark.matches ? "dark" : "light";
    return prefs.theme === "light" ? "light" : "dark";
  }

  function apply(prefs) {
    current = prefs;
    var root = document.documentElement;
    var theme = resolvedTheme(prefs);
    root.dataset.theme = theme;
    root.dataset.themeChoice = prefs.theme;
    root.style.setProperty("--accent", prefs.accent);
    root.style.setProperty("--accent-ink", inkFor(prefs.accent));
    root.dataset.density = prefs.density || "comfortable";
    var reduce = prefs.motion === "reduce" || (prefs.motion === "system" && systemReduce.matches);
    root.dataset.motion = reduce ? "reduce" : "full";
    var colours = seriesColours(prefs);
    ["hr", "spo2", "temp", "rr"].forEach(function (k, i) { root.style.setProperty("--series-" + k, colours[i]); });
    document.dispatchEvent(new CustomEvent("khacks:theme", { detail: { prefs: prefs, theme: theme } }));
  }

  function seriesColours(prefs, paletteOverride) {
    var p = PALETTES[paletteOverride || prefs.chartPalette] || PALETTES.clinical;
    return p[resolvedTheme(prefs)];
  }
  function seriesDashes(prefs, paletteOverride) {
    return DASHES[paletteOverride || prefs.chartPalette] || [[], [], [], []];
  }
  function reducedMotion() {
    return document.documentElement.dataset.motion === "reduce";
  }
  function css(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  systemDark.addEventListener("change", function () { if (current) apply(current); });
  systemReduce.addEventListener("change", function () { if (current) apply(current); });

  window.Theme = {
    PALETTES: PALETTES, ACCENTS: ACCENTS, apply: apply, contrast: contrast, inkFor: inkFor,
    seriesColours: seriesColours, seriesDashes: seriesDashes, reducedMotion: reducedMotion, css: css,
    resolvedTheme: resolvedTheme, current: function () { return current; },
  };
})();
