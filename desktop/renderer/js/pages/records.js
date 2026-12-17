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
    P.report = null;
    P.ver = null;
    loadRecord();
    renderList();
  }

  function loadRecord() {
    var id = P.selected, seq = ++P.seq;
    if (!id) { P.rec = null; renderDetail(); return; }
    P.rec = { loading: true };
    renderDetail();
    var ops = ["patient.get", "encounters.list", "medications.list", "followups.list", "observations.list",
      "allergies.list", "conditions.list", "documents.list", "devices.list", "reports.list"];
    Promise.all(ops.map(function (op) { return R.call(op, { patientId: id }); })).then(function (rs) {
      if (seq !== P.seq) return;
      var first = rs[0];
      if (!first.ok) { P.rec = { error: first }; renderDetail(); return; }
      function items(r) { return r.ok && r.data && Array.isArray(r.data.items) ? r.data.items : null; }
      P.rec = {
        patient: first.data,
        encounters: items(rs[1]), medications: items(rs[2]), followups: items(rs[3]), observations: items(rs[4]),
        allergies: items(rs[5]), conditions: items(rs[6]), documents: items(rs[7]), devices: items(rs[8]), reports: items(rs[9]),
        errors: { encounters: rs[1], medications: rs[2], followups: rs[3], observations: rs[4],
          allergies: rs[5], conditions: rs[6], documents: rs[7], devices: rs[8], reports: rs[9] },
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

  var TABS = [["summary", "Summary"], ["history", "Medical history"], ["encounters", "Encounters"], ["medications", "Medication journey"],
    ["roots", "Vēr / Roots"],
    ["followups", "Follow-ups"], ["reports", "Hourly reports"], ["observations", "Observations"], ["documents", "Documents"],
    ["access", "Sharing & access"]];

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
    ({ summary: tabSummary, history: tabHistory, encounters: tabEncounters, medications: tabMedications, roots: tabRoots, followups: tabFollowUps,
      reports: tabReports, observations: tabObservations, documents: tabDocuments, access: tabAccess }[P.tab] || tabSummary)(body, rec);
  }

  function fact(k, v) { return h("div", null, [h("dt", { text: k }), h("dd", null, v)]); }

  function sectionError(rec, key) {
    return rec[key] ? null : errorBox(rec.errors[key], loadRecord);
  }

  // -------------------------------------------------------------- summary tab
  function allergyList(rec) {
    return sectionError(rec, "allergies") || (rec.allergies.length ? h("ul", { class: "rec-list" }, rec.allergies.map(function (a) {
      return h("li", null, [h("strong", { text: a.substance }), " ", badge({ label: a.severity, tone: a.severity === "severe" ? "err" : "warn" }), " ",
        sourceBadges(a.source, a.verification),
        h("div", { class: "faint rec-small", text: "Reaction: " + (a.reaction || "not recorded") + " · recorded " + M.fmtDateTime(a.recorded_at) })]);
    })) : empty("No allergies recorded. This does not mean the patient has none."));
  }

  function tabSummary(body, rec) {
    var u = user();
    body.appendChild(panel("Allergies", null, allergyList(rec), "rec-allergies"));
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

  // ------------------------------------------------------------ Vēr / Roots tab
  var DETECTOR = { cascade: "Possible prescribing cascade", resurrection: "Previously stopped medicine", orphan: "Medication reason",
    false_failure: "Missed doses before escalation" };
  var RELATION = { treats: "For", triggered_by: "Possibly linked symptom", stopped_because: "Stopped because",
    changed_because: "Changed because", restarted_after: "Restarted after", reason_unknown: "Purpose not known" };

  function loadVer() {
    var id = P.selected;
    P.ver = { loading: true };
    renderDetail();
    R.call("ver.get", { patientId: id }).then(function (r) {
      if (P.selected !== id) return;
      P.ver = r.ok ? { data: r.data } : { error: r };
      renderDetail();
    });
  }

  function chainList(chain) {
    return h("ol", { class: "rec-timeline rec-chain", "aria-label": "Evidence in time order" }, chain.map(function (c) {
      var unv = c.source && c.verification !== "verified";
      return h("li", { "data-tone": unv ? "reported" : "info" }, [h("span", { class: "rec-dot", "aria-hidden": "true" }), h("div", null, [
        h("div", { class: "rec-tl-head" }, [h("strong", { text: c.label }), h("time", { class: "faint rec-small", text: M.fmtDateTime(c.time) }),
          c.hospital ? badge({ label: c.hospital, tone: "idle" }) : null, c.source ? sourceBadges(c.source, c.verification) : null]),
        c.recorded_by ? h("p", { class: "faint rec-small", text: "Recorded by " + c.recorded_by }) : null,
      ])]);
    }));
  }

  function findingCard(f) {
    var note = h("input", { class: "input", type: "text", maxlength: "500", placeholder: "Note (required to dismiss)", "aria-label": "Review note" });
    var msg = h("span", { class: "rec-form-msg rec-small", role: "status" });
    function review(kind) {
      if (kind === "dismiss" && !note.value.trim()) { msg.textContent = "Give a reason for dismissing."; msg.dataset.tone = "err"; return; }
      R.call("ver.finding." + kind, { patientId: P.selected, findingId: f.id, body: { note: note.value.trim() } }).then(function (r) {
        if (!r.ok) { msg.textContent = M.errorText(r); msg.dataset.tone = "err"; return; }
        if (R.app) R.app.log.add("app", "info", "Vēr finding " + kind + "d");
        loadVer();
      });
    }
    var ev = f.evidence;
    return h("article", { class: "rec-card rec-finding", "data-status": f.status }, [
      h("div", { class: "rec-card-head" }, [badge({ label: "Automated review", tone: "sim" }), badge({ label: DETECTOR[f.detector] || f.detector, tone: "warn" }),
        badge({ label: f.status, tone: f.status === "open" ? "warn" : "ok" })]),
      h("strong", { text: f.title }),
      h("p", { class: "rec-small", text: f.explanation }),
      chainList(ev.chain),
      ev.unverified && ev.unverified.length ? h("p", { class: "rec-small", text: "Not verified: " + ev.unverified.join("; ") }) : null,
      ev.adherence ? h("p", { class: "rec-small", text: "Reported in " + ev.adherence.window_days + " days: " + ev.adherence.reported_taken + " taken, " +
        ev.adherence.reported_missed + " missed, " + ev.adherence.days_with_no_report + " days with no report." }) : null,
      ev.kb_source ? h("p", { class: "faint rec-small", text: "Reference: " + ev.kb_source + (ev.kb_source_checked ? "" : " (citation not yet checked against the current label)") }) : null,
      h("p", { class: "faint rec-small", text: "Rule " + f.rule_version + " · knowledge " + f.kb_version + " · first seen " + M.fmtDateTime(f.first_generated_at) +
        (f.reviewed_by ? " · " + f.status + " by " + f.reviewed_by + " " + M.fmtDateTime(f.reviewed_at) + (f.review_note ? ": " + f.review_note : "") : "") }),
      role() === "clinician" ? h("div", { class: "rec-fu-edit" }, [note,
        h("button", { class: "btn sm", type: "button", on: { click: function () { review("acknowledge"); } } }, "Acknowledge"),
        h("button", { class: "btn sm", type: "button", on: { click: function () { review("dismiss"); } } }, "Dismiss"), msg]) : null,
    ]);
  }

  function reasonForm(m, conditions) {
    var rel = h("select", { class: "input", "aria-label": "Relation" }, ["treats", "stopped_because", "changed_because", "restarted_after", "reason_unknown"]
      .map(function (k) { return h("option", { value: k }, RELATION[k]); }));
    var cat = h("select", { class: "input", "aria-label": "Category" }, [["", "Category (optional)"], ["adverse_effect", "Adverse effect"], ["ineffective", "Ineffective"],
      ["condition_resolved", "Condition resolved"], ["patient_preference", "Patient preference"], ["other", "Other"]].map(function (c) { return h("option", { value: c[0] }, c[1]); }));
    var cond = h("select", { class: "input", "aria-label": "Condition" }, [h("option", { value: "" }, "Linked condition (optional)")].concat(
      (conditions || []).map(function (c) { return h("option", { value: c.id }, c.name); })));
    var text = h("input", { class: "input", type: "text", maxlength: "500", placeholder: "Reason in words", "aria-label": "Reason text" });
    var msg = h("span", { class: "rec-form-msg rec-small" });
    return h("div", { class: "rec-fu-edit" }, [rel, cat, cond, text, h("button", { class: "btn sm", type: "button", on: { click: function () {
      R.call("ver.reason.add", { patientId: P.selected, medicationId: m.id, body: { relation: rel.value, category: cat.value, condition_id: cond.value, reason_text: text.value } })
        .then(function (r) { if (!r.ok) { msg.textContent = M.errorText(r); msg.dataset.tone = "err"; return; } loadVer(); });
    } } }, "Record reason"), msg]);
  }

  function draftPanel(meds) {
    var name = h("input", { class: "input", type: "text", maxlength: "200", placeholder: "Medicine you are about to prescribe", "aria-label": "Draft medicine" });
    var intent = h("select", { class: "input", "aria-label": "Intent" }, [["new", "New medicine"], ["increase_dose", "Increase dose"], ["add_on", "Add-on (treatment not working)"]]
      .map(function (x) { return h("option", { value: x[0] }, x[1]); }));
    var forMed = h("select", { class: "input", "aria-label": "For medication" }, [h("option", { value: "" }, "Current medicine (for escalation)")].concat(
      meds.filter(function (m) { return m.status === "active"; }).map(function (m) { return h("option", { value: m.id }, m.name); })));
    var out = h("div", { class: "rec-stack" });
    var go = h("button", { class: "btn sm", type: "button", on: { click: function () {
      DOM.clear(out).appendChild(loading("Reviewing…"));
      R.call("ver.draft", { patientId: P.selected, body: { medication_name: name.value, intent: intent.value, for_medication_id: forMed.value } }).then(function (r) {
        DOM.clear(out);
        if (!r.ok) { out.appendChild(errorBox(r)); return; }
        var d = r.data;
        out.appendChild(h("p", { class: "rec-small", text: d.recognised ? "Recognised as " + d.ingredient + " (" + d.drug_class + ")." :
          "Not in the Vēr reference list: only intake context can be shown." }));
        if (!d.notes.length) out.appendChild(empty("Nothing in this patient's records needs review for this draft."));
        d.notes.forEach(function (n) {
          out.appendChild(h("div", { class: "notice info" }, [DOM.icon("info"), h("div", null, [badge({ label: DETECTOR[n.detector] || n.detector, tone: "warn" }), " ",
            h("strong", { text: n.title + ". " }), n.detail])]));
        });
        out.appendChild(h("p", { class: "faint rec-small", text: "Nothing was saved or prescribed. Vēr never blocks or recommends a prescription." }));
      });
    } } }, "Review draft");
    return panel("Draft prescription review", h("span", { class: "faint rec-small", text: "Advisory only" }),
      [h("div", { class: "rec-fu-edit" }, [name, intent, forMed, go]), out]);
  }

  function tabRoots(body, rec) {
    if (!P.ver) { loadVer(); return; }
    body.appendChild(h("div", { class: "notice warn rec-synthetic" }, [DOM.icon("triangle-alert"), h("div", null, [
      h("strong", { text: "SYNTHETIC DATA — NOT CLINICALLY VALIDATED. " }),
      "Vēr shows why each medicine was started, changed or stopped, across hospitals, and runs four rule-based checks. Findings are prompts for review, not diagnoses or proof of cause, and never change a prescription."])]));
    if (P.ver.loading) { body.appendChild(loading("Reviewing medication history…")); return; }
    if (P.ver.error) { body.appendChild(errorBox(P.ver.error, loadVer)); return; }
    var d = P.ver.data;
    var open = d.findings.filter(function (f) { return f.status === "open"; }), reviewed = d.findings.filter(function (f) { return f.status !== "open"; });
    body.appendChild(panel("Findings for review (" + open.length + " open)", h("span", { class: "faint rec-small", text: d.rule_version }),
      d.findings.length ? h("div", { class: "rec-stack" }, open.concat(reviewed).map(findingCard)) : empty("No findings. The rules found nothing to review in this record.")));
    body.appendChild(panel("Medications and their reasons", h("span", { class: "faint rec-small", text: "All hospitals sharing this record" }), d.medications.length
      ? h("div", { class: "rec-stack" }, d.medications.map(function (m) {
        return h("article", { class: "rec-card" }, [
          h("div", { class: "rec-card-head" }, [h("strong", { text: m.name }), badge({ label: M.lookup(M.MEDICATION_STATUS, m.status, m.status), tone: m.status === "active" ? "ok" : "idle" }),
            m.drug_class ? badge({ label: m.drug_class, tone: "idle" }) : null, h("span", { class: "faint rec-small", text: hospitalName(m.hospital_id) + " · " + (m.prescriber || "prescriber not recorded") })]),
          m.reasons.length ? h("ul", { class: "rec-list" }, m.reasons.map(function (r) {
            return h("li", null, [h("strong", { text: (RELATION[r.relation] || r.relation) + ": " }), (r.target_label || r.reason_text || r.category || "—") +
              (r.target_status ? " (" + r.target_status + ")" : "") + " ", r.origin === "ai_suggested" ? badge({ label: "AI suggestion — unconfirmed", tone: "sim" }) : null,
              sourceBadges(r.source, r.verification), h("span", { class: "faint rec-small", text: " " + (r.hospital_id ? hospitalName(r.hospital_id) : r.recorded_by || "") + " · " + M.fmtDateTime(r.recorded_at) })]);
          })) : h("p", { class: "rec-small faint", text: "No reason recorded." }),
          role() === "clinician" ? reasonForm(m, rec.conditions) : null,
        ]);
      })) : empty("No medications recorded.")));
    if (role() === "clinician") body.appendChild(draftPanel(d.medications));
  }

  // ---------------------------------------------------------- medical history tab
  function tabHistory(body, rec) {
    body.appendChild(panel("Allergies", null, allergyList(rec), "rec-allergies"));
    var people = M.knownPeople(rec.encounters);
    body.appendChild(panel("Conditions and diagnoses", null, sectionError(rec, "conditions") || (rec.conditions.length
      ? h("div", { class: "rec-stack" }, rec.conditions.map(function (c) {
        var by = people[c.recorded_by_user_id] || (c.source === "clinician_entered" ? "Clinician " + M.shortId(c.recorded_by_user_id) : M.sourceInfo(c.source).label);
        return h("article", { class: "rec-card" }, [
          h("div", { class: "rec-card-head" }, [h("strong", { text: c.name }), badge({ label: c.status, tone: c.status === "active" ? "warn" : "idle" }), sourceBadges(c.source, c.verification)]),
          h("dl", { class: "rec-facts" }, [fact("Onset", c.onset_date ? M.fmtDate(c.onset_date) : "Not recorded"), fact("Recorded", M.fmtDateTime(c.recorded_at)), fact("Recorded by", by)]),
          c.notes ? h("p", { class: "rec-small", text: c.notes }) : null]);
      })) : empty("No conditions or diagnoses recorded."))));
  }

  // -------------------------------------------------------------- documents tab
  function tabDocuments(body, rec) {
    var err = sectionError(rec, "documents");
    if (err) { body.appendChild(err); return; }
    if (!rec.documents.length) { body.appendChild(empty("No documents uploaded for this patient.")); return; }
    body.appendChild(h("div", { class: "table-wrap" }, h("table", { class: "data" }, [
      h("thead", null, h("tr", null, ["Title", "Type", "Date", "Size", "Source", ""].map(function (t) { return h("th", { text: t }); }))),
      h("tbody", null, rec.documents.map(function (d) {
        var msg = h("span", { class: "rec-form-msg rec-small" });
        return h("tr", null, [h("td", { text: d.title }), h("td", { text: d.category.replace(/_/g, " ") }),
          h("td", { text: d.document_date ? M.fmtDate(d.document_date) : "—" }),
          h("td", { class: "num", text: Math.max(1, Math.round(d.size_bytes / 1024)) + " KB" }), h("td", null, sourceBadges(d.source, d.verification)),
          h("td", null, [h("button", { class: "btn sm", type: "button", on: { click: function () {
            msg.textContent = "Opening…";
            api().openDocument(P.selected, d.id).then(function (r) {
              msg.textContent = r && r.ok ? "" : M.errorText(r);
              msg.dataset.tone = r && r.ok ? "idle" : "err";
            });
          } } }, "Open"), msg])]);
      })),
    ])));
  }

  // --------------------------------------------------------- hourly reports tab
  function hhmm(iso) { return M.fmtDateTime(iso).split(", ")[1] || "—"; }
  var REPORT_TONE = { complete: "ok", partial: "warn", no_data: "err" };

  function tabReports(body, rec) {
    body.appendChild(panel("Registered wearable", null, sectionError(rec, "devices") || (rec.devices.length ? h("ul", { class: "rec-list" }, rec.devices.map(function (d) {
      return h("li", null, [h("strong", { text: d.label || "THODAR wearable" }), " ", badge({ label: d.status, tone: d.status === "active" ? "ok" : "idle" }), " ",
        d.kind === "simulator" ? badge({ label: "Simulator: data is simulated", tone: "sim" }) : badge({ label: "Wearable", tone: "info" }),
        h("div", { class: "faint rec-small", text: "Serial " + d.serial + " · registered " + M.fmtDateTime(d.registered_at) + " · last data " +
          (d.last_seen_at ? M.fmtDateTime(d.last_seen_at) : "never") + " · status " + (d.last_status || "no data yet") })]);
    })) : empty("No wearable registered. Hourly reports start when the patient registers one."))));
    var err = sectionError(rec, "reports");
    if (err) { body.appendChild(err); return; }
    if (P.report) { reportDetail(body); return; }
    if (!rec.reports.length) { body.appendChild(empty("No hourly reports yet.")); return; }
    var lastDay = null, list = h("div", { class: "rec-reports" });
    rec.reports.forEach(function (r) {
      var day = M.fmtDateTime(r.window_start).split(", ")[0];
      if (day !== lastDay) { list.appendChild(h("h4", { class: "rec-day", text: day })); lastDay = day; }
      list.appendChild(h("button", { type: "button", class: "rec-report", on: { click: function () { P.report = { id: r.id }; renderDetail(); loadReport(r.id); } } }, [
        h("strong", { text: hhmm(r.window_start) + " – " + hhmm(r.window_end) }),
        badge({ label: r.status.replace("_", " "), tone: REPORT_TONE[r.status] }),
        h("span", { class: "faint rec-small", text: r.measurement_count + " readings · " + r.data_quality_note }),
      ]));
    });
    body.appendChild(panel("Hourly health reports", h("span", { class: "faint rec-small", text: "Generated automatically for each completed hour" }), list));
  }

  function loadReport(id) {
    R.call("report.get", { patientId: P.selected, reportId: id }).then(function (r) {
      if (!P.report || P.report.id !== id) return;
      P.report = r.ok ? { id: id, data: r.data } : { id: id, error: r };
      renderDetail();
    });
  }

  function reportDetail(body) {
    body.appendChild(h("button", { class: "btn sm rec-back", type: "button", on: { click: function () { P.report = null; renderDetail(); } } }, "← All hourly reports"));
    if (!P.report.data && !P.report.error) { body.appendChild(loading("Loading report…")); return; }
    if (P.report.error) { body.appendChild(errorBox(P.report.error)); return; }
    var d = P.report.data, s = d.summary, q = s.data_quality;
    body.appendChild(panel(M.fmtDateTime(d.window_start) + " – " + hhmm(d.window_end), badge({ label: d.status.replace("_", " "), tone: REPORT_TONE[d.status] }), [
      h("p", { text: q.note }), q.simulated_data_present ? badge({ label: "Includes simulated data", tone: "sim" }) : null,
      h("p", { class: "faint rec-small", text: "Generated " + M.fmtDateTime(d.generated_at) + " · revision " + d.revision + ". " + s.disclaimer }),
    ]));
    var codes = Object.keys(s.measurements);
    body.appendChild(panel("Measurements", null, codes.length ? h("div", { class: "table-wrap" }, h("table", { class: "data" }, [
      h("thead", null, h("tr", null, ["Measurement", "Readings", "Min", "Mean", "Max", "Change"].map(function (t) { return h("th", { text: t }); }))),
      h("tbody", null, codes.map(function (c) {
        var m = s.measurements[c], x = m.summary;
        return h("tr", null, [h("td", { text: M.observationLabel(c) + " (" + (m.unit === "degC" ? "°C" : m.unit) + ")" }), h("td", { class: "num", text: String(m.readings) }),
          h("td", { class: "num", text: x ? String(x.min) : "—" }), h("td", { class: "num", text: x ? String(x.mean) : "—" }),
          h("td", { class: "num", text: x ? String(x.max) : "—" }), h("td", { text: x ? x.trend + " (" + (x.change > 0 ? "+" : "") + x.change + ")" : "—" })]);
      })),
    ])) : empty("No wearable readings were received in this hour.")));
    body.appendChild(panel("Data quality and device status", null, [
      q.gaps_without_any_reading.length ? h("ul", { class: "rec-facts-list" }, q.gaps_without_any_reading.map(function (g) {
        return h("li", { text: hhmm(g.from) + "–" + hhmm(g.to) + ": no readings for " + g.minutes + " min" });
      })) : h("p", { class: "rec-small", text: "No gaps." }),
      q.device_events.length ? h("ul", { class: "rec-facts-list" }, q.device_events.map(function (e) { return h("li", { text: hhmm(e.time) + " device " + e.event + (e.detail ? " (" + e.detail + ")" : "") }); }))
        : h("p", { class: "faint rec-small", text: "No device events reported." }),
      q.measurement_types_not_received.length ? h("p", { class: "faint rec-small", text: "Not received this hour: " + q.measurement_types_not_received.map(M.observationLabel).join(", ") }) : null,
    ]));
    body.appendChild(panel("Medication events this hour", null, s.medication_events.length ? h("ul", { class: "rec-list" }, s.medication_events.map(function (e) {
      return h("li", null, [hhmm(e.time) + " " + e.medication + ": " + M.eventInfo(e.event_type).label + " ", sourceBadges(e.source, e.verification)]);
    })) : empty("None recorded.")));
    body.appendChild(panel("Patient-reported this hour", null, s.patient_reported.length ? h("ul", { class: "rec-list" }, s.patient_reported.map(function (e) {
      return h("li", { text: hhmm(e.time) + " " + M.observationLabel(e.code) + ": " + M.observationValue({ code: e.code, value_number: e.value_number, value_text: e.value_text, unit: e.unit }) });
    })) : empty("Nothing reported.")));
    body.appendChild(panel("All readings (" + d.readings.length + ")", null, d.readings.length ? h("div", { class: "table-wrap rec-readings" }, h("table", { class: "data" }, [
      h("thead", null, h("tr", null, ["Time", "Measurement", "Value", "Source"].map(function (t) { return h("th", { text: t }); }))),
      h("tbody", null, d.readings.map(function (x) {
        return h("tr", null, [h("td", { text: hhmm(x.time) }), h("td", { text: M.observationLabel(x.code) }),
          h("td", { class: "num", text: M.observationValue({ code: x.code, value_number: x.value, unit: x.unit }) }), h("td", null, sourceBadges(x.source))]);
      })),
    ])) : empty("No readings.")));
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
    P.list = null; P.selected = null; P.rec = null; P.q = ""; P.report = null; P.ver = null; O.data = null; A.staff = null;
    P.seq += 1; P.listSeq += 1; O.seq += 1; // late replies for the old user are dropped
  }
})();
