/*
 * THODAR hospital dashboard: Records overview, Patients (list + record) and Account.
 *
 * All data comes from the THODAR backend through window.khacks.thodar (the
 * main process holds the login token; this page never sees it). The backend
 * decides what each user may see; role checks here only hide controls that
 * would be refused anyway. Nothing is invented: missing values are shown as
 * unavailable, and failed requests are shown as errors, never as empty data.
 */
(function () {
  "use strict";
  var h = DOM.h;
  var M = window.RecordsModel;
  var MAX_OVERVIEW_PATIENTS = 25; // follow-ups are fetched per patient (no aggregate endpoint yet)

  // ================================================================ shared state
  var R = window.Records = {
    app: null,
    session: { signedIn: false, user: null },
    hospitals: {},
    notice: null,            // message shown on the sign-in panel (e.g. session ended)
    views: [],               // render callbacks of mounted pages
    pendingPatient: null,    // patient id to open when the Patients page shows
  };

  function api() { return window.khacks && window.khacks.thodar; }
  function user() { return R.session && R.session.user; }
  function role() { return user() ? user().role : null; }
  function hospitalName(id) {
    if (!id) return "Not recorded";
    return R.hospitals[id] ? R.hospitals[id].name : "Hospital " + M.shortId(id);
  }

  function setSession(s, notice) {
    var was = R.session && R.session.signedIn;
    R.session = s && s.signedIn ? s : { signedIn: false, user: null };
    R.notice = notice || null;
    if (!R.session.signedIn) R.hospitals = {};
    if (!R.session.signedIn) resetData(); // never keep one user's records around for the next
    if (was !== R.session.signedIn && R.app) {
      R.app.log.add("app", "info", R.session.signedIn ? "Signed in to THODAR records (" + M.roleLabel(role()) + ")" : "Signed out of THODAR records");
    }
    R.views.forEach(function (v) { v(); });
    // After signing in, load what the visible records page needs.
    if (R.session.signedIn && R.app && RECORD_PAGES.indexOf(R.app.page) !== -1) Pages[R.app.page].onShow();
  }
  var RECORD_PAGES = ["records", "patients", "account"];

  /** Every backend call goes through here so an ended session is noticed everywhere. */
  R.call = function (op, params) {
    return api().call(op, params).then(function (r) {
      if (!r || typeof r !== "object") return { ok: false, kind: "malformed" };
      if (!r.ok && r.kind === "unauthenticated" && R.session.signedIn) setSession(null, r.message);
      return r;
    }, function () { return { ok: false, kind: "unavailable" }; });
  };

  function loadHospitals() {
    return R.call("hospitals.list").then(function (r) {
      if (r.ok && r.data && Array.isArray(r.data.items)) {
        R.hospitals = {};
        r.data.items.forEach(function (x) { R.hospitals[x.id] = x; });
      }
    });
  }

  R.refreshSession = function () {
    return api().session().then(function (s) {
      var changed = !!s.signedIn !== !!R.session.signedIn || (s.user && user() && s.user.id !== user().id);
      if (changed) {
        R.session = s.signedIn ? s : { signedIn: false, user: null };
        if (!s.signedIn) resetData();
        return (s.signedIn ? loadHospitals() : Promise.resolve()).then(function () { R.views.forEach(function (v) { v(); }); });
      }
      R.session = s.signedIn ? s : R.session;
      return null;
    });
  };

  R.openPatient = function (id) {
    R.pendingPatient = id;
    R.app.go("patients");
  };

  // ================================================================ small UI parts
  function badge(info, extraCls) {
    return h("span", { class: "rec-badge" + (extraCls ? " " + extraCls : ""), "data-tone": info.tone || "idle" }, info.label);
  }
  function sourceBadges(source, verification) {
    return h("span", { class: "rec-badges" }, [badge(M.sourceInfo(source)), verification ? badge(M.verificationInfo(verification)) : null]);
  }
  function loading(text) {
    return h("div", { class: "empty", role: "status" }, [DOM.icon("refresh-cw"), h("span", { text: text || "Loading…" })]);
  }
  function empty(text) {
    return h("div", { class: "empty" }, [DOM.icon("info"), h("span", { text: text })]);
  }
  function errorBox(r, retry) {
    return h("div", { class: "notice err", role: "alert" }, [DOM.icon("circle-x"), h("div", null, [
      h("span", { text: M.errorText(r) + " " }),
      retry ? h("button", { class: "btn sm", type: "button", on: { click: retry } }, [DOM.icon("refresh-cw", "sm"), "Try again"]) : null,
    ])]);
  }
  function panel(title, right, body, cls) {
    return h("section", { class: "panel" + (cls ? " " + cls : "") }, [
      h("div", { class: "panel-head" }, [h("h3", { text: title }), right || null]),
      h("div", { class: "panel-body" }, body),
    ]);
  }
  function refreshBtn(fn, label) {
    return h("button", { class: "btn sm", type: "button", on: { click: fn } }, [DOM.icon("refresh-cw", "sm"), label || "Refresh"]);
  }
  function syntheticTag(isSynthetic) {
    return isSynthetic ? h("span", { class: "tag warn", title: "Invented demonstration data, not a real person" }, "Synthetic") : null;
  }

  // ================================================================ sign-in panel
  function signInPanel() {
    var loginIn = h("input", { class: "input", type: "text", autocomplete: "username", spellcheck: "false", "aria-label": "Login name", maxlength: "80" });
    var pwIn = h("input", { class: "input", type: "password", autocomplete: "current-password", "aria-label": "Password", maxlength: "200" });
    var msg = h("p", { class: "rec-form-msg", role: "status", "aria-live": "polite" });
    var server = h("p", { class: "faint rec-small" }, "Checking the records server…");
    var btn = h("button", { class: "btn primary", type: "submit" }, [DOM.icon("lock", "sm"), "Sign in"]);
    if (R.notice) { msg.textContent = R.notice; msg.dataset.tone = "warn"; }

    api().health().then(function (r) {
      DOM.clear(server);
      if (r.ok) DOM.append(server, [DOM.status("ok", "Records server reachable"), " ", h("span", { class: "mono", text: (R.session.server || "") })]);
      else DOM.append(server, DOM.status("err", "Records server not reachable", M.errorText(r)));
    });

    var form = h("form", { class: "rec-login", novalidate: true, on: { submit: function (ev) {
      ev.preventDefault();
      if (!loginIn.value.trim() || !pwIn.value) { msg.textContent = "Enter your login name and password."; msg.dataset.tone = "warn"; return; }
      btn.disabled = true;
      msg.textContent = "Signing in…";
      msg.dataset.tone = "idle";
      api().login(loginIn.value, pwIn.value).then(function (r) {
        pwIn.value = "";
        btn.disabled = false;
        if (!r || !r.ok) { msg.textContent = M.errorText(r); msg.dataset.tone = "err"; return; }
        R.session = r.data;
        loadHospitals().then(function () { setSession(r.data); });
      }, function () {
        btn.disabled = false;
        msg.textContent = M.errorText({ ok: false, kind: "unavailable" });
        msg.dataset.tone = "err";
      });
    } } }, [
      h("label", { class: "field" }, [h("span", { text: "Login name" }), loginIn]),
      h("label", { class: "field" }, [h("span", { text: "Password" }), pwIn]),
      btn, msg,
    ]);
    setTimeout(function () { loginIn.focus(); }, 0);
    return h("div", { class: "rec-signin" }, [
      h("section", { class: "panel" }, [
        h("div", { class: "panel-head" }, [h("h3", { text: "Sign in to THODAR records" }), h("span", { class: "tag" }, [DOM.icon("lock", "sm"), "This computer only"])]),
        h("div", { class: "panel-body" }, [
          h("p", { class: "muted rec-small", text: "Patient records come from the local THODAR server. What you can see depends on your role and on what each patient has shared with your hospital. Every view is logged." }),
          form, server,
          h("p", { class: "faint rec-small", text: "Development demo accounts are created by the seed script; their passwords are in backend\\var\\dev_credentials.txt on this computer. All demo records are synthetic." }),
        ]),
      ]),
    ]);
  }

  /** Mount helper: shows the sign-in panel or the page body. */
  function gated(root, renderBody) {
    function view() {
      DOM.clear(root);
      if (!api()) { root.appendChild(errorBox({ ok: false, kind: "unavailable" })); return; }
      if (!R.session.signedIn) { root.appendChild(signInPanel()); return; }
      renderBody(root);
    }
    R.views.push(view);
    return view;
  }

  // ================================================================ overview page
  var O = { data: null, seq: 0 };

  function loadOverview(view) {
    var seq = ++O.seq;
    O.data = { loading: true };
    view();
    R.call("patients.list").then(function (r) {
      if (seq !== O.seq) return;
      if (!r.ok) { O.data = { error: r }; view(); return; }
      var patients = (r.data && Array.isArray(r.data.items)) ? r.data.items : null;
      if (!patients) { O.data = { error: { ok: false, kind: "malformed" } }; view(); return; }
      var subset = patients.slice(0, MAX_OVERVIEW_PATIENTS);
      Promise.all(subset.map(function (p) {
        return R.call("followups.list", { patientId: p.id }).then(function (fr) { return { p: p, r: fr }; });
      })).then(function (rows) {
        if (seq !== O.seq) return;
        var follow = [], failed = 0;
        rows.forEach(function (x) {
          if (!x.r.ok || !x.r.data || !Array.isArray(x.r.data.items)) { failed += 1; return; }
          x.r.data.items.forEach(function (f) { follow.push({ patient: x.p, f: f }); });
        });
        O.data = { patients: patients, follow: follow, failed: failed, capped: patients.length > subset.length, at: Date.now() };
        view();
      });
    });
  }

  function overviewBody(root) {
    var u = user(), view = O.view;
    var head = h("section", { class: "panel rec-who" }, h("div", { class: "panel-body" }, [
      h("div", null, [h("div", { class: "rec-who-name", text: u.display_name }),
        h("div", { class: "muted rec-small" }, [M.roleLabel(u.role), u.hospital_id ? " · " + hospitalName(u.hospital_id) : ""])]),
      refreshBtn(function () { loadOverview(view); }),
    ]));
    root.appendChild(head);

    if (u.role === "hospital_admin") {
      root.appendChild(h("div", { class: "notice info" }, [DOM.icon("info"), h("div", null, [
        h("strong", { text: "Administrator account. " }),
        "Hospital administrators manage staff accounts and do not have access to patient records. Staff accounts are listed under Account.",
      ])]));
      return;
    }
    var d = O.data;
    if (!d || d.loading) { root.appendChild(loading("Loading accessible records…")); return; }
    if (d.error) { root.appendChild(errorBox(d.error, function () { loadOverview(view); })); return; }

    var open = d.follow.filter(function (x) { return M.followUpInfo(x.f.status).open; });
    var overdue = open.filter(function (x) { return x.f.is_overdue; });
    root.appendChild(h("div", { class: "rec-stats" }, [
      stat(String(d.patients.length), d.patients.length === 1 ? "Accessible patient record" : "Accessible patient records"),
      stat(String(open.length), "Open follow-ups", open.length ? "warn" : null),
      stat(String(overdue.length), "Overdue follow-ups", overdue.length ? "err" : null),
    ]));
    if (d.failed) root.appendChild(h("div", { class: "notice warn" }, [DOM.icon("triangle-alert"), h("span", { text: "Follow-ups for " + d.failed + " record(s) could not be loaded, so the counts above may be incomplete." })]));
    if (d.capped) root.appendChild(h("div", { class: "notice info" }, [DOM.icon("info"), h("span", { text: "Follow-ups are summarised for the first " + MAX_OVERVIEW_PATIENTS + " records only." })]));

    var attention = M.sortFollowUps(open.map(function (x) { return x.f; }));
    var byId = {};
    open.forEach(function (x) { byId[x.f.id] = x.patient; });
    var fuBody = attention.length ? h("div", { class: "table-wrap" }, h("table", { class: "data" }, [
      h("thead", null, h("tr", null, ["Patient", "Follow-up", "Due", "Status", "Requested by", ""].map(function (t) { return h("th", { text: t }); }))),
      h("tbody", null, attention.map(function (f) {
        var p = byId[f.id];
        return h("tr", { "data-overdue": f.is_overdue ? "true" : null }, [
          h("td", null, [h("strong", { text: M.personName(p) }), " ", syntheticTag(p.is_synthetic)]),
          h("td", { text: f.description }),
          h("td", { text: f.due_date ? M.fmtDate(f.due_date) : "No due date" }),
          h("td", null, f.is_overdue ? badge({ label: "Overdue", tone: "err" }) : badge({ label: M.followUpInfo(f.status).label, tone: "warn" })),
          h("td", { text: hospitalName(f.responsible_hospital_id) }),
          h("td", null, h("button", { class: "btn sm", type: "button", on: { click: function () { R.openPatient(p.id); } } }, "Open record")),
        ]);
      })),
    ])) : empty("No open follow-ups in the records you can access.");
    root.appendChild(panel("Follow-ups needing attention", h("span", { class: "faint rec-small", text: "Overdue first" }), fuBody));

    var recent = d.patients.slice().sort(function (a, b) { return Date.parse(b.updated_at) - Date.parse(a.updated_at); }).slice(0, 5);
    root.appendChild(panel("Recently updated records", null, recent.length ? h("ul", { class: "rec-list" }, recent.map(function (p) {
      return h("li", null, [
        h("button", { class: "linkish", type: "button", on: { click: function () { R.openPatient(p.id); } } }, M.personName(p)),
        " ", syntheticTag(p.is_synthetic),
        h("span", { class: "faint rec-small", text: "  updated " + M.fmtDateTime(p.updated_at) }),
      ]);
    })) : empty("No patient records are currently accessible to your account.")));
  }

  function stat(value, label, tone) {
    return h("div", { class: "rec-stat", "data-tone": tone || "idle" }, [h("b", { class: "num", text: value }), h("span", { text: label })]);
  }

  // ================================================================ patients page
  var P = { list: null, q: "", selected: null, rec: null, tab: "summary", seq: 0, listSeq: 0 };

  function loadList() {
    var seq = ++P.listSeq;
    P.list = { loading: true };
    renderList();
    return R.call("patients.list").then(function (r) {
      if (seq !== P.listSeq) return;
      P.list = r.ok && r.data && Array.isArray(r.data.items) ? { items: r.data.items } : { error: r.ok ? { ok: false, kind: "malformed" } : r };
      renderList();
    });
  }

  function selectPatient(id) {
    P.selected = id;
    P.tab = "summary";
    loadRecord();
    renderList();
  }

  function loadRecord() {
    var id = P.selected, seq = ++P.seq;
    if (!id) { P.rec = null; renderDetail(); return; }
    P.rec = { loading: true };
    renderDetail();
    var ops = ["patient.get", "encounters.list", "medications.list", "followups.list", "observations.list"];
    Promise.all(ops.map(function (op) { return R.call(op, { patientId: id }); })).then(function (rs) {
      if (seq !== P.seq) return;
      var first = rs[0];
      if (!first.ok) { P.rec = { error: first }; renderDetail(); return; }
      function items(r) { return r.ok && r.data && Array.isArray(r.data.items) ? r.data.items : null; }
      P.rec = {
        patient: first.data,
        encounters: items(rs[1]), medications: items(rs[2]), followups: items(rs[3]), observations: items(rs[4]),
        errors: { encounters: rs[1], medications: rs[2], followups: rs[3], observations: rs[4] },
      };
      if (role() === "patient") {
        Promise.all([R.call("grants.list", { patientId: id }), R.call("accessLog.list", { patientId: id })]).then(function (x) {
          if (seq !== P.seq) return;
          P.rec.grants = x[0];
          P.rec.log = x[1];
          renderDetail();
        });
      }
      renderDetail();
    });
  }

  function patientsBody(root) {
    if (role() === "hospital_admin") {
      root.appendChild(h("div", { class: "notice info" }, [DOM.icon("info"), h("span", { text: "Hospital administrators do not have access to patient records. This is enforced by the records server." })]));
      return;
    }
    P.listEl = h("div", { class: "rec-list-body" });
    P.detailEl = h("div", { class: "rec-detail" });
    var search = h("input", { class: "input", type: "search", placeholder: "Filter by name or ID", "aria-label": "Filter patients", value: P.q,
      on: { input: function () { P.q = search.value; renderList(); } } });
    root.appendChild(h("div", { class: "rec-split" }, [
      h("section", { class: "panel rec-list-panel" }, [
        h("div", { class: "panel-head" }, [h("h3", { text: "Patients you can access" }), refreshBtn(function () { loadList(); }, "")]),
        h("div", { class: "panel-body" }, [search, P.listEl]),
      ]),
      P.detailEl,
    ]));
    renderList();
    renderDetail();
  }

  function renderList() {
    var el = P.listEl;
    if (!el) return;
    DOM.clear(el);
    var L = P.list;
    if (!L || L.loading) { el.appendChild(loading("Loading patients…")); return; }
    if (L.error) { el.appendChild(errorBox(L.error, loadList)); return; }
    if (!L.items.length) { el.appendChild(empty("No patient records are currently accessible to your account. A record appears here when it is registered at your hospital or a patient shares it with your hospital.")); return; }
    var q = P.q.trim().toLowerCase();
    var shown = L.items.filter(function (p) { return !q || M.personName(p).toLowerCase().indexOf(q) !== -1 || p.id.indexOf(q) === 0; });
    if (!shown.length) { el.appendChild(empty("No patients match this filter.")); return; }
    el.appendChild(h("ul", { class: "rec-patients", role: "list" }, shown.map(function (p) {
      var age = M.ageYears(p.date_of_birth);
      return h("li", null, h("button", { type: "button", class: "rec-patient", "aria-current": p.id === P.selected ? "true" : null,
        on: { click: function () { selectPatient(p.id); } } }, [
        h("span", { class: "rec-patient-name" }, [M.personName(p), " ", syntheticTag(p.is_synthetic)]),
        h("span", { class: "faint rec-small", text: [age !== null ? age + " y" : "Age unavailable", p.sex || null, "ID " + M.shortId(p.id)].filter(Boolean).join(" · ") }),
      ]));
    })));
  }

  var TABS = [["summary", "Summary"], ["encounters", "Encounters"], ["medications", "Medication journey"],
    ["followups", "Follow-ups"], ["observations", "Observations"], ["access", "Sharing & access"]];

  function renderDetail() {
    var el = P.detailEl;
    if (!el) return;
    DOM.clear(el);
    var rec = P.rec;
    if (!P.selected || !rec) { el.appendChild(h("section", { class: "panel" }, empty("Select a patient to see their record."))); return; }
    if (rec.loading) { el.appendChild(h("section", { class: "panel" }, loading("Loading record…"))); return; }
    if (rec.error) { el.appendChild(errorBox(rec.error, loadRecord)); return; }
    var p = rec.patient, u = user();
    var age = M.ageYears(p.date_of_birth);

    var access = u.role === "patient" ? "This is your own record."
      : u.role === "caregiver" ? "The patient has shared this record with you. Hospital clinical notes are not shown to caregivers."
      : "Your hospital has an active access grant for this record (registration or patient consent). Every view is logged and visible to the patient.";

    el.appendChild(h("section", { class: "panel rec-head" }, h("div", { class: "panel-body" }, [
      h("div", { class: "rec-head-main" }, [
        h("h2", { class: "rec-name" }, [M.personName(p), " ", syntheticTag(p.is_synthetic)]),
        h("dl", { class: "rec-facts" }, [
          fact("Patient ID", h("span", { class: "mono", title: p.id, text: M.shortId(p.id) + "…" })),
          fact("Date of birth", p.date_of_birth ? M.fmtDate(p.date_of_birth) + (age !== null ? " (" + age + " y)" : "") : "Unavailable"),
          fact("Sex", p.sex || "Unavailable"),
          fact("Record status", p.record_status),
          fact("Last updated", M.fmtDateTime(p.updated_at)),
        ]),
      ]),
      h("div", { class: "rec-head-side" }, [
        h("p", { class: "rec-small muted" }, [DOM.icon("lock", "sm"), " ", access]),
        refreshBtn(loadRecord),
      ]),
    ])));

    var tabs = TABS.filter(function (t) { return t[0] !== "access" || u.role === "patient" || u.role === "clinician"; });
    var seg = h("div", { class: "seg rec-tabs", role: "tablist", "aria-label": "Record sections" });
    tabs.forEach(function (t) {
      var badgeTxt = t[0] === "followups" && rec.followups ? M.summariseFollowUps(rec.followups).overdue : 0;
      seg.appendChild(h("button", { type: "button", role: "tab", "aria-selected": String(P.tab === t[0]), "aria-pressed": String(P.tab === t[0]),
        on: { click: function () { P.tab = t[0]; renderDetail(); } } }, [t[1], badgeTxt ? h("span", { class: "rec-count", "data-tone": "err", text: String(badgeTxt) }) : null]));
    });
    el.appendChild(seg);
    var body = h("div", { class: "rec-tab-body", role: "tabpanel" });
    el.appendChild(body);
    ({ summary: tabSummary, encounters: tabEncounters, medications: tabMedications, followups: tabFollowUps,
      observations: tabObservations, access: tabAccess }[P.tab] || tabSummary)(body, rec);
  }

  function fact(k, v) { return h("div", null, [h("dt", { text: k }), h("dd", null, v)]); }

  function sectionError(rec, key) {
    return rec[key] ? null : errorBox(rec.errors[key], loadRecord);
  }

  // -------------------------------------------------------------- summary tab
  function tabSummary(body, rec) {
    var u = user();
    var open = rec.followups ? M.sortFollowUps(rec.followups.filter(function (f) { return M.followUpInfo(f.status).open; })) : null;
    body.appendChild(panel("Unresolved follow-ups", null, sectionError(rec, "followups") ||
      (open.length ? h("div", { class: "rec-stack" }, open.map(function (f) { return followUpCard(f, rec, false); })) : empty("No unresolved follow-ups."))));

    var active = rec.medications ? rec.medications.filter(function (m) { return m.status === "active"; }) : null;
    body.appendChild(panel("Active medications", h("span", { class: "faint rec-small", text: "Prescribed is not the same as taken" }), sectionError(rec, "medications") ||
      (active.length ? h("ul", { class: "rec-list" }, active.map(function (m) {
        var j = M.medicationJourney(m), last = j.events[j.events.length - 1];
        return h("li", null, [
          h("strong", { text: m.name }), " ", h("span", { class: "muted", text: [m.dose, m.frequency].filter(Boolean).join(", ") }), " ",
          sourceBadges(m.source, m.verification),
          h("div", { class: "faint rec-small", text: last ? "Latest event: " + M.eventInfo(last.event_type).label + ", " + M.fmtDateTime(last.occurred_at) : "No events recorded." }),
        ]);
      })) : empty("No active medications recorded."))));

    var latestEnc = rec.encounters && rec.encounters[0];
    body.appendChild(panel("Most recent encounter", null, sectionError(rec, "encounters") ||
      (latestEnc ? encounterCard(latestEnc, rec, u) : empty("No encounters recorded."))));

    if (rec.observations) {
      var latest = {};
      rec.observations.forEach(function (o) { if (!latest[o.code]) latest[o.code] = o; });
      var codes = Object.keys(latest);
      body.appendChild(panel("Latest recorded observations", h("span", { class: "faint rec-small", text: "As recorded; no baseline applied" }),
        codes.length ? h("div", { class: "table-wrap" }, h("table", { class: "data" }, h("tbody", null, codes.map(function (c) {
          var o = latest[c];
          return h("tr", null, [h("td", { text: M.observationLabel(c) }), h("td", { class: "num", text: M.observationValue(o) }),
            h("td", { text: M.fmtDateTime(o.observed_at) }), h("td", null, sourceBadges(o.source, o.verification))]);
        })))) : empty("No observations recorded.")));
    } else {
      body.appendChild(panel("Latest recorded observations", null, sectionError(rec, "observations")));
    }
  }

  // ----------------------------------------------------------- encounters tab
  function encounterCard(e, rec, u) {
    var other = M.isOtherHospital(e.hospital_id, u);
    var linked = [];
    var nObs = (rec.observations || []).filter(function (o) { return o.encounter_id === e.id; }).length;
    var nMed = (rec.medications || []).filter(function (m) { return m.prescribing_encounter_id === e.id; }).length;
    var nFu = (rec.followups || []).filter(function (f) { return f.encounter_id === e.id; }).length;
    if (nObs) linked.push(nObs + " observation" + (nObs > 1 ? "s" : ""));
    if (nMed) linked.push(nMed + " medication" + (nMed > 1 ? "s" : ""));
    if (nFu) linked.push(nFu + " follow-up" + (nFu > 1 ? "s" : ""));
    return h("article", { class: "rec-card" + (other ? " other-hospital" : "") }, [
      h("div", { class: "rec-card-head" }, [
        h("strong", { text: e.hospital_name }),
        other ? badge({ label: "Another hospital", tone: "info" }) : badge({ label: "Your hospital", tone: "idle" }),
        badge({ label: M.lookup(M.ENCOUNTER_TYPE, e.encounter_type, e.encounter_type), tone: "idle" }),
        badge({ label: M.lookup(M.ENCOUNTER_STATUS, e.status, e.status), tone: e.status === "in_progress" ? "ok" : "idle" }),
      ]),
      h("dl", { class: "rec-facts" }, [
        fact("Started", M.fmtDateTime(e.started_at)),
        fact("Ended", e.ended_at ? M.fmtDateTime(e.ended_at) : "Not recorded"),
        fact("Responsible clinician", e.responsible_user_name || "Not recorded"),
        fact("Reason", e.reason || "Not recorded"),
      ]),
      e.clinical_notes ? h("div", { class: "rec-notes" }, [h("span", { class: "faint rec-small", text: "Clinical notes (clinicians only)" }), h("p", { text: e.clinical_notes })])
        : e.clinical_notes_restricted ? h("p", { class: "faint rec-small", text: "Clinical notes exist but are visible to clinicians only." }) : null,
      linked.length ? h("p", { class: "faint rec-small", text: "Linked to this encounter: " + linked.join(", ") }) : null,
    ]);
  }

  function tabEncounters(body, rec) {
    var err = sectionError(rec, "encounters");
    if (err) { body.appendChild(err); return; }
    if (!rec.encounters.length) { body.appendChild(empty("No encounters recorded for this patient.")); return; }
    body.appendChild(h("div", { class: "rec-stack" }, rec.encounters.map(function (e) { return encounterCard(e, rec, user()); })));
  }

  // ---------------------------------------------------------- medication tab
  function tabMedications(body, rec) {
    var err = sectionError(rec, "medications");
    if (err) { body.appendChild(err); return; }
    body.appendChild(h("div", { class: "notice info" }, [DOM.icon("info"), h("div", null, [
      h("strong", { text: "Reading the medication journey. " }),
      "Each step is shown separately: prescribed, dispensed, administered by staff, and doses the patient or caregiver reported as taken or missed. " +
      "A prescription does not show the medicine was obtained, and a patient report is not verified intake. " +
      "Timing next to observations does not show that a medication caused a change.",
    ])]));
    if (!rec.medications.length) { body.appendChild(empty("No medications recorded for this patient.")); return; }
    var people = M.knownPeople(rec.encounters);
    body.appendChild(h("div", { class: "rec-stack" }, rec.medications.map(function (m) { return medicationCard(m, people); })));
  }

  function medicationCard(m, people) {
    var j = M.medicationJourney(m);
    var prescriber = m.prescriber_user_id ? (people[m.prescriber_user_id] || "Clinician " + M.shortId(m.prescriber_user_id))
      : m.prescriber_name_text ? m.prescriber_name_text + " (as reported)" : "Not recorded";
    return h("article", { class: "rec-card" }, [
      h("div", { class: "rec-card-head" }, [
        h("strong", { text: m.name }),
        badge({ label: M.lookup(M.MEDICATION_STATUS, m.status, m.status), tone: m.status === "active" ? "ok" : m.status === "discontinued" ? "err" : "idle" }),
        sourceBadges(m.source, m.verification),
      ]),
      h("dl", { class: "rec-facts" }, [
        fact("Dose", m.dose || "Not recorded"), fact("Frequency", m.frequency || "Not recorded"), fact("Route", m.route || "Not recorded"),
        fact("Prescriber", prescriber), fact("Hospital", m.hospital_id ? hospitalName(m.hospital_id) : "Not recorded"),
        fact("Start", m.start_date ? M.fmtDate(m.start_date) : "Not recorded"), fact("End", m.end_date ? M.fmtDate(m.end_date) : "Not recorded"),
      ]),
      h("ul", { class: "rec-facts-list" }, j.facts.map(function (t) { return h("li", { text: t }); })),
      j.events.length ? h("ol", { class: "rec-timeline", "aria-label": "Medication events in time order" }, j.events.map(function (ev) {
        var info = M.eventInfo(ev.event_type);
        var by = people[ev.recorded_by_user_id];
        return h("li", { "data-tone": info.tone }, [
          h("span", { class: "rec-dot", "aria-hidden": "true" }),
          h("div", null, [
            h("div", { class: "rec-tl-head" }, [h("strong", { text: info.label }), h("time", { class: "faint rec-small", text: M.fmtDateTime(ev.occurred_at) }), sourceBadges(ev.source, ev.verification)]),
            h("p", { class: "faint rec-small", text: info.note + (by ? " Recorded by " + by + "." : "") + (ev.note ? " Note: " + ev.note : "") }),
          ]),
        ]);
      })) : empty("No medication events recorded."),
    ]);
  }

  // ------------------------------------------------------------ follow-ups tab
  function followUpCard(f, rec, withActions) {
    var info = M.followUpInfo(f.status);
    var enc = f.encounter_id && rec.encounters ? rec.encounters.filter(function (e) { return e.id === f.encounter_id; })[0] : null;
    var card = h("article", { class: "rec-card rec-fu", "data-overdue": f.is_overdue ? "true" : null }, [
      h("div", { class: "rec-card-head" }, [
        h("strong", { text: f.description }),
        f.is_overdue ? badge({ label: "Overdue", tone: "err" }) : null,
        badge({ label: info.label, tone: info.open ? "warn" : "ok" }),
      ]),
      h("dl", { class: "rec-facts" }, [
        fact("Due", f.due_date ? M.fmtDate(f.due_date) : "No due date set"),
        fact("Requested by", hospitalName(f.responsible_hospital_id)),
        fact("From encounter", enc ? enc.hospital_name + ", " + M.fmtDateTime(enc.started_at) : f.encounter_id ? "Encounter " + M.shortId(f.encounter_id) : "Not linked"),
        fact("Recorded", M.fmtDateTime(f.created_at)),
        f.resolved_at ? fact("Resolved", M.fmtDateTime(f.resolved_at)) : null,
        f.resolution_note ? fact("Resolution", f.resolution_note) : null,
      ]),
    ]);
    if (withActions && role() === "clinician") card.appendChild(followUpEditor(f));
    return card;
  }

  function followUpEditor(f) {
    var sel = h("select", { class: "input", "aria-label": "New status" }, Object.keys(M.FOLLOW_UP).map(function (k) {
      return h("option", { value: k, selected: k === f.status ? true : null }, M.FOLLOW_UP[k].label);
    }));
    var note = h("input", { class: "input", type: "text", maxlength: "1000", placeholder: "Resolution note (optional)", "aria-label": "Resolution note" });
    var msg = h("span", { class: "rec-form-msg rec-small", role: "status" });
    var save = h("button", { class: "btn sm", type: "button", on: { click: function () {
      save.disabled = true;
      msg.textContent = "Saving…";
      msg.dataset.tone = "idle";
      R.call("followup.update", { patientId: P.selected, followUpId: f.id, body: { status: sel.value, resolution_note: note.value.trim() } }).then(function (r) {
        save.disabled = false;
        if (!r.ok) { msg.textContent = M.errorText(r); msg.dataset.tone = "err"; return; }
        if (R.app) R.app.log.add("app", "info", "Follow-up status updated in THODAR records");
        loadRecord();
      });
    } } }, "Update");
    return h("div", { class: "rec-fu-edit" }, [sel, note, save, msg]);
  }

  function tabFollowUps(body, rec) {
    var err = sectionError(rec, "followups");
    if (err) { body.appendChild(err); return; }
    if (!rec.followups.length) { body.appendChild(empty("No follow-ups recorded for this patient.")); return; }
    if (role() === "clinician") body.appendChild(h("p", { class: "faint rec-small", text: "Updating a follow-up is recorded under your name and hospital, and appears in the patient's access history." }));
    body.appendChild(h("div", { class: "rec-stack" }, M.sortFollowUps(rec.followups).map(function (f) { return followUpCard(f, rec, true); })));
  }

  // ---------------------------------------------------------- observations tab
  function tabObservations(body, rec) {
    var err = sectionError(rec, "observations");
    if (err) { body.appendChild(err); return; }
    body.appendChild(h("div", { class: "notice info" }, [DOM.icon("info"), h("span", { text: "Values are shown exactly as recorded, with their source. No personal baseline or clinical threshold is applied in this version. Simulated and replayed values are labelled and are not measurements of this patient." })]));
    if (!rec.observations.length) { body.appendChild(empty("No observations recorded for this patient.")); return; }
    var encById = {};
    (rec.encounters || []).forEach(function (e) { encById[e.id] = e; });
    body.appendChild(h("div", { class: "table-wrap" }, h("table", { class: "data" }, [
      h("thead", null, h("tr", null, ["Observed", "Measurement", "Value", "Source", "Quality", "Encounter"].map(function (t) { return h("th", { text: t }); }))),
      h("tbody", null, rec.observations.map(function (o) {
        var e = encById[o.encounter_id];
        return h("tr", null, [
          h("td", { text: M.fmtDateTime(o.observed_at) }), h("td", { text: M.observationLabel(o.code) }),
          h("td", { class: "num", text: M.observationValue(o) }), h("td", null, sourceBadges(o.source, o.verification)),
          h("td", { text: o.quality }), h("td", { text: e ? e.hospital_name : o.encounter_id ? "Encounter " + M.shortId(o.encounter_id) : "Not linked" }),
        ]);
      })),
    ])));
  }

  // ------------------------------------------------------- sharing & access tab
  function tabAccess(body, rec) {
    if (role() !== "patient") {
      body.appendChild(h("div", { class: "notice info" }, [DOM.icon("lock"), h("span", { text: "Who this record is shared with, and its access history, are visible to the patient only (enforced by the records server). Your hospital can see this record because it holds an active access grant; your views are recorded in that history." })]));
      return;
    }
    if (!rec.grants || !rec.log) { body.appendChild(loading("Loading sharing and access history…")); return; }
    body.appendChild(panel("Shared with", null, !rec.grants.ok ? errorBox(rec.grants, loadRecord) : rec.grants.data.items.length
      ? h("ul", { class: "rec-list" }, rec.grants.data.items.map(function (g) {
        var who = g.relationship_type === "treating_hospital" ? hospitalName(g.grantee_hospital_id) : "Caregiver account " + M.shortId(g.grantee_user_id);
        return h("li", null, [h("strong", { text: who }), " ",
          badge({ label: g.status === "active" ? "Active" : "Revoked", tone: g.status === "active" ? "ok" : "idle" }), " ",
          badge({ label: g.basis === "registration" ? "Registering hospital" : "Your consent", tone: "idle" }),
          h("div", { class: "faint rec-small", text: "Since " + M.fmtDateTime(g.granted_at) + (g.expires_at ? " · expires " + M.fmtDateTime(g.expires_at) : "") + (g.revoked_at ? " · revoked " + M.fmtDateTime(g.revoked_at) : "") + (g.purpose ? " · " + g.purpose : "") })]);
      })) : empty("Not shared with anyone.")));
    body.appendChild(panel("Access history", h("span", { class: "faint rec-small", text: "Newest first" }), !rec.log.ok ? errorBox(rec.log, loadRecord) : rec.log.data.items.length
      ? h("div", { class: "table-wrap" }, h("table", { class: "data" }, [
        h("thead", null, h("tr", null, ["When", "What", "Part of record", "By"].map(function (t) { return h("th", { text: t }); }))),
        h("tbody", null, rec.log.data.items.map(function (a) {
          return h("tr", null, [h("td", { text: M.fmtDateTime(a.occurred_at) }), h("td", null, badge(M.auditCategory(a.action, a.outcome))),
            h("td", { text: M.auditSubject(a.action) }), h("td", { text: a.actor_role ? M.roleLabel(a.actor_role) : "Unknown" })]);
        })),
      ])) : empty("No access recorded yet.")));
    body.appendChild(h("p", { class: "faint rec-small", text: "Changing who can see the record is done in the patient app (next phase)." }));
  }

  // ================================================================ account page
  var A = { staff: null };
  function loadStaff(view) {
    A.staff = { loading: true };
    view();
    R.call("admin.users.list").then(function (r) { A.staff = r; view(); });
  }
  function accountBody(root) {
    var u = user();
    root.appendChild(panel("Signed in", null, [
      h("dl", { class: "kv" }, [
        h("dt", { text: "Name" }), h("dd", { text: u.display_name }),
        h("dt", { text: "Login" }), h("dd", { class: "mono", text: u.login }),
        h("dt", { text: "Role" }), h("dd", { text: M.roleLabel(u.role) }),
        h("dt", { text: "Hospital" }), h("dd", { text: u.hospital_id ? hospitalName(u.hospital_id) : "None" }),
        h("dt", { text: "Session ends" }), h("dd", { text: M.fmtDateTime(R.session.expiresAt) }),
        h("dt", { text: "Records server" }), h("dd", { class: "mono", text: R.session.server || "" }),
      ]),
      h("p", { class: "faint rec-small", text: "Your sign-in is held by the app's main process for this session only. It is not saved to disk; closing the app signs you out." }),
      h("button", { class: "btn", type: "button", on: { click: function () {
        api().logout().then(function () { setSession(null, "You have signed out."); });
      } } }, [DOM.icon("x", "sm"), "Sign out"]),
    ]));
    if (u.role === "hospital_admin") {
      var view = A.view;
      if (!A.staff) { loadStaff(view); return; }
      var s = A.staff;
      root.appendChild(panel("Staff accounts at your hospital", refreshBtn(function () { loadStaff(view); }),
        s.loading ? loading() : !s.ok ? errorBox(s, function () { loadStaff(view); }) : h("div", { class: "table-wrap" }, h("table", { class: "data" }, [
          h("thead", null, h("tr", null, ["Name", "Login", "Role"].map(function (t) { return h("th", { text: t }); }))),
          h("tbody", null, s.data.items.map(function (x) { return h("tr", null, [h("td", { text: x.display_name }), h("td", { class: "mono", text: x.login }), h("td", { text: M.roleLabel(x.role) })]); })),
        ]))));
    }
  }

  // ================================================================ page registration
  function register(id, body, onShow) {
    Pages[id] = {
      mount: function (root, app) {
        R.app = app;
        var view = gated(root, body);
        if (id === "records") O.view = view;
        if (id === "account") A.view = view;
        Pages[id].view = view;
        view();
      },
      onShow: function () {
        R.refreshSession().then(function () { if (onShow) onShow(); else Pages[id].view(); });
      },
    };
  }

  register("records", overviewBody, function () { if (R.session.signedIn && role() !== "hospital_admin") loadOverview(O.view); else O.view(); });
  register("patients", patientsBody, function () {
    if (!R.session.signedIn || role() === "hospital_admin") { Pages.patients.view(); return; }
    Pages.patients.view();
    loadList().then(function () {
      if (R.pendingPatient) { var id = R.pendingPatient; R.pendingPatient = null; selectPatient(id); }
    });
  });
  register("account", accountBody, function () { A.staff = null; Pages.account.view(); });

  function resetData() {
    P.list = null; P.selected = null; P.rec = null; P.q = ""; O.data = null; A.staff = null;
    P.seq += 1; P.listSeq += 1; O.seq += 1; // late replies for the old user are dropped
  }
})();
