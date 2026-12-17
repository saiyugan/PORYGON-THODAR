/* Live Monitor: the four current measurements with units, source, quality, timing and connection details. */
(function () {
  "use strict";
  var h = DOM.h;
  var S = {};

  function mount(root, app) {
    S.banner = h("div", { class: "notice" });
    S.readouts = Common.MEAS.map(function (m) { return new Common.Readout(m, { large: true, spark: true }); });
    S.readouts.forEach(function (r) { r.el.style.setProperty("border", "0"); });
    var grid = h("section", { class: "panel", "aria-label": "Measurements" }, [
      h("div", { class: "grid-2", style: { gap: "0" } }, S.readouts.map(function (r, i) {
        var cell = h("div", { style: { "border-right": i % 2 === 0 ? "1px solid var(--line)" : "0", "border-bottom": i < 2 ? "1px solid var(--line)" : "0" } }, r.el);
        return cell;
      })),
    ]);
    S.connTitle = h("h3", { text: "Connection" });
    S.connStatus = DOM.statusEl();
    S.kv = h("dl", { class: "kv" });
    S.warn = h("div", { class: "notice warn", hidden: true });
    var conn = h("section", { class: "panel" }, [
      h("div", { class: "panel-head" }, [S.connTitle, S.connStatus]),
      h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s4)" } }, [S.kv, S.warn]),
    ]);
    DOM.append(root, [S.banner, grid, conn]);
  }

  function kvRows(rows) {
    var sig = JSON.stringify(rows);
    if (sig === S.kvSig) return;
    S.kvSig = sig;
    DOM.clear(S.kv);
    rows.forEach(function (r) {
      S.kv.appendChild(h("dt", { text: r[0] }));
      S.kv.appendChild(h("dd", { class: r[2] ? "mono" : "num", text: r[1] }));
    });
  }

  function update(app, now) {
    var kind = app.streamKind();
    var st = app.stream();
    var tNow = st.now();
    // The Engine endpoint can be pointed at the ESP32 bridge (ws://127.0.0.1:8768); its frames say source "esp32-hardware".
    var hw = false;
    if (kind === "engine") {
      var lat = app.engine.latest || {};
      hw = Object.keys(lat).some(function (k) { return lat[k] && lat[k].source === "esp32-hardware"; });
    }
    var bannerKey = kind + (hw ? ":hardware" : "");
    if (S.bannerKind !== bannerKey) {
      S.bannerKind = bannerKey;
      DOM.clear(S.banner);
      S.banner.className = "notice " + (kind === "preview" ? "preview" : "info");
      DOM.append(S.banner, kind === "preview"
        ? [DOM.icon("flask-conical"), h("div", null, [h("span", { class: "tag preview", text: "Browser Preview" }), " ", h("strong", { text: "Generated inside this app." }), " These values are synthetic and do not come from the Engine. Control them in the Simulation Lab."])]
        : hw
          ? [DOM.icon("cpu"), h("div", null, [h("span", { class: "tag engine", text: "Hardware" }), " ", h("strong", { text: "Readings from the ESP32 sensor bridge." }), " Hobby sensors, not clinical-grade (source “esp32-hardware”). A value older than 3 s is shown as stale by the bridge."])]
          : [DOM.icon("radio"), h("div", null, [h("span", { class: "tag engine", text: "Engine Live" }), " ", h("strong", { text: "Read-only telemetry from the local Python Engine." }), " The Engine's values are synthetic (source “simulated”)."])]);
    }

    if (kind === "engine") {
      var es = app.engine.snapshot(now);
      var s = Common.engineStatus(es);
      DOM.setText(S.connTitle, "Engine connection");
      S.connStatus.set(s[0], s[1], s[2]);
      S.readouts.forEach(function (r) {
        var l = es.latest[r.m.key];
        r.update(l, es.state !== "connected", l ? [
          "source " + (l.source || "—"), "quality " + (l.quality || "—"),
          "updated " + Telemetry.formatAge(now - l.at) + " ago", l.unitMismatch ? "unexpected unit" : null,
        ] : ["no data received"]);
        r.spark.draw(st.histories[r.m.key].points, Common.seriesColour(r.m), tNow, 60000);
      });
      kvRows([
        ["Address", es.url || "—", true],
        ["Message rate", es.rate ? es.rate.toFixed(1) + " messages/s" : "—"],
        ["Last sequence", es.sequence === null ? "—" : "#" + es.sequence],
        ["Last timestamp (UTC)", es.timestampUtc || "—", true],
        ["Last message", es.ageMs === null ? "—" : Telemetry.formatAge(es.ageMs) + " ago"],
        ["Schema version", es.schema || "—"],
        ["Messages received", String(es.received)],
        ["Sequence gaps / missing", es.gaps + " / " + es.missing],
        ["Sequence restarts", String(es.resets)],
        ["Reconnect attempts", String(es.reconnects)],
        ["Malformed messages", String(es.malformed)],
      ]);
      var problems = [];
      if (es.state === "stale") problems.push("No message for " + Telemetry.formatAge(es.ageMs) + " while connected.");
      if (es.warnings.length) problems.push("Message warnings: " + es.warnings.join("; "));
      if (es.state === "disconnected" || es.state === "reconnecting") problems.push("Engine not reachable" + (es.lastError ? " (" + es.lastError + ")" : "") + ". Retrying automatically; start it with: cd engine && python server.py");
      setWarn(problems);
    } else {
      var ps = app.preview.snapshot();
      var p = Common.previewStatus(ps);
      DOM.setText(S.connTitle, "Browser Preview state");
      S.connStatus.set(p[0], p[1], p[2]);
      S.readouts.forEach(function (r) {
        var l = ps.latest[r.m.key];
        r.update(l, ps.state !== "running", l ? ["source browser-preview", "quality synthetic", "preview t = " + ps.elapsed.toFixed(1) + " s"] : ["not started"]);
        r.spark.draw(st.histories[r.m.key].points, Common.seriesColour(r.m), tNow, 60000);
      });
      var progress = ps.scenario === "normal" ? "n/a (steady)" : Math.min(100, Math.round(ps.elapsed / ps.transitionSeconds * 100)) + " % of the " + ps.transitionSeconds + " s transition";
      kvRows([
        ["Scenario", ps.scenario],
        ["State", ps.state],
        ["Speed", "×" + ps.speed + " (0.1 s steps)"],
        ["Preview time", ps.elapsed.toFixed(1) + " s"],
        ["Samples generated", String(ps.samples)],
        ["Transition", progress],
        ["Timestamps", "Preview time only (no Engine sequence numbers)"],
      ]);
      setWarn([]);
    }
  }

  function setWarn(list) {
    var sig = list.join("|");
    if (sig === S.warnSig) return;
    S.warnSig = sig;
    DOM.clear(S.warn);
    S.warn.hidden = !list.length;
    if (list.length) DOM.append(S.warn, [DOM.icon("triangle-alert"), h("div", null, [h("strong", { text: "Engineering warning. " }), list.join(" ")])]);
  }

  Pages.live = { mount: mount, update: update };
})();
