/*
 * Clinical Data Lab: the dataset portfolio from data/dataset_registry.json
 * plus the aggregate-only QC reports (bundled as data/catalog.json at build).
 * The app never opens the raw-data folder.
 */
(function () {
  "use strict";
  var h = DOM.h;
  var S = { filter: "all", selected: null };
  var FILTERS = [["all", "All"], ["prepared", "Local pilot"], ["restricted", "Restricted"], ["research", "Open questions"]];
  var MEAS = [["hr", "HR"], ["spo2", "SpO₂"], ["resp_rate", "RR"], ["temperature", "Temp"], ["blood_pressure", "BP"], ["waveforms", "Waveform"]];

  function licenceTag(l) {
    if (l.name === "UNRESOLVED") return h("span", { class: "tag warn", "data-tip": "Conflicting official licence statements; not verified" }, [DOM.icon("triangle-alert", "sm"), "Unresolved"]);
    if (!l.verified) return h("span", { class: "tag err" }, [DOM.icon("circle-x", "sm"), "Unknown"]);
    return h("span", { class: "tag ok" }, [DOM.icon("check", "sm"), "Verified"]);
  }
  function popTag(d) {
    return d.population === "healthy_volunteers" ? h("span", { class: "tag warn", text: "Healthy volunteers" }) : h("span", { class: "tag", text: "Patients" });
  }
  function accessTag(d) {
    return d.access === "credentialed" ? h("span", { class: "tag err" }, [DOM.icon("lock", "sm"), "Credentialed"]) : h("span", { class: "tag", text: "Open" });
  }

  function matches(d) {
    if (S.filter === "prepared") return d.status === "PREPARED";
    if (S.filter === "restricted") return d.status === "RESTRICTED";
    if (S.filter === "research") return d.status === "NEEDS_FURTHER_RESEARCH" || !d.licence.verified;
    return true;
  }

  function mount(root, app) {
    var cat = app.catalog;
    if (!cat) {
      root.appendChild(h("div", { class: "notice err" }, [DOM.icon("circle-x"), h("div", null, "The dataset catalogue could not be loaded. Rebuild the app (npm run sync).")]));
      return;
    }
    var seg = h("div", { class: "seg", role: "group", "aria-label": "Filter datasets" });
    FILTERS.forEach(function (f) {
      seg.appendChild(h("button", { type: "button", "data-filter": f[0], "aria-pressed": String(S.filter === f[0]),
        on: { click: function () { S.filter = f[0]; seg.querySelectorAll("button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.filter === S.filter)); }); renderTable(app); } } }, f[1]));
    });
    var counts = cat.datasets.reduce(function (a, d) { a[d.status] = (a[d.status] || 0) + 1; return a; }, {});
    S.tbody = h("tbody");
    S.detail = h("div", { class: "panel-body", style: { display: "grid", gap: "var(--s5)" } });
    DOM.append(root, [
      h("div", { class: "notice info" }, [DOM.icon("info"), h("div", null, [h("strong", { text: "Metadata and dataset-level quality aggregates only. " }),
        "Raw files stay on this computer, outside the project and OneDrive; this app never opens them. Licences marked Unresolved or Unknown must not be treated as cleared for redistribution."])]),
      h("div", { class: "page-head" }, [
        h("p", { class: "muted" }, cat.datasets.length + " datasets · " + (counts.PREPARED || 0) + " with a local pilot sample · " + (counts.RESTRICTED || 0) + " restricted · catalogue built " + cat.generated.slice(0, 10)),
        seg,
      ]),
      h("div", { class: "dl-grid" }, [
        h("section", { class: "panel" }, h("div", { class: "panel-body flush table-wrap" }, h("table", { class: "data" }, [
          h("thead", null, h("tr", null, [h("th", { text: "Dataset" }), h("th", { text: "Licence" }), h("th", { text: "Local pilot" })])),
          S.tbody,
        ]))),
        h("section", { class: "panel", "aria-live": "polite" }, S.detail),
      ]),
    ]);
    S.selected = cat.datasets[0].id;
    renderTable(app);
  }

  function renderTable(app) {
    DOM.clear(S.tbody);
    var list = app.catalog.datasets.filter(matches);
    if (list.length && !list.some(function (d) { return d.id === S.selected; })) S.selected = list[0].id;
    list.forEach(function (d) {
      var tr = h("tr", { "data-clickable": "", tabindex: "0", "aria-selected": String(d.id === S.selected),
        on: {
          click: function () { S.selected = d.id; renderTable(app); },
          keydown: function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); S.selected = d.id; renderTable(app); } },
        } }, [
        h("td", { style: { width: "100%" } }, [
          h("div", { class: "clip", style: { "font-weight": "600" }, text: shortName(d) }),
          h("div", { style: { display: "flex", gap: "6px", "flex-wrap": "wrap", "margin-top": "6px" } }, [popTag(d), accessTag(d)]),
        ]),
        h("td", null, licenceTag(d.licence)),
        h("td", null, d.pilot.available ? h("span", { class: "status", "data-tone": "ok" }, [h("i", { class: "glyph" }), h("span", { text: "Prepared" })]) : h("span", { class: "faint", text: "—" })),
      ]);
      S.tbody.appendChild(tr);
    });
    if (!list.length) S.tbody.appendChild(h("tr", null, h("td", { colspan: "3", class: "faint", text: "No datasets match this filter." })));
    renderDetail(app);
  }

  function shortName(d) {
    var map = { vitaldb: "VitalDB", bidmc: "BIDMC PPG & Respiration", challenge2019: "PhysioNet Challenge 2019", mimic_iv: "MIMIC-IV", mimic_iv_demo: "MIMIC-IV Demo",
      eicu_crd: "eICU-CRD", eicu_crd_demo: "eICU-CRD Demo", barcelona_sicu: "Barcelona SICU", uq_vital_signs: "UQ Vital Signs", capnobase_tbme: "CapnoBase TBME",
      apnea_ecg: "Apnea-ECG", mitbih_arrhythmia: "MIT-BIH Arrhythmia", ptbxl: "PTB-XL", wesad: "WESAD", ppg_dalia: "PPG-DaLiA" };
    return map[d.id] || d.name;
  }

  function renderDetail(app) {
    var d = app.catalog.datasets.filter(function (x) { return x.id === S.selected; })[0];
    DOM.clear(S.detail);
    if (!d) { S.detail.appendChild(h("div", { class: "empty", text: "Select a dataset." })); return; }
    var meas = h("div", { class: "meas" }, MEAS.map(function (m) {
      var v = d.measurements[m[0]];
      var cls = v === true ? "m yes" : v === false || v === undefined || v === "UNKNOWN" ? "m" : "m part";
      var tip = v === true ? "present" : v === false ? "absent" : v === "UNKNOWN" ? "unknown" : String(v);
      return h("span", { class: cls, "data-tip": m[1] + ": " + tip, text: (v === true ? "✓ " : v === false ? "– " : "~ ") + m[1] });
    }));
    var lic = h("div", { style: { display: "grid", gap: "var(--s2)" } }, [
      h("div", { style: { display: "flex", gap: "var(--s2)", "align-items": "center", "flex-wrap": "wrap" } }, [licenceTag(d.licence), h("span", { text: d.licence.name === "UNRESOLVED" ? "Licence unresolved" : d.licence.name })]),
      d.licence.candidates.length ? h("ul", { style: { margin: "0", "padding-left": "1.2em" } }, d.licence.candidates.map(function (c) { return h("li", { class: "muted", text: c }); })) : null,
      d.licence.note ? h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: d.licence.note }) : null,
    ]);
    var signals = Object.keys(d.signals).map(function (k) { return k + ": " + d.signals[k]; }).join(" · ");
    DOM.append(S.detail, [
      h("div", null, [h("h2", { text: shortName(d) }), h("p", { class: "faint", style: { "font-size": "var(--fs-xs)", "margin-top": "4px" }, text: d.name })]),
      d.population === "healthy_volunteers" ? h("div", { class: "notice warn" }, [DOM.icon("triangle-alert"), h("div", null, [h("strong", { text: "Healthy volunteers, not patients. " }), "Never present this data as patient data or use it for deterioration claims."])]) : null,
      d.status === "RESTRICTED" ? h("div", { class: "notice err" }, [DOM.icon("lock"), h("div", null, [h("strong", { text: "Restricted (credentialed). " }), "Each person needs their own credentialing and DUA; sharing and online AI use are not allowed. Not used in this project."])]) : null,
      h("dl", { class: "kv" }, [
        h("dt", { text: "Purpose here" }), h("dd", { text: d.purpose }),
        h("dt", { text: "Setting" }), h("dd", { text: d.setting }),
        h("dt", { text: "Size / subjects" }), h("dd", { text: d.subjects + " · " + d.size.value + (d.size.verified ? "" : " (unverified)") }),
        h("dt", { text: "Registry status" }), h("dd", { class: "mono", text: d.status }),
        h("dt", { text: "Measurements" }), h("dd", null, meas),
        h("dt", { text: "Signals & sampling" }), h("dd", { text: signals }),
        h("dt", { text: "Licence" }), h("dd", null, lic),
        h("dt", { text: "Local data" }), h("dd", { text: d.pilot.available ? "Pilot sample prepared on this computer (raw files not shown)." : "None. " + (d.pilot.reason || "") }),
      ]),
      d.qc ? qcBlock(d) : null,
      d.unknowns.length ? h("div", null, [h("h4", { text: "Still unknown" }), h("ul", { style: { margin: "6px 0 0", "padding-left": "1.2em" } }, d.unknowns.map(function (u) { return h("li", { class: "muted", text: u }); }))]) : null,
      d.restrictions.length ? h("div", null, [h("h4", { text: "Restrictions" }), h("ul", { style: { margin: "6px 0 0", "padding-left": "1.2em" } }, d.restrictions.map(function (u) { return h("li", { class: "muted", text: u }); }))]) : null,
    ]);
  }

  function qcBlock(d) {
    var q = d.qc;
    var hashTone = q.allMatch ? "ok" : "err";
    return h("div", { style: { display: "grid", gap: "var(--s3)" } }, [
      h("h4", { text: "Quality check (aggregate)" }),
      h("div", null, [
        DOM.status(hashTone, q.allMatch ? "Hashes verified" : "Hash mismatch", q.matched + "/" + q.files + " files match the project manifest"),
        h("p", { class: "faint", style: { "font-size": "var(--fs-xs)", "margin-top": "4px" },
          text: q.official + " checked against the publisher's SHA256SUMS.txt; " + q.localOnly + " with a locally computed hash only (publisher lists none)." }),
      ]),
      q.missing.length ? h("div", { style: { display: "grid", gap: "var(--s2)" } }, q.missing.map(function (m) {
        var v = m[1] === null ? 0 : m[1];
        return h("div", { style: { display: "grid", "grid-template-columns": "minmax(0,1fr) 120px 56px", gap: "var(--s3)", "align-items": "center", "font-size": "var(--fs-xs)" } }, [
          h("span", { class: "clip muted", text: m[0] }),
          h("div", { class: "bar" + (v >= 50 ? " hi" : ""), role: "img", "aria-label": m[0] + " " + v + "% missing" }, h("i", { style: { width: Math.max(1, v) + "%" } })),
          h("span", { class: "num", style: { "text-align": "right" }, text: v + "%" }),
        ]);
      })) : null,
      q.missing.length ? h("p", { class: "faint", style: { "font-size": "var(--fs-2xs)" }, text: "Missing (or invalid) fraction, pooled over the pilot sample." }) : null,
      q.flags.length ? h("div", { class: "notice warn" }, [DOM.icon("triangle-alert"), h("div", null, [h("strong", { text: "Data-quality flags" }),
        h("ul", { style: { margin: "4px 0 0", "padding-left": "1.2em" } }, q.flags.map(function (f) { return h("li", { text: f }); }))])]) : h("p", { class: "faint", style: { "font-size": "var(--fs-xs)" }, text: "No data-quality flags raised." }),
    ]);
  }

  Pages.datalab = { mount: mount };
})();
