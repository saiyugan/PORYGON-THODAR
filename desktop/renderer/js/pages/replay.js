/*
 * Recorded Replay: historical, openly licensed recordings played back by the
 * separate replay adapter (replay/replay_server.py, default ws://127.0.0.1:8766).
 * Its own connection, its own page and its own label; it never feeds Engine
 * Live, the Browser Preview, the Simulation Lab or hardware views.
 */
(function () {
  "use strict";
  var h = DOM.h;
  var RANGE = 10 * 60 * 1000;
  var S = { ws: null, state: "idle", status: null, catalog: null, hist: {}, latest: {}, retry: null, frames: 0 };

  function connect(app) {
    clearTimeout(S.retry);
    var url = app.prefs.endpoints.replay || "ws://127.0.0.1:8766";
    S.state = "connecting";
    try { S.ws = new WebSocket(url); } catch (e) { S.state = "disconnected"; return; }
    S.ws.onopen = function () { S.state = "connected"; S.everConnected = true; send({ cmd: "list" }); render(); };
    S.ws.onclose = function () {
      var was = S.state === "connected";
      S.state = "disconnected"; S.ws = null; render();
      // reconnect automatically only after a connection that worked (no retry storm when the adapter is not running)
      if (was && S.visible) S.retry = setTimeout(function () { connect(app); }, 3000);
    };
    S.ws.onerror = function () {};
    S.ws.onmessage = function (ev) {
      if (typeof ev.data !== "string" || ev.data.length > 200000) return;
      var m;
      try { m = JSON.parse(ev.data); } catch (e) { return; }
      if (m.message_type === "replay_catalog") { S.catalog = m; fillCatalog(); }
      else if (m.message_type === "replay_status") { var old = S.status; S.status = m; if (!old || old.dataset !== m.dataset || old.record !== m.record || old.start_s !== m.start_s) clearHist(); }
      else if (m.message_type === "replay_error") { S.err = m.error; }
      else if (m.message_type === "telemetry") onFrame(m);
      render();
    };
  }
  function send(o) { if (S.ws && S.ws.readyState === 1) S.ws.send(JSON.stringify(o)); }
  function clearHist() { Common.MEAS.forEach(function (m) { S.hist[m.key] = new Telemetry.History(RANGE, 20000); }); S.latest = {}; }
  function onFrame(m) {
    var f = Telemetry.parseFrame(JSON.stringify(m));
    if (!f || f.kind !== "telemetry") return;
    var t = Math.round(m.elapsed_seconds * 1000);
    var last = S.hist.heart_rate.points[S.hist.heart_rate.points.length - 1];
    if (last && t < last.t) clearHist(); // seek backwards: start a new trace
    Common.MEAS.forEach(function (meas) {
      var x = f.measurements[meas.key];
      var ok = x && x.ok;
      S.hist[meas.key].push(t, ok ? x.value : null);
      S.latest[meas.key] = ok ? x.value : null;
    });
    S.tNow = t;
    S.frames += 1;
  }

  function mount(root, app) {
    S.app = app;
    clearHist();
    S.conn = DOM.statusEl();
    S.dsSel = h("select", { class: "input", "aria-label": "Dataset" });
    S.recIn = h("input", { class: "input num", type: "number", min: "1", value: "1", "aria-label": "Record number" });
    S.startIn = h("input", { class: "input num", type: "number", min: "0", value: "0", "aria-label": "Window start (s)" });
    S.endIn = h("input", { class: "input num", type: "number", min: "0", placeholder: "end", "aria-label": "Window end (s)" });
    S.loadBtn = h("button", { class: "btn", type: "button", on: { click: function () {
      send({ cmd: "load", dataset: S.dsSel.value, record: Number(S.recIn.value) || 1, start_s: Number(S.startIn.value) || 0,
        end_s: S.endIn.value === "" ? null : Number(S.endIn.value) }); S.err = null; } } }, [DOM.icon("database", "sm"), "Load"]);
    S.playBtn = h("button", { class: "btn primary", type: "button", on: { click: function () { send({ cmd: S.status && S.status.state === "playing" ? "pause" : "play" }); } } }, [DOM.icon("play", "sm"), h("span", { text: "Play" })]);
    S.prevEv = h("button", { class: "btn ghost", type: "button", on: { click: function () { send({ cmd: "prev_event" }); } } }, "◀ Previous marker");
    S.nextEv = h("button", { class: "btn ghost", type: "button", on: { click: function () { send({ cmd: "next_event" }); } } }, "Next marker ▶");
    S.speedSeg = h("div", { class: "seg", role: "group", "aria-label": "Replay speed" });
    [1, 5, 10, 30, 60, 300].forEach(function (v) {
      S.speedSeg.appendChild(h("button", { type: "button", "data-speed": String(v), on: { click: function () { send({ cmd: "speed", value: v }); } } }, "×" + v));
    });
    S.seek = h("input", { type: "range", min: "0", max: "100", step: "0.1", value: "0", class: "replay-seek", "aria-label": "Playback position",
      on: { change: function () { if (S.status) send({ cmd: "seek", t_s: S.status.start_s + (S.status.duration_s - S.status.start_s) * Number(S.seek.value) / 100 }); } } });
    S.posText = h("span", { class: "num faint" });
    S.info = h("dl", { class: "kv" });
    S.readouts = Common.MEAS.map(function (m) { return new Common.Readout(m, { spark: false }); });
    S.charts = h("div", { class: "grid-2 replay-charts" });
    S.cs = Common.MEAS.map(function (m) {
      var p = h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [DOM.icon(m.icon, "sm"), h("h3", { text: m.label }), h("span", { class: "faint num", text: m.unit })])]);
      var body = h("div", { class: "panel-body" });
      p.appendChild(body);
      S.charts.appendChild(p);
      var c = new Charts.TimeChart(body, { height: 170, ariaLabel: m.label + " replay", yTitle: m.unit, unitLabel: m.unit, decimals: m.decimals, minSpan: m.minSpan,
        rangeMs: RANGE, series: [{ key: m.key, label: "Recorded", color: "#888" }], now: function () { return S.tNow || 0; },
        getPoints: function (k) { return S.hist[k].points; }, emptyText: function () { return S.state === "connected" ? "Load a record and press Play." : "Replay adapter not connected."; } });
      return { m: m, c: c };
    });
    S.help = h("div", { class: "notice info replay-help" }, [DOM.icon("info"), h("div", null, [h("strong", { text: "Replay adapter not running. " }),
      "Start it in a terminal from the project folder: ", h("code", { text: "venv\\Scripts\\python.exe replay\\replay_server.py" }),
      ", then press Connect to adapter. It serves processed, openly licensed recordings from your khacks-data folder on this computer only."])]);
    S.errBox = h("div", { class: "notice warn", hidden: true });
    S.connectBtn = h("button", { class: "btn", type: "button", on: { click: function () { if (!S.ws) connect(app); } } }, [DOM.icon("plug", "sm"), "Connect to adapter"]);

    DOM.append(root, [
      h("div", { class: "replay-banner", role: "note" }, [DOM.icon("triangle-alert", "lg"), h("div", null, [
        h("strong", { text: "RECORDED HISTORICAL DATA — NOT LIVE PATIENT MONITORING" }),
        h("span", { text: "Open research recordings replayed from files. Time is compressed by the chosen speed. Missing values stay missing." })])]),
      S.help, S.errBox,
      h("section", { class: "panel" }, [
        h("div", { class: "panel-head" }, [h("span", { class: "tag replay", text: "Recorded replay" }), h("h3", { text: "Recording" }), S.conn, S.connectBtn]),
        h("div", { class: "panel-body replay-controls" }, [
          h("label", { class: "field" }, [h("span", { text: "Dataset" }), S.dsSel]),
          h("label", { class: "field" }, [h("span", { text: "Record" }), S.recIn]),
          h("label", { class: "field" }, [h("span", { text: "From (s)" }), S.startIn]),
          h("label", { class: "field" }, [h("span", { text: "To (s)" }), S.endIn]),
          h("div", { class: "controls" }, [S.loadBtn, S.playBtn, S.prevEv, S.nextEv]),
          h("div", { class: "field" }, [h("span", { text: "Speed (recording seconds per real second)" }), S.speedSeg]),
          h("div", { class: "field replay-seek-field" }, [h("span", { text: "Timeline" }), S.seek, S.posText]),
        ]),
      ]),
      h("div", { class: "grid-2 replay-top" }, [
        h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Current values" })]),
          h("div", { class: "grid-2", style: { gap: "0" } }, S.readouts.map(function (r) { return r.el; }))]),
        h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Source" })]), h("div", { class: "panel-body" }, S.info)]),
      ]),
      S.charts,
    ]);
    document.addEventListener("khacks:theme", recolour);
    recolour();
  }
  function recolour() { S.cs.forEach(function (x) { x.c.setOptions({ series: [{ key: x.m.key, label: "Recorded", color: Common.seriesColour(x.m) }] }); }); }
  function fillCatalog() {
    DOM.clear(S.dsSel);
    var ds = (S.catalog && S.catalog.datasets) || [];
    if (!ds.length) S.dsSel.appendChild(h("option", { value: "", text: "No processed recordings found" }));
    ds.forEach(function (d) { S.dsSel.appendChild(h("option", { value: d.dataset, text: d.title + " — " + d.records + " records" })); });
  }

  function render() {
    if (!S.conn) return;
    var st = S.status;
    S.conn.set(S.state === "connected" ? "ok" : S.state === "connecting" ? "busy" : S.everConnected ? "err" : "idle",
      S.state === "connected" ? "Adapter connected" : S.state === "connecting" ? "Connecting" : "Not connected", S.app.prefs.endpoints.replay);
    S.help.hidden = S.state === "connected";
    S.connectBtn.hidden = S.state === "connected" || S.state === "connecting";
    S.errBox.hidden = !S.err;
    if (S.err) { DOM.clear(S.errBox); S.errBox.appendChild(DOM.icon("triangle-alert")); S.errBox.appendChild(h("div", { text: "Adapter: " + S.err })); }
    var loaded = st && st.dataset;
    S.playBtn.disabled = !loaded || S.state !== "connected";
    S.prevEv.disabled = S.nextEv.disabled = !loaded || !(st.events && st.events.length);
    S.loadBtn.disabled = S.state !== "connected" || !S.dsSel.value;
    DOM.setText(S.playBtn.lastChild, st && st.state === "playing" ? "Pause" : "Play");
    S.speedSeg.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(st && Number(b.dataset.speed) === st.speed)); });
    if (st && st.duration_s > st.start_s) {
      if (document.activeElement !== S.seek) S.seek.value = String((st.t_s - st.start_s) / (st.duration_s - st.start_s) * 100);
      DOM.setText(S.posText, st.t_s.toFixed(0) + " s of " + st.duration_s.toFixed(0) + " s · " + (st.events || []).length + " markers");
    } else DOM.setText(S.posText, "—");
    DOM.clear(S.info);
    var rows = loaded ? [["Dataset", st.title], ["Licence", st.licence], ["Record", String(st.record)], ["Native interval", st.native_interval],
      ["Window", st.start_s + " – " + st.end_s.toFixed(0) + " s"], ["Time compression", st.time_compression], ["State", st.state],
      ["Markers", "Engineering markers: HR change ≥ 10 bpm or SpO₂ fall ≥ 3 % within 60 s. Not clinical events."]] : [["Recording", "none loaded"]];
    rows.forEach(function (r) { S.info.appendChild(h("dt", { text: r[0] })); S.info.appendChild(h("dd", { text: r[1] })); });
    S.readouts.forEach(function (r) {
      var v = S.latest[r.m.key];
      r.update(v === undefined || v === null ? null : { value: v, unit: r.m.unit }, !loaded, [v === null ? "missing in recording" : "recorded-replay · historical"]);
    });
    S.cs.forEach(function (x) { x.c.draw(); });
  }

  Pages.replay = {
    mount: mount,
    update: function () { render(); },
    onShow: function () { S.visible = true; render(); },
    onHide: function () { S.visible = false; },
  };
})();
