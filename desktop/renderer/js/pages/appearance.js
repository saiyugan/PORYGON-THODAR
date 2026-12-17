/*
 * Appearance: theme, accent, chart palette, motion, density (previewed in a
 * scoped preview card first, then applied with Apply), and the Visual Lab
 * (decorative effects, off by default, applied immediately).
 */
(function () {
  "use strict";
  var h = DOM.h;
  var S = {};
  var SAMPLE = (function () {
    var out = [[], [], [], []], base = [82, 97, 36.4, 16];
    for (var i = 0; i <= 60; i += 1) {
      out[0].push({ t: i * 1000, v: base[0] + Math.sin(i / 7) * 3 + (i > 40 ? (i - 40) * 0.2 : 0) });
      out[1].push({ t: i * 1000, v: base[1] - (i > 40 ? (i - 40) * 0.05 : 0) + Math.cos(i / 9) * 0.4 });
      out[2].push({ t: i * 1000, v: base[2] + Math.sin(i / 15) * 0.15 });
      out[3].push({ t: i * 1000, v: base[3] + Math.sin(i / 5) * 1.2 });
    }
    return out;
  })();

  window.VisualOptions = {
    colours: function (prefs, palette) {
      var series = palette === "accent" || !palette
        ? [prefs.accent, mixHex(prefs.accent, Theme.resolvedTheme(prefs) === "dark" ? "#ffffff" : "#000000", 0.45), mixHex(prefs.accent, "#808080", 0.55), Theme.css("--text-3") || "#7e8591"]
        : Theme.seriesColours(prefs, palette);
      return { bg: Theme.css("--bg-sunken") || "#0a0c0e", text: Theme.css("--text") || "#e7e9ec", series: series };
    },
    current: function (app, override) {
      var v = override || app.prefs.visual;
      return { colours: this.colours(app.prefs, v.palette), intensity: v.intensity, speed: v.speed, font: Theme.css("--font-ui"), mono: Theme.css("--font-mono") };
    },
  };
  function mixHex(a, b, t) {
    var pa = parseInt(a.slice(1), 16), pb = parseInt(b.slice(1), 16);
    var r = Math.round(((pa >> 16) & 255) * (1 - t) + ((pb >> 16) & 255) * t);
    var g = Math.round(((pa >> 8) & 255) * (1 - t) + ((pb >> 8) & 255) * t);
    var bl = Math.round((pa & 255) * (1 - t) + (pb & 255) * t);
    return "#" + ((1 << 24) | (r << 16) | (g << 8) | bl).toString(16).slice(1);
  }

  function seg(label, options, get, set) {
    var el = h("div", { class: "seg", role: "group", "aria-label": label });
    options.forEach(function (o) {
      el.appendChild(h("button", { type: "button", "data-v": o[0], on: { click: function () { set(o[0]); } } }, o[2] ? [DOM.icon(o[2], "sm"), o[1]] : o[1]));
    });
    el.sync = function () { el.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.v === get())); }); };
    return el;
  }

  function mount(root, app) {
    S.app = app;
    S.draft = JSON.parse(JSON.stringify(app.prefs));

    S.themeSeg = seg("Theme", [["dark", "Dark", "moon"], ["light", "Light", "sun"], ["system", "System", "laptop"]], function () { return S.draft.theme; }, function (v) { S.draft.theme = v; refresh(); });
    S.motionSeg = seg("Motion", [["system", "Follow Windows"], ["reduce", "Reduced"], ["full", "Full"]], function () { return S.draft.motion; }, function (v) { S.draft.motion = v; refresh(); });
    S.densitySeg = seg("Density", [["comfortable", "Comfortable"], ["compact", "Compact"]], function () { return S.draft.density; }, function (v) { S.draft.density = v; refresh(); });

    S.swatches = h("div", { class: "swatches", role: "group", "aria-label": "Accent presets" });
    Theme.ACCENTS.forEach(function (a) {
      S.swatches.appendChild(h("button", { class: "swatch-btn", type: "button", "data-v": a.value, "aria-label": a.name, "data-tip": a.name, style: { background: a.value },
        on: { click: function () { S.draft.accent = a.value; refresh(); } } }));
    });
    S.picker = h("input", { type: "color", "aria-label": "Custom accent colour", on: { input: function (e) { S.draft.accent = e.target.value.toLowerCase(); refresh(); } } });
    S.contrastNote = h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" } });

    S.palettes = h("div", { class: "grid-3", style: { gap: "var(--s2)" } });
    Object.keys(Theme.PALETTES).forEach(function (k) {
      var p = Theme.PALETTES[k];
      var row = h("div", { class: "row" });
      var b = h("button", { class: "palette-opt", type: "button", "data-v": k, on: { click: function () { S.draft.chartPalette = k; refresh(); } } }, [
        h("b", { style: { "font-size": "var(--fs-sm)" }, text: p.name }), row, h("small", { text: p.note }),
      ]);
      b.row = row;
      S.palettes.appendChild(b);
    });

    // Scoped preview card (uses the draft without touching the rest of the app).
    S.previewCard = h("div", { class: "preview-card" });
    S.pvStatus = h("div", { class: "controls" }, [DOM.status("ok", "Connected", "10.0 msg/s"), DOM.status("warn", "Stale", null), DOM.status("err", "Not connected", null)]);
    S.pvChartHost = h("div");
    DOM.append(S.previewCard, [
      h("div", { style: { display: "flex", "justify-content": "space-between", "align-items": "center", gap: "var(--s3)", "flex-wrap": "wrap" } }, [
        h("b", { text: "Preview (sample data)" }),
        h("div", { class: "controls" }, [h("button", { class: "btn primary sm", type: "button", tabindex: "-1" }, "Primary action"), h("button", { class: "btn sm", type: "button", tabindex: "-1" }, "Secondary")]),
      ]),
      S.pvStatus,
      S.pvChartHost,
      h("div", { class: "legend", id: "pv-legend" }),
    ]);
    S.pvChart = new Charts.TimeChart(S.pvChartHost, {
      height: 150, ariaLabel: "Palette preview chart", yTitle: "sample", unitLabel: "", decimals: 1, minSpan: 4, rangeMs: 60000,
      series: [], now: function () { return 60000; }, getPoints: function (k) { return SAMPLE[k]; }, emptyText: function () { return ""; },
    });

    S.applyBtn = h("button", { class: "btn primary", type: "button", on: { click: function () {
      app.setPrefs({ theme: S.draft.theme, accent: S.draft.accent, chartPalette: S.draft.chartPalette, motion: S.draft.motion, density: S.draft.density }).then(function () { app.log.add("app", "info", "Appearance applied"); refresh(); });
    } } }, [DOM.icon("check", "sm"), "Apply"]);
    S.revertBtn = h("button", { class: "btn", type: "button", on: { click: function () { S.draft = JSON.parse(JSON.stringify(app.prefs)); refresh(); } } }, "Revert");
    S.defaultsBtn = h("button", { class: "btn ghost", type: "button", on: { click: function () {
      S.draft.theme = "dark"; S.draft.accent = "#3fb6a8"; S.draft.chartPalette = "clinical"; S.draft.motion = "system"; S.draft.density = "comfortable"; refresh();
    } } }, [DOM.icon("rotate-ccw", "sm"), "Defaults"]);
    S.pending = h("span", { class: "faint", style: { "font-size": "var(--fs-xs)" } });

    var appearance = h("section", { class: "panel" }, [
      h("div", { class: "panel-head" }, [h("h3", { text: "Interface" }), S.pending, h("div", { class: "controls" }, [S.defaultsBtn, S.revertBtn, S.applyBtn])]),
      h("div", { class: "panel-body" }, h("div", { class: "grid-2", style: { "align-items": "start" } }, [
        h("div", { style: { display: "grid", gap: "var(--s5)" } }, [
          h("div", { class: "field" }, [h("span", { text: "Theme" }), S.themeSeg]),
          h("div", { class: "field" }, [h("span", { text: "Accent colour" }), h("div", { style: { display: "flex", gap: "var(--s3)", "align-items": "center", "flex-wrap": "wrap" } }, [S.swatches, S.picker]), S.contrastNote]),
          h("div", { class: "field" }, [h("span", { text: "Chart palette (independent of the accent)" }), S.palettes]),
          h("div", { style: { display: "flex", gap: "var(--s5)", "flex-wrap": "wrap" } }, [
            h("div", { class: "field" }, [h("span", { text: "Motion" }), S.motionSeg]),
            h("div", { class: "field" }, [h("span", { text: "Density" }), S.densitySeg]),
          ]),
        ]),
        S.previewCard,
      ])),
    ]);

    root.appendChild(appearance);
    root.appendChild(buildVisualLab(app));
    document.addEventListener("khacks:theme", function () { if (S.mounted) refresh(); });
    S.mounted = true;
    refresh();
  }

  function refresh() {
    var app = S.app, d = S.draft;
    [S.themeSeg, S.motionSeg, S.densitySeg].forEach(function (s) { s.sync(); });
    S.swatches.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.v === d.accent)); });
    S.picker.value = d.accent;
    var themed = Theme.resolvedTheme(d);
    var bg = themed === "dark" ? "#14171b" : "#ffffff";
    var cr = Theme.contrast(d.accent, bg);
    var ink = Theme.inkFor(d.accent);
    var crInk = Theme.contrast(d.accent, ink);
    DOM.setText(S.contrastNote, "Accent vs panel background: " + cr.toFixed(1) + ":1 " + (cr >= 3 ? "(meets the 3:1 non-text minimum)" : "(below 3:1 — hard to see; pick a stronger colour)") +
      ". Button text is set automatically to " + (ink === "#ffffff" ? "white" : "near-black") + " (" + crInk.toFixed(1) + ":1).");
    S.palettes.querySelectorAll(".palette-opt").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.v === d.chartPalette));
      DOM.clear(b.row);
      Theme.seriesColours(d, b.dataset.v).forEach(function (c) { b.row.appendChild(h("i", { style: { background: c } })); });
    });
    // Scoped preview.
    S.previewCard.dataset.theme = themed;
    S.previewCard.style.setProperty("--accent", d.accent);
    S.previewCard.style.setProperty("--accent-ink", ink);
    S.previewCard.style.background = themed === "dark" ? "#0e1013" : "#f5f6f8";
    S.previewCard.style.color = themed === "dark" ? "#e7e9ec" : "#14171c";
    var cols = Theme.seriesColours(d), dashes = Theme.seriesDashes(d);
    S.pvChart.setOptions({ series: Common.MEAS.map(function (m, i) { return { key: i, label: m.label, color: cols[i], dash: dashes[i] }; }), minSpan: 80 });
    var lg = S.previewCard.querySelector("#pv-legend");
    DOM.clear(lg);
    Common.MEAS.forEach(function (m, i) { lg.appendChild(h("span", { class: "key" }, [h("i", { class: "swatch" + (dashes[i].length ? " dashed" : ""), style: { background: cols[i], color: cols[i] } }), m.label])); });
    var dirty = ["theme", "accent", "chartPalette", "motion", "density"].some(function (k) { return d[k] !== app.prefs[k]; });
    S.applyBtn.disabled = !dirty;
    S.revertBtn.disabled = !dirty;
    DOM.setText(S.pending, dirty ? "Previewing changes — not applied yet" : "");
    syncVisual();
  }

  // ------------------------------------------------------------------ Visual Lab
  function buildVisualLab(app) {
    S.tiles = h("div", { class: "vl-grid", role: "group", "aria-label": "Visual mode" });
    S.tileRunners = [];
    var offTile = h("button", { class: "vl-tile", type: "button", "data-v": "off", on: { click: function () { setVisual({ mode: "off" }); } } }, [
      h("div", { style: { display: "grid", "place-items": "center", height: "92px", background: "var(--bg-sunken)", color: "var(--text-3)" } }, DOM.icon("zap-off", "lg")),
      h("div", { class: "cap" }, [h("b", { text: "Off" }), h("span", { text: "No decorative visuals (default)." })]),
    ]);
    S.tiles.appendChild(offTile);
    Effects.MODES.forEach(function (mode) {
      var cv = h("canvas", { "aria-hidden": "true" });
      var tile = h("button", { class: "vl-tile", type: "button", "data-v": mode, on: { click: function () { setVisual({ mode: mode }); } } }, [
        cv, h("div", { class: "cap" }, [h("b", { text: Effects.EFFECTS[mode].name }), h("span", { text: Effects.EFFECTS[mode].text })]),
      ]);
      S.tiles.appendChild(tile);
      S.tileRunners.push(new Effects.Runner(cv, mode, function () { return VisualOptions.current(app); }, { small: true, maxScale: 1 }));
    });

    S.stageCanvas = h("canvas", { "aria-label": "Visual Lab stage", role: "img" });
    S.stageNote = h("span", { class: "stage-note" });
    S.stage = h("div", { class: "vl-stage" }, [S.stageCanvas, S.stageNote]);
    S.vPalette = h("select", { class: "input", "aria-label": "Effect palette", on: { change: function (e) { setVisual({ palette: e.target.value }); } } },
      [h("option", { value: "accent", text: "Accent tones" })].concat(Object.keys(Theme.PALETTES).map(function (k) { return h("option", { value: k, text: Theme.PALETTES[k].name }); })));
    S.vIntensity = h("input", { type: "range", min: "0", max: "1", step: "0.05", "aria-label": "Intensity", on: { input: function (e) { setVisual({ intensity: Number(e.target.value) }); } } });
    S.vSpeed = h("input", { type: "range", min: "0", max: "1", step: "0.05", "aria-label": "Speed", on: { input: function (e) { setVisual({ speed: Number(e.target.value) }); } } });
    S.vOverview = h("input", { type: "checkbox", on: { change: function (e) { setVisual({ showOnOverview: e.target.checked }); } } });
    S.vControls = h("div", { class: "grid-2", style: { gap: "var(--s4)" } }, [
      h("label", { class: "field" }, [h("span", { text: "Palette" }), S.vPalette]),
      h("label", { class: "check", style: { "align-self": "end" } }, [S.vOverview, "Show behind the Overview header"]),
      h("label", { class: "field" }, [h("span", { text: "Intensity / detail" }), S.vIntensity]),
      h("label", { class: "field" }, [h("span", { text: "Animation speed" }), S.vSpeed]),
    ]);
    var resetBtn = h("button", { class: "btn ghost sm", type: "button", on: { click: function () { setVisual({ palette: "accent", intensity: 0.5, speed: 0.5 }); } } }, [DOM.icon("rotate-ccw", "sm"), "Reset effect"]);
    var offBtn = h("button", { class: "btn sm", type: "button", on: { click: function () { setVisual({ mode: "off", showOnOverview: false }); } } }, [DOM.icon("zap-off", "sm"), "Turn off"]);

    return h("section", { class: "panel" }, [
      h("div", { class: "panel-head" }, [h("h3", { text: "Visual Lab" }), h("span", { class: "tag", text: "Decorative · off by default" }), h("div", { class: "controls" }, [resetBtn, offBtn])]),
      h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s5)" } }, [
        h("p", { class: "muted", style: { "font-size": "var(--fs-sm)" }, text: "Optional visual treatments for the interface. They never display measurements, run at most 30 frames per second, pause when not visible, and show a still frame when reduced motion is on. Changes here apply immediately." }),
        S.tiles,
        h("div", { class: "grid-2", style: { "grid-template-columns": "minmax(0,7fr) minmax(0,5fr)", "align-items": "start" } }, [S.stage, S.vControls]),
      ]),
    ]);
  }

  function setVisual(patch) {
    var v = Object.assign({}, S.app.prefs.visual, patch);
    S.app.setPrefs({ visual: v }).then(syncVisual);
  }

  function syncVisual() {
    var app = S.app, v = app.prefs.visual;
    if (!S.tiles) return;
    S.tiles.querySelectorAll(".vl-tile").forEach(function (t) { t.setAttribute("aria-pressed", String(t.dataset.v === v.mode)); });
    S.vPalette.value = v.palette; S.vIntensity.value = String(v.intensity); S.vSpeed.value = String(v.speed); S.vOverview.checked = v.showOnOverview;
    S.vControls.querySelectorAll("input,select").forEach(function (el) { el.disabled = v.mode === "off"; });
    S.tileRunners.forEach(function (r) { r.frame(true); });
    if (S.stageRunner && S.stageRunner.mode !== v.mode) { S.stageRunner.destroy(); S.stageRunner = null; }
    if (v.mode === "off") {
      var ctx = S.stageCanvas.getContext("2d");
      ctx.clearRect(0, 0, S.stageCanvas.width, S.stageCanvas.height);
      DOM.setText(S.stageNote, "Visual mode is off.");
    } else {
      if (!S.stageRunner) S.stageRunner = new Effects.Runner(S.stageCanvas, v.mode, function () { return VisualOptions.current(app); }, { fps: 30, maxScale: 1.5 });
      if (S.app.page === "appearance") S.stageRunner.start();
      DOM.setText(S.stageNote, Effects.EFFECTS[v.mode].name + (Theme.reducedMotion() ? " · still frame (reduced motion)" : " · live preview"));
    }
  }

  Pages.appearance = {
    mount: mount,
    onShow: function (app) { if (S.mounted) { S.draft = JSON.parse(JSON.stringify(app.prefs)); refresh(); } if (S.stageRunner) S.stageRunner.start(); },
    onHide: function () { if (S.stageRunner) S.stageRunner.stop(); },
  };
})();
