/* Overview: calm landing page. Status, the four current values, one short trend summary, and the way in. */
(function () {
  "use strict";
  var h = DOM.h;
  var RANGE = 60 * 1000;
  var S = {};

  function mount(root, app) {
    S.streamName = h("h2", { text: "" });
    S.streamText = h("p", { class: "muted", text: "" });
    S.engine = DOM.statusEl();
    S.preview = DOM.statusEl();
    S.ai = DOM.statusEl();
    S.heroCanvas = h("canvas", { class: "hero-visual", "aria-hidden": "true", hidden: true });
    var hero = h("section", { class: "panel hero", "aria-label": "System status" }, [
      S.heroCanvas,
      h("div", null, [h("div", { class: "faint", style: { "font-size": "var(--fs-xs)", "font-weight": "600", "letter-spacing": "0.06em", "text-transform": "uppercase" }, text: "Showing" }), S.streamName, S.streamText]),
      h("div", { class: "status-stack" }, [S.engine, S.preview, S.ai]),
    ]);

    S.readouts = Common.MEAS.map(function (m) { return new Common.Readout(m, { spark: true }); });
    S.notice = h("div", { class: "notice info", hidden: true });
    var vitals = h("section", { class: "panel", "aria-label": "Current values" }, [
      h("div", { class: "readout-row" }, S.readouts.map(function (r) { return r.el; })),
    ]);

    S.trends = h("div", { class: "trend-lines" });
    var trendPanel = h("section", { class: "panel" }, [
      h("div", { class: "panel-head" }, [h("h3", { text: "Last 60 seconds" }), h("span", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: "first → last value, computed by the app" })]),
      h("div", { class: "panel-body" }, S.trends),
    ]);

    var links = [
      ["live", "activity", "Live Monitor", "Values, units, source, sequence and timing"],
      ["trends", "chart-line", "Trends & Graphs", "Up to 15 minutes per measurement"],
      ["lab", "flask-conical", "Simulation Lab", "Run the Browser Preview scenarios"],
      ["ai", "scan-text", "AI Insights", "Ask local Nemotron to summarise a window"],
      ["datalab", "database", "Clinical Data Lab", "15 datasets, licences and QC aggregates"],
      ["unity", "box", "Unity Simulation", "3D simulation window (build pending)"],
    ].map(function (l) {
      return h("button", { class: "link-card", type: "button", on: { click: function () { l[0] === "lab" ? app.openLab() : app.go(l[0]); } } },
        [DOM.icon(l[1]), h("b", { text: l[2] }), h("span", { text: l[3] })]);
    });
    var linkPanel = h("section", { class: "panel", "aria-label": "Go deeper" }, [h("div", { class: "links" }, links)]);

    DOM.append(root, [
      hero,
      S.notice,
      vitals,
      h("div", { class: "grid-2", style: { "grid-template-columns": "minmax(0,5fr) minmax(0,7fr)" } }, [trendPanel, linkPanel]),
      h("p", { class: "foot-note" }, [DOM.icon("info", "sm"), "Engineering demonstration with synthetic data. Not a medical device; not for diagnosis or treatment."]),
    ]);
    document.addEventListener("khacks:theme", function () { syncHeroVisual(app); });
    syncHeroVisual(app);
  }

  function syncHeroVisual(app) {
    var v = app.prefs.visual;
    var want = v.showOnOverview && v.mode !== "off";
    if (S.runner && (!want || S.runner.mode !== v.mode)) { S.runner.destroy(); S.runner = null; }
    S.heroCanvas.hidden = !want;
    if (want && !S.runner) {
      S.runner = new Effects.Runner(S.heroCanvas, v.mode, function () { return VisualOptions.current(app); }, { fps: 24, maxScale: 1 });
      if (app.page === "overview") S.runner.start();
    }
  }

  function update(app, now) {
    var kind = app.streamKind();
    var st = app.stream();
    var es = app.engine.snapshot(now), ps = app.preview.snapshot();
    var e = Common.engineStatus(es), p = Common.previewStatus(ps), a = Common.aiStatus(app.ai);
    S.engine.set(e[0], "Engine \u00b7 " + e[1], e[2]);
    S.preview.set(p[0], "Browser Preview \u00b7 " + p[1], p[2]);
    S.ai.set(a[0], "Nemotron \u00b7 " + a[1], null);
    var info = Common.STREAM[kind];
    DOM.setText(S.streamName, info.name);
    DOM.setText(S.streamText, kind === "engine"
      ? "Synthetic telemetry from the local Python Engine at " + app.prefs.endpoints.engine + "."
      : "Synthetic values generated inside this app. They do not come from the Engine.");

    var snap = kind === "engine" ? es : ps;
    var stale = kind === "engine" ? es.state !== "connected" : false;
    var tNow = st.now();
    S.readouts.forEach(function (r) {
      var latest = snap.latest[r.m.key];
      r.update(latest, stale, [latest ? (kind === "engine" ? "Engine Live" : "Browser Preview") : "no data"]);
      r.spark.draw(st.histories[r.m.key].points, Common.seriesColour(r.m), tNow, RANGE);
    });

    // Empty-state notice (rebuilt only when it changes).
    var hasData = Object.keys(snap.latest).length > 0;
    var nsig = hasData ? "data" : kind;
    if (nsig !== S.noticeSig) {
      S.noticeSig = nsig;
      DOM.clear(S.notice);
      S.notice.hidden = hasData;
      if (!hasData && kind === "engine") {
        DOM.append(S.notice, [DOM.icon("plug"), h("div", null, [h("strong", { text: "No Engine data yet. " }),
          "Start the Engine in a Command Prompt: ", h("code", { text: "cd engine && python server.py" }), ". The app reconnects by itself."])]);
      } else if (!hasData) {
        DOM.append(S.notice, [DOM.icon("flask-conical"), h("div", null, [h("strong", { text: "Browser Preview is stopped. " }), "Open the Simulation Lab to start a scenario."]),
          h("button", { class: "btn sm", type: "button", style: { "margin-left": "auto" }, on: { click: app.openLab } }, "Open Simulation Lab")]);
      }
    }

    // Trend sentences (rebuilt only when they change).
    var rows = [];
    Common.MEAS.forEach(function (m) {
      var stats = AIInsights.seriesStats(st.histories[m.key].points, tNow, RANGE);
      if (stats) rows.push([m.label, stats.first + " \u2192 " + stats.last + " " + m.unit, stats.trend + " \u00b7 range " + stats.min + "\u2013" + stats.max]);
    });
    var sig = kind + JSON.stringify(rows);
    if (sig !== S.trendSig) {
      S.trendSig = sig;
      DOM.clear(S.trends);
      rows.forEach(function (r) {
        S.trends.appendChild(h("div", { class: "line" }, [h("b", { text: r[0] }), h("span", null, [h("span", { class: "num", text: r[1] }), h("span", { class: "faint", text: "  \u00b7  " + r[2] })])]));
      });
      if (!rows.length) S.trends.appendChild(h("div", { class: "faint", text: "Nothing to summarise yet for " + info.name + "." }));
    }
  }

  Pages.overview = {
    mount: mount, update: update,
    onShow: function () { if (S.runner) S.runner.start(); },
    onHide: function () { if (S.runner) S.runner.stop(); },
  };
})();
