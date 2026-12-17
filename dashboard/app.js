/*
 * K! Hacks Dashboard v0.2 - connects to the Engine and updates the page.
 *
 * Read-only: this page opens a WebSocket to the Engine and only listens.
 * It never calls ws.send(), so it cannot change the Engine in any way.
 *
 * Connection states shown at the top right:
 *   connecting    - first attempt to open the connection
 *   connected     - open, and messages are arriving
 *   stale         - open, but no message for more than STALE_AFTER_MS
 *   disconnected  - the connection closed; a retry is scheduled
 *   reconnecting  - a retry attempt is in progress
 */
(function () {
  "use strict";

  var T = window.Telemetry;

  var CONFIG = window.KHACKS_CONFIG || {};
  var DEFAULT_WS_URL = typeof CONFIG.engineUrl === "string" && /^wss?:\/\/[^\s]+$/i.test(CONFIG.engineUrl)
    ? CONFIG.engineUrl
    : "ws://127.0.0.1:8765";
  var HISTORY_WINDOW_MS = 60000;   // graphs show the last 60 seconds
  var HISTORY_MAX_POINTS = 6100;   // hard cap: 60 s at up to 100 Hz (ENGINE_HZ maximum)
  var RATE_WINDOW_MS = 5000;       // message rate is averaged over 5 seconds
  var STALE_AFTER_MS = 2000;       // no message for 2 s while open = stale
  var CONNECT_TIMEOUT_MS = 4000;   // give up on an attempt that never opens
  var DRAW_INTERVAL_MS = 100;      // redraw at most 10 times per second

  /** Default from config.js; optional one-visit override: index.html?ws=ws://127.0.0.1:9000 */
  function chooseUrl() {
    try {
      var requested = new URLSearchParams(window.location.search).get("ws");
      if (requested && /^wss?:\/\/[^\s]+$/i.test(requested)) {
        return requested;
      }
    } catch (error) {
      // Old browsers without URLSearchParams fall back to the default.
    }
    return DEFAULT_WS_URL;
  }

  var wsUrl = chooseUrl();

  var state = {
    connection: "connecting",
    socket: null,
    attempt: 0,                 // failed attempts in a row, for the back-off delay
    retryAt: null,              // when the next attempt starts (ms)
    retryTimer: null,
    connectTimer: null,
    lastMessageAt: null,        // dashboard clock, ms
    openedAt: null,             // when the current connection opened
    latest: null,               // last parsed telemetry message
    received: 0,
    malformed: 0,
    ignored: 0,
    lastWarning: null,
    dirty: true,
  };

  var histories = {};
  T.MEASUREMENTS.forEach(function (spec) {
    histories[spec.key] = new T.History(HISTORY_WINDOW_MS, HISTORY_MAX_POINTS);
  });
  var rateMeter = new T.RateMeter(RATE_WINDOW_MS);
  var sequences = new T.SequenceTracker();

  // ---- DOM references ------------------------------------------------------

  function $(id) { return document.getElementById(id); }

  var statusBox = $("status");
  var statusLabel = $("status-label");
  var statusDetail = $("status-detail");
  var sourceBanner = $("source-banner");
  var sourceTitle = $("source-title");
  var sourceText = $("source-text");

  var cards = {};
  var charts = {};
  var rootStyle = window.getComputedStyle(document.documentElement);
  var chartStyles = {
    font: rootStyle.getPropertyValue("--font").trim() || "sans-serif",
    grid: rootStyle.getPropertyValue("--grid").trim() || "#eee",
    muted: rootStyle.getPropertyValue("--muted").trim() || "#666",
  };

  T.MEASUREMENTS.forEach(function (spec) {
    var card = document.querySelector('.card[data-key="' + spec.key + '"]');
    cards[spec.key] = {
      root: card,
      value: card.querySelector(".card-value"),
      unit: card.querySelector(".card-unit"),
      source: card.querySelector('[data-field="source"]'),
      quality: card.querySelector('[data-field="quality"]'),
      note: card.querySelector(".card-note"),
    };
    var canvas = document.querySelector('.chart-panel[data-key="' + spec.key + '"] canvas');
    charts[spec.key] = new window.LineChart(canvas, {
      windowMs: HISTORY_WINDOW_MS,
      minSpan: spec.minSpan,
      lineColor: rootStyle.getPropertyValue("--line-" + spec.key).trim() || "#333",
    });
  });

  /** Only touch the DOM when the text actually changes. */
  function setText(element, text) {
    if (element.textContent !== text) {
      element.textContent = text;
    }
  }

  function setAttr(element, name, value) {
    if (element.getAttribute(name) !== value) {
      element.setAttribute(name, value);
    }
  }

  // ---- Connection handling -------------------------------------------------

  function setConnection(next) {
    if (state.connection !== next) {
      state.connection = next;
      state.dirty = true;
    }
  }

  function addBreakToAll(now) {
    T.MEASUREMENTS.forEach(function (spec) {
      histories[spec.key].addBreak(now);
    });
  }

  function clearTimers() {
    if (state.retryTimer !== null) {
      window.clearTimeout(state.retryTimer);
      state.retryTimer = null;
    }
    if (state.connectTimer !== null) {
      window.clearTimeout(state.connectTimer);
      state.connectTimer = null;
    }
  }

  function scheduleReconnect() {
    clearTimers();
    var delay = T.reconnectDelayMs(state.attempt);
    state.attempt += 1;
    state.retryAt = Date.now() + delay;
    setConnection("disconnected");
    state.retryTimer = window.setTimeout(function () {
      state.retryTimer = null;
      connect(true);
    }, delay);
  }

  function connect(isRetry) {
    clearTimers();
    state.retryAt = null;
    setConnection(isRetry ? "reconnecting" : "connecting");

    var socket;
    try {
      socket = new WebSocket(wsUrl);
    } catch (error) {
      state.lastWarning = "Could not open " + wsUrl + ": " + error.message;
      scheduleReconnect();
      return;
    }
    state.socket = socket;

    state.connectTimer = window.setTimeout(function () {
      state.connectTimer = null;
      if (socket.readyState === WebSocket.CONNECTING) {
        socket.close();  // onclose below schedules the next attempt
      }
    }, CONNECT_TIMEOUT_MS);

    socket.onopen = function () {
      if (state.socket !== socket) { return; }
      if (state.connectTimer !== null) {
        window.clearTimeout(state.connectTimer);
        state.connectTimer = null;
      }
      state.attempt = 0;
      state.lastMessageAt = null;
      state.openedAt = Date.now();
      sequences.newConnection();
      rateMeter.clear();
      setConnection("connected");
    };

    socket.onmessage = function (event) {
      if (state.socket !== socket) { return; }
      handleFrame(event.data, Date.now());
    };

    // Every failed or closed connection ends in onclose; reconnect from there only.
    socket.onerror = function () {};

    socket.onclose = function () {
      if (state.socket !== socket) { return; }
      state.socket = null;
      addBreakToAll(Date.now());
      scheduleReconnect();
    };
  }

  // ---- Incoming messages ---------------------------------------------------

  function handleFrame(data, now) {
    var parsed = T.parseFrame(data);

    if (parsed.kind === "malformed") {
      state.malformed += 1;
      state.lastWarning = "Malformed message skipped (" + parsed.reason + ").";
      state.dirty = true;
      return;
    }
    if (parsed.kind === "ignored") {
      state.ignored += 1;
      state.lastWarning = "Non-telemetry message ignored (" + parsed.reason + ").";
      state.dirty = true;
      return;
    }

    state.received += 1;
    state.lastMessageAt = now;
    rateMeter.record(now);

    var step = sequences.observe(parsed.sequence);
    if (step === "reset") {
      // The Engine restarted (or the numbers went backwards): do not join the lines.
      addBreakToAll(now);
    }

    T.MEASUREMENTS.forEach(function (spec) {
      var m = parsed.measurements[spec.key];
      // A value in an unexpected unit is shown on its card but kept off the
      // graph, whose axis is labelled with the schema unit.
      if (m.ok && !m.unitMismatch) {
        histories[spec.key].push(now, m.value);
      } else {
        histories[spec.key].addBreak(now);
      }
    });

    if (parsed.warnings.length > 0) {
      state.lastWarning = "Message " + (parsed.sequence === null ? "?" : parsed.sequence) +
        ": " + parsed.warnings.join("; ") + ".";
    }

    state.latest = parsed;
    state.dirty = true;
  }

  // ---- Rendering -----------------------------------------------------------

  function updateConnectionState(now) {
    if (state.socket && state.socket.readyState === WebSocket.OPEN) {
      // Silence is counted from the last message, or from the moment the
      // connection opened if nothing has arrived on it yet.
      var since = state.lastMessageAt === null ? state.openedAt : Math.max(state.lastMessageAt, state.openedAt);
      var silentFor = since === null ? null : now - since;
      if (silentFor !== null && silentFor > STALE_AFTER_MS) {
        setConnection("stale");
      } else if (state.connection === "stale" && silentFor !== null && silentFor <= STALE_AFTER_MS) {
        setConnection("connected");
      }
    }
  }

  var STATUS_LABELS = {
    connecting: "Connecting",
    connected: "Connected",
    stale: "Receiving stale data",
    disconnected: "Disconnected",
    reconnecting: "Reconnecting",
  };

  function renderStatus(now) {
    setAttr(statusBox, "data-state", state.connection);
    setText(statusLabel, STATUS_LABELS[state.connection]);

    var age = state.lastMessageAt === null ? null : now - state.lastMessageAt;
    var detail;
    if (state.connection === "connected") {
      detail = age === null ? "Connected, waiting for the first message" : "Last update " + T.formatAge(age) + " ago";
    } else if (state.connection === "stale") {
      detail = age === null ? "Connected, but no message has arrived" : "No new message for " + T.formatAge(age);
    } else if (state.connection === "disconnected") {
      var wait = state.retryAt === null ? 0 : Math.max(0, state.retryAt - now);
      detail = "Engine not reachable. Retrying in " + (wait / 1000).toFixed(1) + " s";
    } else if (state.connection === "reconnecting") {
      detail = "Trying " + wsUrl + "…";
    } else {
      detail = "Opening " + wsUrl + "…";
    }
    setText(statusDetail, detail);
  }

  function renderSourceBanner() {
    if (!state.latest) {
      return;
    }
    var sources = [];
    T.MEASUREMENTS.forEach(function (spec) {
      var m = state.latest.measurements[spec.key];
      if (m.ok) {
        var s = m.source === null ? "(not given)" : m.source;
        if (sources.indexOf(s) === -1) { sources.push(s); }
      }
    });
    if (sources.length === 1 && sources[0] === "simulated") {
      setAttr(sourceBanner, "data-kind", "simulated");
      setText(sourceTitle, "Simulated data");
      setText(sourceText, "Every value comes from the Engine's software simulator (source: simulated). These are synthetic numbers, not measurements from a person or a sensor.");
    } else if (sources.length === 0) {
      setAttr(sourceBanner, "data-kind", "unknown");
      setText(sourceTitle, "No valid measurements");
      setText(sourceText, "The latest message did not contain any readable measurement.");
    } else {
      setAttr(sourceBanner, "data-kind", "other");
      setText(sourceTitle, "Data source as reported by the Engine");
      setText(sourceText, "source: " + sources.join(", ") + ". Check each card for its own source and quality.");
    }
  }

  function renderCards(now) {
    var stale = state.connection !== "connected";
    T.MEASUREMENTS.forEach(function (spec) {
      var card = cards[spec.key];
      setAttr(card.root, "data-stale", stale && state.latest ? "true" : "false");
      if (!state.latest) {
        return;
      }
      var m = state.latest.measurements[spec.key];
      if (!m.ok) {
        setText(card.value, "—");
        setText(card.unit, "");
        setText(card.source, "source: —");
        setText(card.quality, "quality: —");
        setAttr(card.quality, "data-notice", "false");
        setText(card.note, "Not shown: " + m.problem + " in message " +
          (state.latest.sequence === null ? "?" : state.latest.sequence) + ".");
        return;
      }
      setText(card.value, T.formatValue(m.value, spec.decimals));
      setText(card.unit, T.unitLabel(m.unit));
      setText(card.source, "source: " + (m.source === null ? "not given" : m.source));
      setText(card.quality, "quality: " + (m.quality === null ? "not given" : m.quality));
      setAttr(card.quality, "data-notice", m.quality !== "valid" ? "true" : "false");
      var note = "";
      if (m.unitMismatch) {
        note = "Unit is \"" + m.unit + "\" (expected \"" + spec.expectedUnit + "\"); shown as received, not graphed.";
      } else if (stale) {
        note = "Last value received " + T.formatAge(now - state.lastMessageAt) + " ago.";
      }
      setText(card.note, note);
    });
  }

  function renderTech(now) {
    var latest = state.latest;
    setText($("t-url"), wsUrl);
    setText($("t-state"), STATUS_LABELS[state.connection]);
    setText($("t-sequence"), latest && latest.sequence !== null ? String(latest.sequence) : "—");
    setText($("t-timestamp"), latest && latest.timestampUtc ? latest.timestampUtc : "—");
    setText($("t-elapsed"), latest && latest.elapsedSeconds !== null ? latest.elapsedSeconds.toFixed(1) + " s" : "—");
    setText($("t-age"), state.lastMessageAt === null ? "—" : T.formatAge(now - state.lastMessageAt) + " ago");
    var rate = rateMeter.rate(now);
    setText($("t-rate"), rate === null ? "—" : rate.toFixed(1) + " msg/s");
    setText($("t-schema"), latest ? (latest.schemaVersion === null ? "missing" : latest.schemaVersion) : "—");
    setText($("t-received"), String(state.received));
    setText($("t-bad"), state.malformed + " / " + state.ignored);
    setText($("t-gaps"), sequences.gaps + " (" + sequences.missing + ")");
    setText($("t-resets"), String(sequences.resets));
    var warning = $("t-warning");
    if (state.lastWarning) {
      setText(warning, "Last notice: " + state.lastWarning);
      warning.hidden = false;
    }
  }

  function renderCharts(now) {
    T.MEASUREMENTS.forEach(function (spec) {
      histories[spec.key].prune(now);
      charts[spec.key].draw(histories[spec.key].points, now, chartStyles);
    });
  }

  var lastDraw = 0;
  function frame() {
    var now = Date.now();
    if (now - lastDraw >= DRAW_INTERVAL_MS) {
      lastDraw = now;
      updateConnectionState(now);
      renderStatus(now);
      renderSourceBanner();
      renderCards(now);
      renderTech(now);
      renderCharts(now);
      state.dirty = false;
    }
    window.requestAnimationFrame(frame);
  }

  // Keep the state correct even when the tab is in the background
  // (browsers pause requestAnimationFrame there).
  window.setInterval(function () { updateConnectionState(Date.now()); }, 500);

  // Read-only snapshot for the automated browser tests (dashboard/tests).
  window.__dashboard = {
    snapshot: function () {
      var now = Date.now();
      var lengths = {};
      var oldestAgeMs = {};
      T.MEASUREMENTS.forEach(function (spec) {
        var pts = histories[spec.key].points;
        lengths[spec.key] = pts.length;
        oldestAgeMs[spec.key] = pts.length ? now - pts[0].t : null;
      });
      return {
        url: wsUrl,
        connection: state.connection,
        received: state.received,
        malformed: state.malformed,
        ignored: state.ignored,
        sequenceGaps: sequences.gaps,
        sequenceMissing: sequences.missing,
        sequenceResets: sequences.resets,
        latest: state.latest ? JSON.parse(JSON.stringify(state.latest)) : null,
        historyLengths: lengths,
        historyOldestAgeMs: oldestAgeMs,
        rate: rateMeter.rate(now),
        lastWarning: state.lastWarning,
      };
    },
    /**
     * Read-only view of the Engine Live stream for the Simulation Lab and the
     * AI Insights panel (copies, so callers cannot change dashboard state).
     */
    engineView: function () {
      var copies = {};
      T.MEASUREMENTS.forEach(function (spec) {
        copies[spec.key] = histories[spec.key].points.slice();
      });
      return {
        url: wsUrl,
        connection: state.connection,
        statusLabel: STATUS_LABELS[state.connection],
        received: state.received,
        lastMessageAt: state.lastMessageAt,
        latest: state.latest ? JSON.parse(JSON.stringify(state.latest)) : null,
        histories: copies,
        windowMs: HISTORY_WINDOW_MS,
        rate: rateMeter.rate(Date.now()),
      };
    },
  };

  // ---- Online (https) version: explain Chrome's Local Network Access permission ----
  // An https page (for example the Vercel deployment) may only reach ws://127.0.0.1
  // after the user allows it. Show how, and the current permission state.
  function isLoopbackWs(url) {
    try {
      var host = new URL(url).hostname.replace(/^\[|\]$/g, "");
      return host === "localhost" || host === "::1" || /^127(\.\d{1,3}){3}$/.test(host);
    } catch (error) {
      return false;
    }
  }
  if (window.location.protocol === "https:" && isLoopbackWs(wsUrl)) {
    var help = $("lna-help");
    var lnaState = $("lna-state");
    help.hidden = false;
    try {
      navigator.permissions.query({ name: "loopback-network" }).then(function (status) {
        lnaState.textContent = status.state;
        status.addEventListener("change", function () { lnaState.textContent = status.state; });
      }, function () {
        lnaState.textContent = "not reported by this browser";
      });
    } catch (error) {
      lnaState.textContent = "not reported by this browser";
    }
  }

  connect(false);
  window.requestAnimationFrame(frame);
})();
