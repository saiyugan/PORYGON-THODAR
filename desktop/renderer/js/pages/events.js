/* Events & Alerts: the app's engineering event log and current engineering warnings. No clinical alarms. */
(function () {
  "use strict";
  var h = DOM.h;
  var S = { filter: "all" };
  var CATS = [["all", "All"], ["engine", "Engine"], ["preview", "Preview"], ["ai", "AI"], ["unity", "Unity"], ["app", "App"]];

  function mount(root, app) {
    var seg = h("div", { class: "seg", role: "group", "aria-label": "Filter events" });
    CATS.forEach(function (c) {
      seg.appendChild(h("button", { type: "button", "data-cat": c[0], "aria-pressed": String(S.filter === c[0]),
        on: { click: function () { S.filter = c[0]; seg.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.cat === S.filter)); }); S.sig = null; render(app); } } }, c[1]));
    });
    S.list = h("ol", { class: "event-list", "aria-live": "off" });
    S.alerts = h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s3)" } });
    DOM.append(root, [
      h("div", { class: "grid-2", style: { "grid-template-columns": "minmax(0,7fr) minmax(0,5fr)", "align-items": "start" } }, [
        h("section", { class: "panel" }, [
          h("div", { class: "panel-head" }, [h("h3", { text: "Event log" }), seg]),
          h("div", { class: "panel-body flush", style: { "max-height": "calc(100vh - 230px)", overflow: "auto" } }, S.list),
        ]),
        h("div", { style: { display: "grid", gap: "var(--s5)" } }, [
          h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Engineering warnings now" })]), S.alerts]),
          h("section", { class: "panel" }, [
            h("div", { class: "panel-head" }, [h("h3", { text: "Clinical alarms" }), h("span", { class: "tag", text: "Not implemented" })]),
            h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s3)" } }, [
              h("p", { class: "muted", text: "This app has no clinical alarms, thresholds or early-warning scores, and must not be used to monitor people. NEWS2, MEWS, qSOFA and SOFA are documented as research-only and deliberately not built." }),
              h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: "Future alert work would need a clinical owner, validated thresholds, and testing far beyond this hackathon project." }),
            ]),
          ]),
        ]),
      ]),
    ]);
  }

  function warnings(app, now) {
    var out = [];
    var e = app.engine.snapshot(now);
    if (e.state === "stale") out.push(["warn", "Engine data is stale", "No message for " + Telemetry.formatAge(e.ageMs) + "."]);
    if (e.state === "disconnected" || e.state === "reconnecting") out.push(["err", "Engine not reachable", "Retrying " + (e.url || "") + " automatically."]);
    if (e.gaps) out.push(["warn", "Sequence gaps", e.gaps + " gap(s), " + e.missing + " message(s) missing since start."]);
    if (e.malformed) out.push(["warn", "Malformed messages", e.malformed + " ignored."]);
    Common.MEAS.forEach(function (m) {
      var l = e.latest[m.key];
      if (l && l.unitMismatch) out.push(["warn", "Unexpected unit", m.label + " arrived as “" + l.unit + "”."]);
    });
    if (e.warnings && e.warnings.length) out.push(["warn", "Message format", e.warnings.join("; ")]);
    if (app.ai.state === "failed") out.push(["warn", "AI analysis failed", app.ai.detail || ""]);
    if (app.ai.warnings && app.ai.warnings.length && app.ai.state === "completed") out.push(["warn", "AI wording contradicted the data", app.ai.warnings.length + " issue(s); see AI Insights."]);
    return out;
  }

  function render(app) {
    var now = Date.now();
    var items = app.log.items.filter(function (i) { return S.filter === "all" || i.category === S.filter; });
    var sig = S.filter + ":" + app.log.items.length + ":" + (app.log.items.length ? app.log.items[app.log.items.length - 1].t : 0);
    if (sig !== S.sig) {
      S.sig = sig;
      DOM.clear(S.list);
      items.slice(-300).reverse().forEach(function (i) {
        var tone = i.level === "warn" ? "warn" : i.level === "error" ? "err" : "idle";
        S.list.appendChild(h("li", null, [
          h("time", { text: DOM.fmtClock(i.t) }),
          DOM.status(tone, i.category),
          h("span", { class: "msg", text: i.message }),
        ]));
      });
      if (!items.length) S.list.appendChild(h("li", null, h("span", { class: "faint msg", text: "No events in this category yet." })));
    }
    var w = warnings(app, now);
    var wsig = JSON.stringify(w);
    if (wsig !== S.wsig) {
      S.wsig = wsig;
      DOM.clear(S.alerts);
      if (!w.length) S.alerts.appendChild(h("div", { class: "status", "data-tone": "ok" }, [h("i", { class: "glyph" }), h("span", { text: "No engineering warnings" })]));
      w.forEach(function (x) {
        S.alerts.appendChild(h("div", { class: "notice " + (x[0] === "err" ? "err" : "warn") }, [DOM.icon(x[0] === "err" ? "circle-x" : "triangle-alert"),
          h("div", null, [h("span", { class: "tag", text: "Engineering" }), " ", h("strong", { text: x[1] + ". " }), x[2]])]));
      });
    }
  }

  Pages.events = { mount: mount, update: function (app) { render(app); } };
})();
