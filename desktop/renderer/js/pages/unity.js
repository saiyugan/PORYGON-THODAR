/* Unity Simulation page (main window): honest status + the entry point to the separate Unity window. */
(function () {
  "use strict";
  var h = DOM.h;
  var S = {};

  function mount(root, app) {
    S.status = DOM.statusEl();
    S.reason = h("p", { class: "muted" });
    S.dir = h("code", { class: "clip", text: "—" });
    DOM.append(root, [
      h("section", { class: "panel" }, [
        h("div", { class: "panel-head" }, [h("h3", { text: "Unity build" }), S.status]),
        h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s4)" } }, [
          S.reason,
          h("dl", { class: "kv" }, [h("dt", { text: "Build folder" }), h("dd", null, S.dir)]),
          h("div", { class: "controls" }, [
            h("button", { class: "btn primary", type: "button", on: { click: function () { window.khacks.windows.openUnity(); app.log.add("unity", "info", "Unity Simulation window opened"); } } },
              [DOM.icon("external-link", "sm"), "Open Unity Simulation window"]),
          ]),
        ]),
      ]),
      h("div", { class: "grid-2" }, [
        h("section", { class: "panel" }, [
          h("div", { class: "panel-head" }, h("h3", { text: "How it will work" })),
          h("div", { class: "panel-body" }, h("ol", { style: { margin: "0", "padding-left": "1.2em", display: "grid", gap: "var(--s2)" } }, [
            "The Unity project in unity/ is built for Windows (x86_64) as KHacksUnity.exe.",
            "Choose its build folder once, in the Unity Simulation window.",
            "Press Launch: the app starts KHacksUnity.exe as its own native window, with fixed arguments.",
            "Unity connects to the Engine itself (ws://127.0.0.1:8765, schema 0.1, read-only).",
            "Closing or crashing Unity never affects this app; Stop ends only the process the app started.",
          ].map(function (t) { return h("li", { class: "muted", text: t }); }))),
        ]),
        h("section", { class: "panel" }, [
          h("div", { class: "panel-head" }, h("h3", { text: "Current status" })),
          h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s3)" } }, [
            h("div", { class: "notice warn" }, [DOM.icon("info"), h("div", null, [h("strong", { text: "No Unity simulation exists yet. " }),
              "The unity/ folder is empty. This page and the Unity window are the integration path for a future build; nothing here pretends to be the simulation."])]),
            h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: "Launch interface and expected folder layout: docs/desktop_app_architecture.md, section “Unity window”." }),
          ]),
        ]),
      ]),
    ]);
  }

  function refresh() {
    window.khacks.unity.status().then(function (s) {
      var b = s.build;
      var tone = b.state === "available" ? "ok" : b.state === "not-configured" ? "idle" : "warn";
      var label = b.state === "available" ? "Build found" : b.state === "not-configured" ? "Not configured" : "Not available";
      if (s.process.process === "running") { tone = "ok"; label = "Running"; }
      S.status.set(tone, label, null);
      DOM.setText(S.reason, b.reason);
      DOM.setText(S.dir, s.dir || "not chosen");
      S.dir.setAttribute("title", s.dir || "");
    });
  }

  Pages.unity = { mount: mount, onShow: refresh, update: function (app, now, force) { if (force) refresh(); } };
})();
