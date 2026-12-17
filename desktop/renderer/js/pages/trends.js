/* Trends & Graphs: one properly labelled chart per measurement for the selected stream. */
(function () {
  "use strict";
  var h = DOM.h;
  var RANGES = [[30, "30 s"], [60, "1 min"], [300, "5 min"], [900, "15 min"]];
  var S = { range: 60 * 1000 };

  function mount(root, app) {
    var seg = h("div", { class: "seg", role: "group", "aria-label": "Time range" });
    RANGES.forEach(function (r) {
      seg.appendChild(h("button", { type: "button", "data-range": r[0], "aria-pressed": String(r[0] * 1000 === S.range),
        on: { click: function () {
          S.range = r[0] * 1000;
          seg.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(Number(b.dataset.range) * 1000 === S.range)); });
          redraw(app);
        } } }, r[1]));
    });
    S.legend = h("div", { class: "legend" });
    S.note = h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" } });
    DOM.append(root, [
      h("div", { class: "page-head" }, [h("div", { style: { display: "grid", gap: "var(--s2)" } }, [S.legend, S.note]), seg]),
    ]);
    var grid = h("div", { class: "grid-2" });
    root.appendChild(grid);
    S.charts = Common.MEAS.map(function (m) {
      var panel = h("section", { class: "panel" });
      var head = h("div", { class: "panel-head" }, [DOM.icon(m.icon, "sm"), h("h3", { text: m.label }), h("span", { class: "faint num", text: m.unit })]);
      var body = h("div", { class: "panel-body", style: { "padding-top": "var(--s3)" } });
      DOM.append(panel, [head, body]);
      grid.appendChild(panel);
      var chart = new Charts.TimeChart(body, {
        height: 230, ariaLabel: m.label + " over time", yTitle: m.unit, unitLabel: m.unit,
        decimals: m.decimals, minSpan: m.minSpan, rangeMs: S.range,
        series: [{ key: m.key, label: "", color: "#888" }],
        now: function () { return app.stream().now(); },
        getPoints: function (k) { return app.stream().histories[k].points; },
        emptyText: function () {
          return app.streamKind() === "engine" ? "No Engine Live data in this range. Is the Engine running?" : "No Browser Preview data. Start a scenario in the Simulation Lab.";
        },
      });
      return { m: m, chart: chart };
    });
    document.addEventListener("khacks:theme", function () { redraw(app); });
  }

  function redraw(app) {
    var kind = app.streamKind();
    var info = Common.STREAM[kind];
    var dashes = Theme.seriesDashes(app.prefs);
    S.charts.forEach(function (c, i) {
      c.chart.setOptions({ rangeMs: S.range, series: [{ key: c.m.key, label: info.name, color: Common.seriesColour(c.m), dash: dashes[i] }] });
    });
    var sig = kind + app.prefs.chartPalette + Theme.resolvedTheme(app.prefs);
    if (sig !== S.legendSig) {
      S.legendSig = sig;
      DOM.clear(S.legend);
      Common.MEAS.forEach(function (m) {
        S.legend.appendChild(h("span", { class: "key" }, [h("i", { class: "swatch", style: { background: Common.seriesColour(m) } }), m.label]));
      });
      S.legend.appendChild(h("span", { class: "tag " + info.tag, text: info.name }));
    }
    DOM.setText(S.note, kind === "engine"
      ? "Time axis: seconds before the newest Engine message (receive time). Gaps mark disconnections. Values are synthetic."
      : "Time axis: seconds before the newest Browser Preview sample (preview time, which runs faster at higher speeds). Values are synthetic.");
  }

  // Smooth scrolling while visible: redraw at up to 15 fps, nothing when hidden.
  var raf = null, last = 0;
  function loop(app) {
    raf = requestAnimationFrame(function (ts) {
      if (document.hidden) { raf = null; return; }
      if (ts - last > 66) { last = ts; S.charts.forEach(function (c) { c.chart.draw(); }); }
      loop(app);
    });
  }
  function update(app, now, force) {
    if (force) redraw(app);
    if (!raf && !document.hidden) loop(app);
  }

  Pages.trends = {
    mount: mount, update: update,
    onShow: function (app) { redraw(app); if (!raf) loop(app); },
    onHide: function () { if (raf) cancelAnimationFrame(raf); raf = null; },
  };
})();
