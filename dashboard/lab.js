/*
 * K! Hacks Dashboard v0.2 - Simulation Lab (in-app modal) and Nemotron AI panel.
 *
 * Three tabs inside one <dialog>:
 *   Browser Preview      - synthetic data generated in this tab (preview_sim.js).
 *                          Its state and graph history are completely separate
 *                          from the Engine Live stream on the main page.
 *   Engine Live          - read-only view of the real Engine stream (from app.js).
 *   Nemotron AI Insights - optional, on-demand summary by a local llama-server.
 *
 * Nothing in this file sends anything to the Engine.
 */
(function () {
  "use strict";

  var T = window.Telemetry;
  var P = window.PreviewSim;
  var AI = window.AIInsights;
  var CONFIG = window.KHACKS_CONFIG || {};

  var PREVIEW_WINDOW_MS = 60000;
  var PREVIEW_TICK_MS = 100;          // one 0.1 s preview step per tick at 1x
  var AI_WINDOW_MS = 60000;

  function $(id) { return document.getElementById(id); }
  function setText(el, text) { if (el.textContent !== text) { el.textContent = text; } }

  /** Nemotron endpoint: config.js, or ?ai=http://127.0.0.1:8081 for one visit. */
  function chooseAiUrl() {
    var fromQuery = null;
    try { fromQuery = new URLSearchParams(window.location.search).get("ai"); } catch (e) { fromQuery = null; }
    return AI.normaliseBaseUrl(fromQuery || "") || AI.normaliseBaseUrl(CONFIG.nemotronUrl || "") || null;
  }
  var aiUrl = chooseAiUrl();

  // ---- Modal ----------------------------------------------------------------

  var dialog = $("lab");
  var lastFocus = null;
  var tabs = [
    { tab: $("tab-preview"), panel: $("panel-preview"), name: "preview" },
    { tab: $("tab-engine"), panel: $("panel-engine"), name: "engine" },
    { tab: $("tab-ai"), panel: $("panel-ai"), name: "ai" },
  ];
  var activeTab = "preview";

  function selectTab(name, focus) {
    tabs.forEach(function (t) {
      var on = t.name === name;
      t.tab.setAttribute("aria-selected", on ? "true" : "false");
      t.tab.tabIndex = on ? 0 : -1;
      t.panel.hidden = !on;
      if (on && focus) { t.tab.focus(); }
    });
    activeTab = name;
    if (name === "ai" && aiState.state === "unknown") {
      checkAi();
    }
    drawLab(true);
  }

  tabs.forEach(function (t, index) {
    t.tab.addEventListener("click", function () { selectTab(t.name, false); });
    t.tab.addEventListener("keydown", function (event) {
      var next = null;
      if (event.key === "ArrowRight") { next = tabs[(index + 1) % tabs.length]; }
      if (event.key === "ArrowLeft") { next = tabs[(index + tabs.length - 1) % tabs.length]; }
      if (event.key === "Home") { next = tabs[0]; }
      if (event.key === "End") { next = tabs[tabs.length - 1]; }
      if (next) { event.preventDefault(); selectTab(next.name, true); }
    });
  });

  function openLab(tabName) {
    lastFocus = document.activeElement;
    if (!dialog.open) {
      dialog.showModal();                       // native modal: traps focus, inert background
      document.documentElement.classList.add("modal-open");  // stop background scrolling
    }
    selectTab(tabName || "preview", true);
  }

  function closeLab() {
    if (dialog.open) { dialog.close(); }
  }

  dialog.addEventListener("close", function () {
    document.documentElement.classList.remove("modal-open");
    if (preview.state === "running") { pausePreview(); }  // previews pause while hidden
    if (lastFocus && typeof lastFocus.focus === "function") { lastFocus.focus(); }
  });
  // Clicking the dimmed backdrop (outside the frame) closes the Lab. Escape is
  // handled natively by <dialog> (it fires "cancel" then "close").
  dialog.addEventListener("click", function (event) {
    if (event.target === dialog) { closeLab(); }
  });
  $("lab-close").addEventListener("click", closeLab);
  $("open-lab").addEventListener("click", function () { openLab("preview"); });
  $("open-ai").addEventListener("click", function () { openLab("ai"); });

  // ---- Browser Simulation Preview -----------------------------------------

  var preview = {
    state: "stopped",       // stopped | running | paused
    scenario: "normal",
    speed: 1,
    sim: null,
    timer: null,
    histories: {},
    latest: null,
  };
  T.MEASUREMENTS.forEach(function (spec) {
    preview.histories[spec.key] = new T.History(PREVIEW_WINDOW_MS, 6100);
  });

  function selectedScenario() {
    var checked = document.querySelector('input[name="preview-scenario"]:checked');
    return checked ? checked.value : "normal";
  }

  function recordPreview() {
    var t = Math.round(preview.sim.elapsed * 1000);   // preview time in ms
    var readings = preview.sim.readings();
    T.MEASUREMENTS.forEach(function (spec) {
      preview.histories[spec.key].push(t, readings[spec.key].value);
    });
    preview.latest = readings;
  }

  function newPreview() {
    preview.scenario = selectedScenario();
    preview.sim = new P.PreviewSimulator({ scenario: preview.scenario });
    T.MEASUREMENTS.forEach(function (spec) { preview.histories[spec.key].clear(); });
    recordPreview();
  }

  function tickPreview() {
    for (var i = 0; i < preview.speed; i += 1) {
      preview.sim.step();
      recordPreview();
    }
  }

  function startPreview() {
    if (preview.state === "stopped") { newPreview(); }
    preview.state = "running";
    if (preview.timer === null) { preview.timer = window.setInterval(tickPreview, PREVIEW_TICK_MS); }
    updateTransport();
  }

  function pausePreview() {
    if (preview.state !== "running") { return; }
    preview.state = "paused";
    window.clearInterval(preview.timer);
    preview.timer = null;
    updateTransport();
  }

  function stopPreview() {
    preview.state = "stopped";
    window.clearInterval(preview.timer);
    preview.timer = null;
    updateTransport();
  }

  function resetPreview() {
    stopPreview();
    newPreview();
    updateTransport();
  }

  function updateTransport() {
    var s = preview.state;
    $("pv-start").disabled = s === "running";
    setText($("pv-start"), s === "paused" ? "Resume" : "Start");
    $("pv-pause").disabled = s !== "running";
    $("pv-stop").disabled = s === "stopped";
    Array.prototype.forEach.call(document.querySelectorAll('input[name="preview-scenario"]'), function (r) {
      r.disabled = s !== "stopped";       // change scenario only when stopped
    });
    var label = { stopped: "Stopped", running: "Running", paused: "Paused" }[s];
    setText($("pv-state"), label);
    $("pv-state").setAttribute("data-state", s);
    drawLab(true);
  }

  $("pv-start").addEventListener("click", startPreview);
  $("pv-pause").addEventListener("click", pausePreview);
  $("pv-stop").addEventListener("click", stopPreview);
  $("pv-reset").addEventListener("click", resetPreview);
  $("pv-speed").addEventListener("change", function () {
    var v = parseInt(this.value, 10);
    preview.speed = [1, 5, 10, 30].indexOf(v) === -1 ? 1 : v;
  });
  Array.prototype.forEach.call(document.querySelectorAll('input[name="preview-scenario"]'), function (r) {
    r.addEventListener("change", function () { if (preview.state === "stopped") { resetPreview(); } });
  });

  // Mini charts inside the Lab (their own canvases and history).
  var rootStyle = window.getComputedStyle(document.documentElement);
  var chartStyles = {
    font: rootStyle.getPropertyValue("--font").trim() || "sans-serif",
    grid: rootStyle.getPropertyValue("--grid").trim() || "#eee",
    muted: rootStyle.getPropertyValue("--muted").trim() || "#666",
  };
  var labCharts = {};
  T.MEASUREMENTS.forEach(function (spec) {
    var canvas = document.querySelector('.lab-charts figure[data-key="' + spec.key + '"] canvas');
    labCharts[spec.key] = new window.LineChart(canvas, {
      windowMs: PREVIEW_WINDOW_MS,
      minSpan: spec.minSpan,
      lineColor: rootStyle.getPropertyValue("--line-" + spec.key).trim() || "#333",
    });
  });

  function formatClock(seconds) {
    var s = Math.floor(seconds);
    var m = Math.floor(s / 60);
    var rest = s % 60;
    return m + ":" + (rest < 10 ? "0" : "") + rest;
  }

  function drawPreview() {
    setText($("pv-scenario"), preview.sim ? preview.sim.scenario : selectedScenario());
    setText($("pv-time"), formatClock(preview.sim ? preview.sim.elapsed : 0));
    T.MEASUREMENTS.forEach(function (spec) {
      var tile = document.querySelector('#pv-tiles .tile[data-key="' + spec.key + '"] .tile-value');
      var m = preview.latest && preview.latest[spec.key];
      setText(tile, m ? T.formatValue(m.value, spec.decimals) : "\u2014");
    });
    var now = preview.sim ? Math.round(preview.sim.elapsed * 1000) : 0;
    T.MEASUREMENTS.forEach(function (spec) {
      labCharts[spec.key].draw(preview.histories[spec.key].points, now, chartStyles);
    });
  }

  // ---- Engine Live (read-only) ------------------------------------------------

  function drawEngine() {
    var view = window.__dashboard.engineView();
    setText($("el-connection"), view.statusLabel);
    setText($("el-url"), view.url);
    setText($("el-received"), String(view.received));
    setText($("el-rate"), view.rate === null ? "\u2014" : view.rate.toFixed(1) + " msg/s");
    var latest = view.latest;
    setText($("el-sequence"), latest && latest.sequence !== null ? String(latest.sequence) : "\u2014");
    setText($("el-timestamp"), latest && latest.timestampUtc ? latest.timestampUtc : "\u2014");
    T.MEASUREMENTS.forEach(function (spec) {
      var tile = document.querySelector('#el-tiles .tile[data-key="' + spec.key + '"]');
      var m = latest && latest.measurements[spec.key];
      if (m && m.ok) {
        setText(tile.querySelector(".tile-value"), T.formatValue(m.value, spec.decimals));
        setText(tile.querySelector(".tile-unit"), T.unitLabel(m.unit));
        setText(tile.querySelector(".tile-meta"), "source: " + (m.source || "not given") + " \u00b7 quality: " + (m.quality || "not given"));
      } else {
        setText(tile.querySelector(".tile-value"), "\u2014");
        setText(tile.querySelector(".tile-unit"), "");
        setText(tile.querySelector(".tile-meta"), latest ? "not in latest message" : "no message yet");
      }
    });
  }

  // ---- Nemotron AI Insights ------------------------------------------------

  var aiState = { state: aiUrl ? "unknown" : "not-configured", detail: "", busy: false };
  var AI_LABELS = {
    "not-configured": "Model not configured",
    unknown: "Not checked",
    connecting: "Connecting\u2026",
    loading: "Model still loading",
    offline: "Local runtime offline",
    ready: "Ready",
    analysing: "Analysing\u2026",
    done: "Analysis completed",
    failed: "Analysis failed",
  };
  var CHIP_LABELS = {
    "not-configured": "not configured", unknown: "not checked", connecting: "checking",
    loading: "loading", offline: "offline", ready: "ready", analysing: "working",
    done: "ready", failed: "ready",
  };

  function setAi(state, detail) {
    aiState.state = state;
    aiState.detail = detail || "";
    var el = $("ai-state");
    el.setAttribute("data-state", state);
    setText(el, AI_LABELS[state] || state);
    var chip = $("ai-chip");
    chip.setAttribute("data-state", state);
    setText(chip, CHIP_LABELS[state] || state);
    var hint = $("ai-hint");
    if (state === "offline") {
      setText(hint, "Nemotron is not reachable at " + aiUrl + " (" + aiState.detail + "). Start it with C:\\AI\\Start_Nemotron.bat, wait about 25 seconds, then click Check connection. The rest of the dashboard keeps working without it.");
    } else if (state === "loading") {
      setText(hint, "The server is up but the model is still loading. Try again in a few seconds.");
    } else if (state === "not-configured") {
      setText(hint, "No Nemotron address is configured (config.js nemotronUrl).");
    } else if (state === "failed") {
      setText(hint, aiState.detail);
    } else if (state === "ready" || state === "done") {
      setText(hint, "Runs once per click. On a CPU-only laptop an answer can take 30\u201390 seconds.");
    }
    $("ai-run").disabled = !(state === "ready" || state === "done" || state === "failed");
    $("ai-check").disabled = state === "connecting" || state === "analysing" || state === "not-configured";
  }

  function checkAi() {
    if (!aiUrl) { setAi("not-configured"); return; }
    setAi("connecting");
    AI.checkHealth(window.fetch.bind(window), aiUrl, window.location.protocol, 4000).then(function (r) {
      if (aiState.busy) { return; }
      setAi(r.state, r.detail);
    });
  }
  $("ai-check").addEventListener("click", checkAi);

  function selectedAiStream() {
    var checked = document.querySelector('input[name="ai-stream"]:checked');
    return checked ? checked.value : "engine";
  }

  function collectStream(which) {
    if (which === "preview") {
      var now = preview.sim ? Math.round(preview.sim.elapsed * 1000) : 0;
      var hist = {};
      T.MEASUREMENTS.forEach(function (spec) { hist[spec.key] = preview.histories[spec.key].points.slice(); });
      return {
        label: "Browser Simulation Preview",
        input: {
          streamLabel: "Browser Simulation Preview (synthetic, generated in the browser)",
          histories: hist,
          latest: preview.latest,
          now: now,
          windowMs: AI_WINDOW_MS,
          context: {
            preview_scenario: preview.sim ? preview.sim.scenario : "none",
            preview_time_seconds: preview.sim ? Math.round(preview.sim.elapsed) : 0,
            scenario_transition_seconds: P.TRANSITION_SECONDS,
          },
        },
      };
    }
    var view = window.__dashboard.engineView();
    var latest = {};
    if (view.latest) {
      T.MEASUREMENTS.forEach(function (spec) {
        var m = view.latest.measurements[spec.key];
        if (m && m.ok) { latest[spec.key] = { value: m.value, unit: m.unit, source: m.source, quality: m.quality }; }
      });
    }
    return {
      label: "Engine Live (WebSocket " + view.url + ")",
      input: {
        streamLabel: "Engine Live (synthetic Engine v0.3 telemetry over WebSocket)",
        histories: view.histories,
        latest: latest,
        now: Date.now(),
        windowMs: AI_WINDOW_MS,
        context: {
          latest_sequence: view.latest && view.latest.sequence !== null ? view.latest.sequence : -1,
          engine_scenario: "unknown (not included in Engine messages)",
        },
      },
    };
  }

  function fillList(el, items) {
    while (el.firstChild) { el.removeChild(el.firstChild); }
    items.forEach(function (text) {
      var li = document.createElement("li");
      li.textContent = text;                 // never innerHTML: model text is untrusted
      el.appendChild(li);
    });
  }

  function fillTable(summary) {
    var body = $("ai-table-body");
    while (body.firstChild) { body.removeChild(body.firstChild); }
    T.MEASUREMENTS.forEach(function (spec) {
      var m = summary.measurements[spec.key];
      var tr = document.createElement("tr");
      var cells = [spec.label];
      if (m && m.available) {
        var u = m.unit ? " " + T.unitLabel(m.unit) : "";
        cells = cells.concat([m.stats.first + u, m.stats.last + u, m.stats.min + u, m.stats.max + u, m.stats.mean + u, String(m.stats.samples)]);
      } else {
        cells = cells.concat(["not available", "", "", "", "", "0"]);
      }
      cells.forEach(function (c) {
        var td = document.createElement("td");
        td.textContent = c;
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
  }

  $("ai-run").addEventListener("click", function () {
    if (aiState.busy) { return; }
    var stream = collectStream(selectedAiStream());
    var summary = AI.buildSummary(stream.input);
    if (!summary) {
      setAi("failed", "There is no data from " + stream.label + " in the last 60 seconds. Start the Engine, or start a Browser Preview, first.");
      return;
    }
    aiState.busy = true;
    setAi("analysing");
    $("ai-output").hidden = false;
    fillTable(summary);
    setText($("ai-summary"), "Waiting for Nemotron\u2026");
    fillList($("ai-warnings"), []);
    $("ai-warnings").hidden = true;
    fillList($("ai-observations"), []);
    fillList($("ai-limitations"), []);
    setText($("ai-meta"), "");
    setText($("ai-source-label"), stream.label);
    AI.analyse(window.fetch.bind(window), aiUrl, window.location.protocol, summary, 180000).then(function (result) {
      aiState.busy = false;
      if (!result.ok) {
        setText($("ai-summary"), "No AI description: " + result.error);
        setAi("failed", result.error + " Check that Nemotron is running, then try again.");
        return;
      }
      setText($("ai-summary"), result.summary);
      var warnings = AI.checkConsistency([result.summary].concat(result.observations), summary);
      var warnBox = $("ai-warnings");
      fillList(warnBox, warnings);
      warnBox.hidden = warnings.length === 0;
      fillList($("ai-observations"), result.observations);
      fillList($("ai-limitations"), result.dataLimitations.length ? result.dataLimitations : ["(none listed)"]);
      var meta = "Generated locally in " + result.seconds.toFixed(1) + " s";
      if (result.usage) { meta += " \u00b7 " + result.usage.prompt_tokens + " prompt tokens, " + result.usage.completion_tokens + " output tokens"; }
      setText($("ai-meta"), meta + ".");
      setAi("done");
    });
  });

  setText($("ai-url"), aiUrl || "not configured");
  setAi(aiState.state);

  // ---- Drawing --------------------------------------------------------------

  var lastDraw = 0;
  function drawLab(force) {
    var now = Date.now();
    if (!force && now - lastDraw < 100) { return; }
    lastDraw = now;
    if (!dialog.open) { return; }
    if (activeTab === "preview") { drawPreview(); }
    if (activeTab === "engine") { drawEngine(); }
  }
  function frame() {
    drawLab(false);
    window.requestAnimationFrame(frame);
  }

  setText($("stream-url"), window.__dashboard.engineView().url);
  newPreview();
  updateTransport();
  window.requestAnimationFrame(frame);

  // Read-only hooks for the automated browser tests.
  window.__lab = {
    previewState: function () {
      return {
        state: preview.state,
        scenario: preview.sim ? preview.sim.scenario : null,
        speed: preview.speed,
        elapsed: preview.sim ? preview.sim.elapsed : 0,
        latest: preview.latest,
        historyLength: preview.histories.heart_rate.points.length,
      };
    },
    aiState: function () { return { state: aiState.state, detail: aiState.detail, url: aiUrl }; },
  };
})();
