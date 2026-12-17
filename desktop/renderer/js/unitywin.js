/*
 * Unity Simulation window: build detection, launch/stop of the separate
 * native Unity executable, and an honest "not available" state.
 * The Unity simulation itself always runs in its OWN window (KHacksUnity.exe).
 */
(function () {
  "use strict";
  var h = DOM.h;
  var S = {};

  function boot() {
    Icons.install();
    if (!window.khacks) { document.getElementById("boot-error").hidden = false; document.getElementById("boot-error").textContent = "Open this window from the app."; return; }
    window.khacks.prefs.get().then(function (p) {
      S.prefs = p;
      Theme.apply(p);
      window.khacks.prefs.onChange(function (pp) { S.prefs = pp; Theme.apply(pp); refresh(); });
      window.khacks.unity.onChange(function () { refresh(); });
      build();
      refresh();
      document.getElementById("root").hidden = false;
      requestAnimationFrame(function () { document.getElementById("boot").classList.add("done"); });
    });
  }

  function build() {
    var root = document.getElementById("root");
    S.status = DOM.statusEl();
    S.title = h("h2", { text: "Checking for a Unity build…" });
    S.reason = h("p", { class: "muted" });
    S.dir = h("code", { class: "clip", text: "—" });
    S.proc = h("p", { class: "faint num", style: { "font-size": "var(--fs-xs)" } });
    S.error = h("div", { class: "notice err", hidden: true });
    S.launch = h("button", { class: "btn primary", type: "button", on: { click: function () {
      S.launch.disabled = true;
      window.khacks.unity.launch().then(function (r) { if (!r.ok) showError(r.error); refresh(); });
    } } }, [DOM.icon("play", "sm"), "Launch Unity simulation"]);
    S.stopBtn = h("button", { class: "btn", type: "button", on: { click: function () { window.khacks.unity.stop().then(function (r) { if (!r.ok) showError(r.error); refresh(); }); } } }, [DOM.icon("square", "sm"), "Stop"]);
    S.choose = h("button", { class: "btn", type: "button", on: { click: function () { window.khacks.unity.chooseFolder().then(function () { refresh(); }); } } }, [DOM.icon("folder-open", "sm"), "Choose build folder…"]);
    S.recheck = h("button", { class: "btn ghost", type: "button", on: { click: refresh } }, [DOM.icon("refresh-cw", "sm"), "Check again"]);

    var art = h("div", { class: "unity-art" });
    art.appendChild(DOM.icon("box", "unity-art"));

    DOM.append(root, [
      h("header", { class: "window-head" }, [DOM.icon("box", "lg"), h("h1", { text: "Unity Simulation" }), S.status]),
      h("div", { class: "window-body" }, [
        h("section", { class: "panel" }, h("div", { class: "panel-body unity-stage" }, [
          art,
          h("div", { style: { display: "grid", gap: "var(--s3)" } }, [
            S.title, S.reason,
            h("dl", { class: "kv" }, [h("dt", { text: "Build folder" }), h("dd", null, S.dir)]),
            h("div", { class: "controls" }, [S.launch, S.stopBtn, S.choose, S.recheck]),
            S.proc, S.error,
          ]),
        ])),
        h("section", { class: "panel" }, [
          h("div", { class: "panel-head" }, h("h3", { text: "Launch interface (for the Unity build)" })),
          h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s3)" } }, [
            h("dl", { class: "kv" }, [
              h("dt", { text: "Executable" }), h("dd", null, h("code", { text: "KHacksUnity.exe (+ UnityPlayer.dll, KHacksUnity_Data\\)" })),
              h("dt", { text: "Arguments" }), h("dd", null, S.args = h("code", { text: "" })),
              h("dt", { text: "Data" }), h("dd", { text: "Unity reads --khacks-engine and connects to the Engine itself (schema 0.1, read-only)." }),
              h("dt", { text: "Window" }), h("dd", { text: "Unity opens its own resizable native window; this app stays usable." }),
            ]),
            h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: "No arguments from this window are passed to the process, and no shell is used. Details: docs/desktop_app_architecture.md." }),
          ]),
        ]),
      ]),
    ]);
  }

  function showError(msg) {
    DOM.clear(S.error);
    S.error.hidden = !msg;
    if (msg) DOM.append(S.error, [DOM.icon("circle-x"), h("div", null, [h("strong", { text: "Could not launch. " }), msg])]);
  }

  function refresh() {
    window.khacks.unity.status().then(function (s) {
      var b = s.build, p = s.process;
      var running = p.process === "running";
      DOM.setText(S.args, "-screen-fullscreen 0 -screen-width 1280 -screen-height 720 --khacks-engine " + S.prefs.endpoints.engine + " --khacks-launcher 1");
      DOM.setText(S.dir, s.dir || "not chosen");
      S.dir.setAttribute("title", s.dir || "");
      if (running) {
        S.status.set("ok", "Running", "pid " + p.pid);
        DOM.setText(S.title, "Unity simulation is running in its own window");
      } else if (b.state === "available") {
        S.status.set("ok", "Ready to launch", null);
        DOM.setText(S.title, "Unity build found");
      } else if (b.state === "not-configured") {
        S.status.set("idle", "Not configured", null);
        DOM.setText(S.title, "No Unity build has been chosen");
      } else {
        S.status.set("warn", "Not available", null);
        DOM.setText(S.title, "The Unity simulation is not built yet");
      }
      DOM.setText(S.reason, b.reason + (b.state !== "available" ? " The unity/ project folder is currently empty, so there is nothing to launch yet." : ""));
      S.launch.disabled = b.state !== "available" || running;
      S.stopBtn.disabled = !running;
      DOM.setText(S.proc, p.process === "idle" ? "" : "Last process state: " + p.process + (p.exitCode !== null && p.exitCode !== undefined ? " (exit code " + p.exitCode + ")" : ""));
      if (p.error) showError(p.error); else if (running) showError(null);
    });
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
