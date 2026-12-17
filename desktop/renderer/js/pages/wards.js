/*
 * Multi-patient view (synthetic ward).
 *
 * Eight SIMULATED beds, each its own Browser Preview simulator (the same
 * scenario rules as the Engine) with a fixed seed and scenario. No real or
 * invented patient identities: beds are numbered only. Explainable rule
 * alerts (js/core/alerts.js) are shown with their reasons; they are an
 * engineering demonstration, not clinical alarms.
 */
(function () {
  "use strict";
  var h = DOM.h;
  var BEDS = [
    ["normal", 11], ["deteriorating", 12], ["normal", 13], ["recovering", 14],
    ["normal", 15], ["deteriorating", 16], ["normal", 17], ["recovering", 18],
  ];
  var SPEED = 5;           // preview seconds per real second
  var RANGE = 180 * 1000;  // ms of preview time kept per bed for alerts/trends
  var S = { beds: [], sel: 0, filter: "all", sort: "bed", q: "", running: true, timer: null };

  function makeBed(i) {
    var sc = BEDS[i][0];
    var sim = new PreviewSim.PreviewSimulator({ scenario: sc, seed: BEDS[i][1] });
    var hist = {};
    Common.MEAS.forEach(function (m) { hist[m.key] = new Telemetry.History(RANGE, 4000); });
    return { n: i + 1, scenario: sc, sim: sim, hist: hist, latest: {}, alerts: [], log: [], active: {} };
  }

  function step() {
    S.beds.forEach(function (b) {
      for (var k = 0; k < SPEED * 2; k += 1) {
        b.sim.step();
        var t = Math.round(b.sim.elapsed * 1000), r = b.sim.readings();
        Common.MEAS.forEach(function (m) { b.hist[m.key].push(t, r[m.key].value); b.latest[m.key] = r[m.key].value; });
      }
      var pts = {};
      Common.MEAS.forEach(function (m) { pts[m.key] = b.hist[m.key].points; });
      var tNow = Math.round(b.sim.elapsed * 1000);
      b.alerts = Alerts.evaluate(pts, tNow);
      var now = {};
      b.alerts.forEach(function (a) {
        now[a.id] = true;
        if (!b.active[a.id]) b.log.unshift({ t: b.sim.elapsed, text: "Rule met: " + a.rule, a: a });
      });
      Object.keys(b.active).forEach(function (id) { if (!now[id]) b.log.unshift({ t: b.sim.elapsed, text: "Rule cleared: " + id.replace("_", " ") }); });
      b.active = now;
      if (b.log.length > 30) b.log.length = 30;
    });
  }

  function mount(root, app) {
    S.app = app;
    for (var i = 0; i < BEDS.length; i += 1) S.beds.push(makeBed(i));
    S.sumBeds = h("b", { class: "num" }); S.sumAlert = h("b", { class: "num" }); S.sumHr = h("b", { class: "num" }); S.sumTime = h("b", { class: "num" });
    S.search = h("input", { class: "input", type: "search", placeholder: "Bed number", "aria-label": "Search beds",
      on: { input: function () { S.q = S.search.value.trim(); renderGrid(); } } });
    S.filterSeg = seg("Filter", [["all", "All"], ["alerts", "With rule alerts"], ["quiet", "No alerts"]], S.filter, function (v) { S.filter = v; renderGrid(); });
    S.sortSel = h("select", { class: "input", "aria-label": "Sort beds", on: { change: function () { S.sort = S.sortSel.value; renderGrid(); } } },
      [["bed", "Sort: bed number"], ["alerts", "Sort: most rule alerts"], ["hr", "Sort: heart rate (high first)"], ["spo2", "Sort: SpO₂ (low first)"]].map(function (o) { return h("option", { value: o[0], text: o[1] }); }));
    S.playBtn = h("button", { class: "btn", type: "button", on: { click: function () { S.running = !S.running; tickSchedule(); renderGrid(); } } }, [DOM.icon("pause", "sm"), h("span", { text: "Pause ward" })]);
    S.grid = h("div", { class: "ward-grid", role: "list" });
    S.detail = h("div", { class: "ward-detail-body" });
    S.detailHead = h("h3", { text: "Bed 1" });
    S.detailTag = h("span", { class: "tag preview", text: "Synthetic" });
    S.charts = h("div", { class: "ward-charts" });
    S.cs = Common.MEAS.map(function (m) {
      var box = h("div", { class: "ward-chart" }, [h("div", { class: "faint ward-chart-h" }, [DOM.icon(m.icon, "sm"), h("span", { text: m.label + " (" + m.unit + ")" })])]);
      S.charts.appendChild(box);
      var c = new Charts.TimeChart(box, { height: 110, ariaLabel: m.label, yTitle: m.unit, unitLabel: m.unit, decimals: m.decimals, minSpan: m.minSpan,
        rangeMs: RANGE, series: [{ key: m.key, label: "", color: "#888" }],
        now: function () { return Math.round(S.beds[S.sel].sim.elapsed * 1000); },
        getPoints: function (k) { return S.beds[S.sel].hist[k].points; }, emptyText: function () { return "Starting…"; } });
      return { m: m, c: c };
    });

    DOM.append(root, [
      h("div", { class: "notice preview" }, [DOM.icon("triangle-alert"), h("div", null, [h("strong", { text: "SYNTHETIC WARD. " }),
        "Eight simulated beds generated in this app from the Engine scenario rules (×" + SPEED + " speed). No real patients, no identities. Rule alerts are an explainable engineering demonstration, not clinical alarms."])]),
      h("div", { class: "ward-summary" }, [tile("Beds", S.sumBeds), tile("Beds with rule alerts", S.sumAlert), tile("Mean heart rate", S.sumHr), tile("Simulated time", S.sumTime)]),
      h("div", { class: "ward-toolbar" }, [S.search, S.filterSeg, S.sortSel, S.playBtn]),
      h("div", { class: "ward-layout" }, [
        h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Beds" }), h("span", { class: "faint sim-note", text: "Select a bed for trends and alert history" })]), S.grid]),
        h("section", { class: "panel ward-detail" }, [h("div", { class: "panel-head" }, [S.detailTag, S.detailHead]), S.charts, S.detail]),
      ]),
    ]);
    step();
    renderGrid();
    tickSchedule();
    document.addEventListener("khacks:theme", function () { recolour(); });
    recolour();
  }
  function tile(label, el) { return h("div", { class: "ward-tile" }, [h("span", { class: "faint", text: label }), el]); }
  function seg(label, items, cur, onPick) {
    var el = h("div", { class: "seg", role: "group", "aria-label": label });
    items.forEach(function (it) {
      var b = h("button", { type: "button", "data-filter": it[0], "aria-pressed": String(it[0] === cur), on: { click: function () {
        el.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); }); onPick(it[0]); } } }, it[1]);
      el.appendChild(b);
    });
    return el;
  }
  function recolour() {
    var dashes = Theme.seriesDashes(S.app.prefs);
    S.cs.forEach(function (x, i) { x.c.setOptions({ series: [{ key: x.m.key, label: "Bed", color: Common.seriesColour(x.m), dash: dashes[i] }] }); });
  }
  function tickSchedule() {
    clearInterval(S.timer);
    S.timer = null;
    DOM.setText(S.playBtn.lastChild, S.running ? "Pause ward" : "Resume ward");
    if (S.running) S.timer = setInterval(function () { step(); if (S.visible) renderGrid(); }, 500);
  }

  function renderGrid() {
    var list = S.beds.slice();
    if (S.q) list = list.filter(function (b) { return String(b.n).indexOf(S.q) !== -1; });
    if (S.filter === "alerts") list = list.filter(function (b) { return b.alerts.length; });
    if (S.filter === "quiet") list = list.filter(function (b) { return !b.alerts.length; });
    var key = { bed: function (b) { return b.n; }, alerts: function (b) { return -b.alerts.length * 100 + b.n; },
      hr: function (b) { return -(b.latest.heart_rate || 0); }, spo2: function (b) { return b.latest.spo2 || 0; } }[S.sort];
    list.sort(function (a, b) { return key(a) - key(b); });
    DOM.clear(S.grid);
    if (!list.length) S.grid.appendChild(h("p", { class: "faint ward-empty", text: "No beds match the search and filter." }));
    list.forEach(function (b) {
      var idx = b.n - 1;
      var card = h("button", { class: "ward-card", type: "button", role: "listitem", "data-bed": String(b.n), "aria-pressed": String(idx === S.sel),
        on: { click: function () { S.sel = idx; renderGrid(); } } }, [
        h("div", { class: "ward-card-h" }, [h("b", { text: "Bed " + b.n }), h("span", { class: "tag preview", text: "Synthetic" }),
          b.alerts.length ? h("span", { class: "ward-badge", text: b.alerts.length + " rule" + (b.alerts.length > 1 ? "s" : "") }) : h("span", { class: "faint ward-ok", text: "no rule alerts" })]),
        h("div", { class: "ward-vals" }, Common.MEAS.map(function (m) {
          var v = b.latest[m.key];
          return h("div", { class: "ward-val", style: { "--series-color": "var(" + m.cssVar + ")" } }, [h("span", { class: "faint", text: m.short }),
            h("b", { class: "num", text: v === undefined ? "—" : Number(v).toFixed(m.decimals) })]);
        })),
        h("div", { class: "faint ward-scen", text: "Scenario: " + b.scenario }),
      ]);
      S.grid.appendChild(card);
    });
    var withA = S.beds.filter(function (b) { return b.alerts.length; }).length;
    var hrs = S.beds.map(function (b) { return b.latest.heart_rate; }).filter(function (v) { return v !== undefined; });
    DOM.setText(S.sumBeds, String(S.beds.length));
    DOM.setText(S.sumAlert, String(withA));
    DOM.setText(S.sumHr, hrs.length ? (hrs.reduce(function (a, b) { return a + b; }, 0) / hrs.length).toFixed(0) + " bpm" : "—");
    DOM.setText(S.sumTime, S.beds[0].sim.elapsed.toFixed(0) + " s");
    renderDetail();
  }

  function renderDetail() {
    var b = S.beds[S.sel];
    DOM.setText(S.detailHead, "Bed " + b.n + " · " + b.scenario);
    S.cs.forEach(function (x) { x.c.draw(); });
    DOM.clear(S.detail);
    S.detail.appendChild(h("h4", { class: "sess-h", text: "Active rule alerts" }));
    if (!b.alerts.length) S.detail.appendChild(h("p", { class: "faint sim-note", text: "No rule is met right now." }));
    b.alerts.forEach(function (a) {
      S.detail.appendChild(h("div", { class: "notice warn ward-alert" }, [DOM.icon("triangle-alert"), h("div", null, [
        h("strong", { text: a.measurement + ": " }), a.explanation,
        h("dl", { class: "kv ward-alert-kv" }, [
          h("dt", { text: "Rule" }), h("dd", { text: a.rule }),
          h("dt", { text: "Previous → current" }), h("dd", { class: "num", text: a.previous + " → " + a.current + " " + a.unit + " (" + (a.change > 0 ? "+" : "") + a.change + ")" }),
          h("dt", { text: "Window" }), h("dd", { class: "num", text: a.windowS + " s (simulated time)" }),
        ]),
      ])]));
    });
    S.detail.appendChild(h("h4", { class: "sess-h", text: "Alert history" }));
    var ol = h("ol", { class: "sess-events" });
    if (!b.log.length) ol.appendChild(h("li", { class: "faint", text: "Nothing yet." }));
    b.log.slice(0, 8).forEach(function (e) { ol.appendChild(h("li", null, [h("time", { text: e.t.toFixed(0) + " s" }), h("span", { class: "msg", text: e.text })])); });
    S.detail.appendChild(ol);
    S.detail.appendChild(h("p", { class: "faint sim-note", text: Alerts.DISCLAIMER + " NEWS2 is not calculable here: no consciousness (ACVPU), air/oxygen or blood pressure data." }));
  }

  Pages.wards = { mount: mount, update: function () {}, onShow: function () { S.visible = true; renderGrid(); }, onHide: function () { S.visible = false; } };
})();
