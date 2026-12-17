/*
 * Main window controller: boot, navigation, the two streams, the AI
 * controller, the event log, and snapshots for the Simulation Lab window.
 */
(function () {
  "use strict";
  var h = DOM.h;

  var NAV = [
    { group: "THODAR Records", items: [
      { id: "records", label: "Records Overview", icon: "folder-open", sub: "Patient records you can access, and follow-ups needing attention" },
      { id: "patients", label: "Patients", icon: "heart-pulse", sub: "History, encounters, medication journey and follow-ups across hospitals" },
      { id: "account", label: "Account", icon: "lock", sub: "Your sign-in, role and hospital" },
    ] },
    { group: "Monitor", items: [
      { id: "overview", label: "Overview", icon: "layout-dashboard", sub: "System status at a glance" },
      { id: "live", label: "Live Monitor", icon: "activity", sub: "Current measurements, source and connection" },
      { id: "trends", label: "Trends & Graphs", icon: "chart-line", sub: "Time series of the selected stream" },
      { id: "wards", label: "Ward View", icon: "layout-grid", sub: "Eight simulated beds with explainable rule alerts" },
      { id: "replay", label: "Recorded Replay", icon: "rotate-ccw", sub: "Historical open recordings - not live monitoring" },
    ] },
    { group: "Analyse", items: [
      { id: "lab", label: "Simulation Lab", icon: "flask-conical", window: true, sub: "Opens in its own window" },
      { id: "ai", label: "AI Insights", icon: "scan-text", sub: "Local Nemotron summary of a time window" },
      { id: "imaging", label: "Imaging Lab", icon: "scan", sub: "Local image preview and practice-model inference" },
      { id: "datalab", label: "Clinical Data Lab", icon: "database", sub: "Dataset portfolio and aggregate quality checks" },
    ] },
    { group: "System", items: [
      { id: "events", label: "Events & Alerts", icon: "scroll-text", sub: "Engineering events and warnings (no clinical alarms)" },
      { id: "unity", label: "Unity Simulation", icon: "box", sub: "Launches the Unity build in its own window" },
      { id: "appearance", label: "Appearance", icon: "palette", sub: "Theme, colours, chart palettes and Visual Lab" },
      { id: "settings", label: "Settings", icon: "sliders-horizontal", sub: "Connections, diagnostics and reset" },
    ] },
  ];

  var app = window.App = {
    prefs: null, catalog: null, unity: null, page: null, mounted: {},
    log: new Streams.EventLog(500),
  };

  function bootError(msg) {
    var e = document.getElementById("boot-error");
    e.textContent = msg;
    e.hidden = false;
  }

  app.setPrefs = function (patch) {
    return window.khacks.prefs.set(patch).then(function (p) { applyPrefs(p); return p; });
  };

  function applyPrefs(p) {
    var old = app.prefs;
    app.prefs = p;
    Theme.apply(p);
    document.getElementById("shell").classList.toggle("collapsed", !!p.sidebarCollapsed);
    renderCollapse();
    if (old && old.endpoints.engine !== p.endpoints.engine) {
      app.log.add("app", "info", "Engine address changed to " + p.endpoints.engine);
      app.engine.start(p.endpoints.engine);
    }
    if (old && old.endpoints.nemotron !== p.endpoints.nemotron) app.ai.check();
    renderStreamSwitch();
  }

  // --------------------------------------------------------------- nav
  function buildNav() {
    var nav = document.getElementById("nav");
    NAV.forEach(function (g) {
      var group = h("div", { class: "nav-group" }, [h("h4", { text: g.group })]);
      g.items.forEach(function (it) {
        var btn = h("button", {
          class: "nav-item", type: "button", "data-nav": it.id, "data-tip": it.label + (it.window ? " (opens a window)" : ""),
          on: { click: function () { it.window ? openLab() : go(it.id); } },
        }, [DOM.icon(it.icon), h("span", { class: "label", text: it.label })]);
        if (it.window) btn.appendChild(h("span", { class: "hint" }, DOM.icon("external-link", "sm")));
        group.appendChild(btn);
      });
      nav.appendChild(group);
    });
    document.getElementById("collapse").addEventListener("click", function () {
      app.setPrefs({ sidebarCollapsed: !app.prefs.sidebarCollapsed });
    });
  }

  function renderCollapse() {
    var b = document.getElementById("collapse");
    DOM.clear(b);
    var c = app.prefs.sidebarCollapsed;
    DOM.append(b, [DOM.icon(c ? "panel-left-open" : "panel-left-close", "sm"), h("span", { class: "txt", text: c ? "" : "Collapse" })]);
    b.setAttribute("aria-label", c ? "Expand sidebar" : "Collapse sidebar");
  }

  function findItem(id) {
    for (var i = 0; i < NAV.length; i += 1) for (var j = 0; j < NAV[i].items.length; j += 1) if (NAV[i].items[j].id === id) return NAV[i].items[j];
    return null;
  }

  function go(id) {
    var item = findItem(id);
    if (!item || item.window || !Pages[id]) id = "overview", item = findItem("overview");
    var content = document.getElementById("content");
    if (app.page && Pages[app.page].onHide) Pages[app.page].onHide(app);
    Object.keys(app.mounted).forEach(function (k) { app.mounted[k].hidden = k !== id; });
    if (!app.mounted[id]) {
      var root = h("div", { class: "page", "data-page": id });
      content.appendChild(root);
      app.mounted[id] = root;
      Pages[id].mount(root, app);
    }
    app.mounted[id].hidden = false;
    app.page = id;
    document.querySelectorAll("[data-nav]").forEach(function (b) {
      if (b.dataset.nav === id) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
    });
    DOM.setText(document.getElementById("page-title"), item.label);
    DOM.setText(document.getElementById("page-sub"), item.sub);
    document.getElementById("stream-switch").hidden = ["overview", "live", "trends"].indexOf(id) === -1;
    content.scrollTop = 0;
    if (Pages[id].onShow) Pages[id].onShow(app);
    tick(true);
    if (app.prefs.lastPage !== id) app.setPrefs({ lastPage: id });
  }
  app.go = go;

  function openLab() {
    window.khacks.windows.openLab();
    app.log.add("app", "info", "Simulation Lab window opened");
  }
  app.openLab = openLab;

  // --------------------------------------------------------------- streams
  app.stream = function () { return app.prefs.activeStream === "preview" ? app.preview : app.engine; };
  app.streamKind = function () { return app.prefs.activeStream === "preview" ? "preview" : "engine"; };

  function renderStreamSwitch() {
    var el = document.getElementById("stream-switch");
    DOM.clear(el);
    ["engine", "preview"].forEach(function (k) {
      var s = Common.STREAM[k];
      el.appendChild(h("button", {
        type: "button", "data-stream": k, "aria-pressed": String(app.streamKind() === k),
        on: { click: function () {
          if (app.streamKind() === k) return;
          app.log.add("app", "info", "Display stream switched to " + s.name + " by the user");
          app.setPrefs({ activeStream: k });
        } },
      }, [DOM.icon(s.icon, "sm"), s.name]));
    });
  }

  // --------------------------------------------------------------- tick
  var lastBroadcast = 0;
  var footSig = {};
  /** Update a status element only when its content changes (no DOM churn). */
  function footStatus(id, tone, label, detail) {
    var sig = tone + "|" + label + "|" + detail;
    if (footSig[id] === sig) return;
    footSig[id] = sig;
    var holder = document.getElementById(id);
    DOM.clear(holder);
    var s = DOM.status(tone, label, detail);
    s.removeAttribute("role");
    s.querySelector(".txt") && s.querySelector(".txt").classList.add("clip");
    holder.appendChild(s);
    holder.setAttribute("data-tip", label + ": " + (detail || ""));
  }
  app.footStatus = footStatus;
  function tick(force) {
    var now = Date.now();
    var e = app.engine.snapshot(now), p = app.preview.snapshot();
    var es = Common.engineStatus(e), as = Common.aiStatus(app.ai);
    footStatus("foot-engine", es[0], "Engine", es[1]);
    footStatus("foot-ai", as[0], "AI", as[1]);
    if (app.page && Pages[app.page].update && !document.hidden) Pages[app.page].update(app, now, force);
    if (now - lastBroadcast > 190) {
      lastBroadcast = now;
      var evs = app.log.items.filter(function (i) { return i.category === "preview" || i.category === "engine"; }).slice(-8);
      app.bus.send({ type: "snapshot", engine: e, preview: p, events: evs });
    }
  }

  // --------------------------------------------------------------- boot
  function boot() {
    Icons.install();
    if (!window.khacks || !window.khacks.desktop) {
      bootError("This page is part of the K! Hacks Monitor desktop app and must be opened from the app.");
      return;
    }
    Promise.all([
      window.khacks.prefs.get(),
      fetch("data/catalog.json").then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }),
    ]).then(function (res) {
      app.catalog = res[1];
      app.engine = new Streams.EngineStream(app.log);
      app.preview = new Streams.PreviewStream(app.log);
      app.ai = new AIController(app);
      app.bus = new Bus("main");
      applyPrefs(res[0]);
      app.bus.on(function (msg) {
        if (msg.type === "preview") app.preview.command(msg.action, msg.value);
        if (msg.type === "hello") tick(true);
      });
      window.khacks.prefs.onChange(function (pp) { applyPrefs(pp); });
      window.khacks.unity.onChange(function (s) { app.log.add("unity", s.error ? "warn" : "info", "Unity process: " + s.process + (s.error ? " — " + s.error : "")); });
      ["state"].forEach(function (ev) {
        app.engine.on(ev, function (d) { if (d.state === "disconnected") app.log.add("engine", "warn", "Engine not reachable at " + app.engine.url + "; still retrying every 5 s"); });
      });
      app.ai.on("change", function () { if (app.page === "ai") tick(true); });
      buildNav();
      app.log.add("app", "info", "KHacks Monitor started");
      app.engine.start(app.prefs.endpoints.engine);
      app.ai.check();
      document.getElementById("shell").hidden = false;
      go(app.prefs.lastPage || "overview");
      setInterval(tick, 250);
      document.addEventListener("visibilitychange", function () { if (!document.hidden) tick(true); });
      requestAnimationFrame(function () { document.getElementById("boot").classList.add("done"); });
    }).catch(function (err) {
      bootError("The app could not start: " + (err && err.message ? err.message : "unknown error"));
    });
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
