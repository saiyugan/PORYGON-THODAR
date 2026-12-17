/* Settings: connection endpoints (loopback only), diagnostics, safe reset. No secrets are stored or shown. */
(function () {
  "use strict";
  var h = DOM.h;
  var S = {};

  function validUrl(v, kind) {
    try {
      var u = new URL(v.trim());
      var scheme = kind === "engine" || kind === "replay" ? "ws:" : "http:";
      var port = Number(u.port);
      return u.protocol === scheme && ["127.0.0.1", "localhost", "[::1]"].indexOf(u.hostname) !== -1 && port >= 1024 && port <= 65535 &&
        (u.pathname === "/" || u.pathname === "") && !u.search && !u.hash && !u.username;
    } catch (e) { return false; }
  }

  function endpointField(app, kind, label, hint) {
    var input = h("input", { class: "input mono", type: "text", spellcheck: "false", value: app.prefs.endpoints[kind], "aria-label": label });
    var msg = h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: hint });
    var save = h("button", { class: "btn sm", type: "button", on: { click: function () {
      var v = input.value.trim();
      if (!validUrl(v, kind)) {
        input.setAttribute("aria-invalid", "true");
        msg.style.color = "var(--err)";
        DOM.setText(msg, "Not accepted. Use " + (kind === "nemotron" || kind === "thodar" ? "http://" : "ws://") + "127.0.0.1:<port> (this computer only, port 1024–65535, no path).");
        return;
      }
      input.removeAttribute("aria-invalid");
      var patch = { endpoints: {} };
      patch.endpoints[kind] = v;
      app.setPrefs(patch).then(function (p) {
        input.value = p.endpoints[kind];
        msg.style.color = "";
        DOM.setText(msg, "Saved. " + hint);
      });
    } } }, "Save");
    return h("div", { class: "field" }, [h("span", { text: label }), h("div", { style: { display: "flex", gap: "var(--s2)" } }, [input, save]), msg]);
  }

  function mount(root, app) {
    S.info = h("dl", { class: "kv" });
    S.diag = h("dl", { class: "kv" });
    var resetBtn = h("button", { class: "btn", type: "button", on: { click: function () {
      if (S.confirm) {
        window.khacks.prefs.reset().then(function () { S.confirm = false; DOM.setText(resetBtn, "Reset preferences…"); app.log.add("app", "info", "Preferences reset to defaults"); });
      } else {
        S.confirm = true;
        DOM.setText(resetBtn, "Click again to confirm reset");
        setTimeout(function () { S.confirm = false; DOM.setText(resetBtn, "Reset preferences…"); }, 4000);
      }
    } } }, "Reset preferences…");

    DOM.append(root, [
      h("section", { class: "panel" }, [
        h("div", { class: "panel-head" }, [h("h3", { text: "Connections" }), h("span", { class: "tag" }, [DOM.icon("lock", "sm"), "This computer only"])]),
        h("div", { class: "panel-body grid-2" }, [
          endpointField(app, "engine", "Python Engine (WebSocket)", "Read-only. The app never sends anything to the Engine."),
          endpointField(app, "nemotron", "Nemotron (llama-server, HTTP)", "Reached only through the app's main process; never from web pages."),
          endpointField(app, "replay", "Recorded replay adapter (WebSocket)", "Separate from the Engine. Plays open, processed recordings; labelled as historical."),
          endpointField(app, "thodar", "THODAR records server (HTTP)", "Reached only through the app's main process. Changing it signs you out."),
        ]),
      ]),
      h("div", { class: "grid-2", style: { "align-items": "start" } }, [
        h("section", { class: "panel" }, [h("div", { class: "panel-head" }, h("h3", { text: "About this build" })), h("div", { class: "panel-body" }, S.info)]),
        h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Diagnostics" }),
          h("button", { class: "btn ghost sm", type: "button", on: { click: function () { refreshDiag(app); } } }, [DOM.icon("refresh-cw", "sm"), "Refresh"])]), h("div", { class: "panel-body" }, S.diag)]),
      ]),
      h("section", { class: "panel" }, [
        h("div", { class: "panel-head" }, h("h3", { text: "Reset" })),
        h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s3)" } }, [
          h("p", { class: "muted", style: { "font-size": "var(--fs-sm)" }, text: "Restores theme, colours, navigation, endpoints and visual settings to their defaults. It does not touch the Engine, Nemotron, datasets or any project file." }),
          h("div", null, resetBtn),
        ]),
      ]),
    ]);
    window.khacks.system.info().then(function (i) {
      [["App", i.name + " " + i.version], ["Electron / Chromium", i.electron + " / " + i.chromium], ["Node (main process)", i.node], ["Platform", i.platform],
        ["Packaged build", i.packaged ? "yes" : "no (development run)"], ["Preferences", i.prefsFile], ["Code signing", "Not signed (no certificate available)"]]
        .forEach(function (r) { S.info.appendChild(h("dt", { text: r[0] })); S.info.appendChild(h("dd", { text: r[1] })); });
    });
    refreshDiag(app);
  }

  function refreshDiag(app) {
    window.khacks.system.diagnostics().then(function (d) {
      var e = app.engine.snapshot(Date.now());
      DOM.clear(S.diag);
      [["Uptime", d.uptimeSeconds + " s"], ["Open windows", String(d.windows)],
        ["Blocked outgoing requests", String(d.blockedRequests) + (d.blockedHosts.length ? " (" + d.blockedHosts.join(", ") + ")" : "")],
        ["Engine messages received", String(e.received)], ["Engine reconnect attempts", String(e.reconnects)],
        ["AI state", app.ai.state], ["Events logged", String(app.log.items.length)]]
        .forEach(function (r) { S.diag.appendChild(h("dt", { text: r[0] })); S.diag.appendChild(h("dd", { class: "num", text: r[1] })); });
    });
  }

  Pages.settings = { mount: mount, onShow: function (app) { if (S.diag) refreshDiag(app); } };
})();
