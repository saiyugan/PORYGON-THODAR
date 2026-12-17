/*
 * AI Insights: run the local Nemotron model on a bounded 60-second summary.
 * Observed numbers (computed by the app) and AI text are shown separately;
 * the app's own consistency check is shown next to the AI text.
 */
(function () {
  "use strict";
  var h = DOM.h;
  var S = { stream: null };

  function mount(root, app) {
    S.stream = app.streamKind();
    S.status = DOM.statusEl();
    S.detail = h("p", { class: "muted", style: { "font-size": "var(--fs-sm)" } });
    S.seg = h("div", { class: "seg", role: "group", "aria-label": "Stream to analyse" });
    ["engine", "preview"].forEach(function (k) {
      S.seg.appendChild(h("button", { type: "button", "data-stream": k, on: { click: function () { S.stream = k; render(app, true); } } },
        [DOM.icon(Common.STREAM[k].icon, "sm"), Common.STREAM[k].name]));
    });
    S.checkBtn = h("button", { class: "btn", type: "button", on: { click: function () { app.ai.check(); } } }, [DOM.icon("refresh-cw", "sm"), "Check connection"]);
    S.runBtn = h("button", { class: "btn primary", type: "button", on: { click: function () { app.ai.analyse(S.stream); } } }, [DOM.icon("scan-text", "sm"), "Analyse last 60 s"]);
    S.cancelBtn = h("button", { class: "btn ghost", type: "button", hidden: true, on: { click: function () { app.ai.cancel(); } } }, "Cancel");
    S.progress = h("div", { hidden: true, style: { display: "grid", gap: "var(--s2)" } }, [h("div", { class: "progress" }, h("i")), h("span", { class: "faint num", style: { "font-size": "var(--fs-xs)" } })]);

    var runPanel = h("section", { class: "panel" }, [
      h("div", { class: "panel-head" }, [h("h3", { text: "Local model" }), S.status]),
      h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s4)" } }, [
        S.detail,
        h("div", { class: "field" }, [h("span", { text: "Stream to analyse" }), S.seg]),
        h("div", { class: "controls" }, [S.runBtn, S.checkBtn, S.cancelBtn]),
        S.progress,
        h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" } },
          "Only a bounded numeric summary (first, last, min, max, mean and trend per measurement) is sent to Nemotron on this computer through the app. Nothing is sent to the internet. On a laptop CPU an analysis takes about 30–60 s; you can switch pages meanwhile."),
      ]),
    ]);

    S.obsBody = h("tbody");
    S.obsCaption = h("span", { class: "faint", style: { "font-size": "var(--fs-xs)" } });
    var obsPanel = h("section", { class: "panel" }, [
      h("div", { class: "panel-head" }, [h("h3", { text: "Observed values" }), S.obsCaption]),
      h("div", { class: "panel-body flush table-wrap" }, h("table", { class: "data" }, [
        h("thead", null, h("tr", null, ["Measurement", "First", "Last", "Min", "Max", "Trend"].map(function (t, i) { return h("th", { class: i ? "num" : null, text: t }); }))),
        S.obsBody,
      ])),
    ]);

    S.outMeta = h("span", { class: "faint num", style: { "font-size": "var(--fs-xs)" } });
    S.out = h("div", { class: "ai-output", style: { display: "grid", gap: "var(--s4)" } });
    var outPanel = h("section", { class: "panel" }, [
      h("div", { class: "panel-head" }, [h("h3", null, [h("span", { class: "label-ai", text: "AI interpretation" }), " · Nemotron 3 Nano 4B (local)"]), S.outMeta]),
      h("div", { class: "panel-body" }, S.out),
    ]);

    DOM.append(root, [
      h("div", { class: "notice warn" }, [DOM.icon("info"), h("div", null, [h("strong", { text: "Engineering demonstration. " }),
        "The model describes synthetic test data. Its text can be wrong and is never a diagnosis, triage or treatment advice."])]),
      h("div", { class: "ai-grid" }, [h("div", { style: { display: "grid", gap: "var(--s5)" } }, [runPanel, obsPanel]), outPanel]),
    ]);
  }

  function render(app, force) {
    var ai = app.ai;
    var st = Common.aiStatus(ai);
    S.status.set(st[0], st[1], null);
    DOM.setText(S.detail, ai.detail || (ai.state === "completed" ? "Analysis finished. Check again any time." : ai.state === "analysing" ? "Waiting for the model…" : ""));
    S.seg.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.stream === S.stream)); });
    var busy = ai.state === "analysing";
    S.runBtn.disabled = busy || ai.state === "connecting";
    S.checkBtn.disabled = busy;
    S.cancelBtn.hidden = !busy;
    S.progress.hidden = !busy;
    if (busy) DOM.setText(S.progress.lastChild, "Running for " + ((Date.now() - ai.startedAt) / 1000).toFixed(0) + " s · timeout 180 s");

    var sig = [ai.state, ai.finishedAt, ai.startedAt].join("|");
    if (!force && sig === S.sig) return;
    S.sig = sig;

    // Observed values from the summary actually sent to the model.
    DOM.clear(S.obsBody);
    var summary = ai.summary;
    if (summary) {
      DOM.setText(S.obsCaption, summary.data_stream + " · " + summary.window_seconds + " s window");
      Common.MEAS.forEach(function (m) {
        var x = summary.measurements[m.key];
        var row = h("tr");
        row.appendChild(h("td", { text: m.label }));
        if (!x || !x.available) {
          row.appendChild(h("td", { class: "faint", colspan: "5", text: "no data" }));
        } else {
          [x.stats.first, x.stats.last, x.stats.min, x.stats.max].forEach(function (v) { row.appendChild(h("td", { class: "num", text: String(v) })); });
          row.appendChild(h("td", { class: "num", text: x.stats.trend }));
        }
        S.obsBody.appendChild(row);
      });
    } else {
      DOM.setText(S.obsCaption, "");
      S.obsBody.appendChild(h("tr", null, h("td", { colspan: "6", class: "faint", text: "Run an analysis to see the exact numbers sent to the model." })));
    }

    DOM.clear(S.out);
    DOM.setText(S.outMeta, "");
    if (ai.state === "completed" && ai.result) {
      var r = ai.result;
      DOM.setText(S.outMeta, r.seconds.toFixed(1) + " s" + (r.usage ? " · " + r.usage.prompt_tokens + " prompt / " + r.usage.completion_tokens + " output tokens" : ""));
      var check = ai.warnings.length
        ? h("div", { class: "notice warn" }, [DOM.icon("triangle-alert"), h("div", null, [h("strong", { text: "Numerical consistency check: " + ai.warnings.length + " problem(s). " }), h("ul", null, ai.warnings.map(function (w) { return h("li", { text: w }); }))])])
        : h("div", { class: "notice info" }, [DOM.icon("circle-check"), h("div", null, [h("strong", { text: "Numerical consistency check passed. " }), "Every trend word the model used matches the observed values."])]);
      DOM.append(S.out, [
        h("div", null, [h("h4", { text: "Summary" }), h("p", { text: r.summary })]),
        r.observations.length ? h("div", null, [h("h4", { text: "Observations" }), h("ul", null, r.observations.map(function (o) { return h("li", { text: o }); }))]) : null,
        check,
        h("div", null, [h("h4", { text: "Data limitations" }), h("ul", null, r.dataLimitations.map(function (o) {
          var added = o.indexOf("[Added by the app]") === 0;
          return h("li", { class: added ? "muted" : null, text: o });
        }))]),
      ]);
    } else if (ai.state === "analysing") {
      S.out.appendChild(h("div", { class: "empty" }, [DOM.icon("timer"), "The model is working on your CPU. Results appear here."]));
    } else if (ai.state === "failed") {
      S.out.appendChild(h("div", { class: "notice err" }, [DOM.icon("circle-x"), h("div", null, [h("strong", { text: "No result. " }), ai.detail || "The analysis did not complete."])]));
    } else {
      S.out.appendChild(h("div", { class: "empty" }, [DOM.icon("scan-text"), "No analysis yet. Choose a stream and press Analyse."]));
    }
  }

  Pages.ai = {
    mount: mount,
    update: function (app, now, force) { render(app, force); },
    onShow: function (app) { if (app.ai.state !== "analysing" && (!app.ai.lastCheck || Date.now() - app.ai.lastCheck > 15000)) app.ai.check(); },
  };
})();
