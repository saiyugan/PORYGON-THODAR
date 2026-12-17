/*
 * THODAR Field — the ASHA worker and nurse application.
 *
 * Every value shown comes from the THODAR backend through the main process
 * (window.khacks.thodar); the page never holds the login token. The backend
 * decides who may see or change what. Nothing here diagnoses, scores risk or
 * suggests treatment: lists are built from recorded follow-ups and referrals,
 * and every entry keeps its source (clinician / health worker / patient /
 * simulated) and verification status.
 */
(function () {
  "use strict";
  var h = DOM.h;
  var T = window.khacks && window.khacks.thodar;
  var S = { session: null, mode: {}, view: "today", patientId: null, tab: "overview", cache: {}, facilities: null };
  var main = document.getElementById("main");

  // ------------------------------------------------------------------ helpers
  var fmtDT = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  var fmtD = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric" });
  var fmtT = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" });
  function dt(iso) { var t = Date.parse(iso); return isFinite(t) ? fmtDT.format(t) : "—"; }
  function d(s) { if (!s) return "—"; var t = Date.parse(s.length === 10 ? s + "T12:00:00+05:30" : s); return isFinite(t) ? fmtD.format(t) : "—"; }
  function tm(iso) { var t = Date.parse(iso); return isFinite(t) ? fmtT.format(t) : "—"; }
  function age(dob) {
    if (!dob) return null;
    var b = new Date(dob + "T00:00:00"), n = new Date(), a = n.getFullYear() - b.getFullYear();
    if (n.getMonth() < b.getMonth() || (n.getMonth() === b.getMonth() && n.getDate() < b.getDate())) a -= 1;
    return a;
  }
  function name(p) { return p ? [p.given_name, p.family_name].filter(Boolean).join(" ") : ""; }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
  function icon(n, cls) { return DOM.icon(n, cls); }
  function badge(text, tone) { return h("span", { class: "f-badge " + (tone || "idle"), text: text }); }
  var SOURCE = { clinician_entered: ["Clinician", "ok"], health_worker_recorded: ["ASHA recorded", "info"], patient_reported: ["Patient said", "warn"],
    caregiver_reported: ["Family said", "warn"], device_measured: ["Wearable", "info"], simulated: ["SIMULATED", "sim"], recorded_replay: ["Replay", "sim"] };
  function src(s, v) {
    var x = SOURCE[s] || [s, "idle"];
    return h("span", { class: "f-row" }, [badge(x[0], x[1]), v ? badge(v === "verified" ? "Verified" : v === "unverified" ? "Not verified" : v, v === "verified" ? "ok" : "warn") : null]);
  }
  function role() { return S.session && S.session.user ? S.session.user.role : null; }
  function isAsha() { return role() === "community_health_worker"; }
  function isNurse() { return role() === "clinician"; }
  function toast(text, bad) {
    var t = document.getElementById("toast");
    clear(t).appendChild(icon(bad ? "circle-x" : "circle-check"));
    t.appendChild(document.createTextNode(text));
    t.className = "f-toast" + (bad ? " err" : "");
    t.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(function () { t.hidden = true; }, 3800);
  }
  function errText(r) {
    if (!r) return "Something went wrong.";
    if (r.kind === "unavailable") return "The THODAR server is not running on this computer. Start it with Start_THODAR_Demo.";
    if (r.kind === "not_found") return "This record is not shared with your facility.";
    return r.message || "The request was not accepted.";
  }
  function call(op, params) {
    return T.call(op, params).then(function (r) {
      if (!r.ok && r.kind === "unauthenticated") { S.session = null; welcome("Your session ended. Please sign in again."); }
      return r;
    });
  }
  function loading(text) { return h("div", { class: "f-card f-muted" }, text || "Loading…"); }
  function errorCard(r, retry) {
    return h("div", { class: "f-card tint-err", role: "alert" }, [h("b", { text: errText(r) }), " ",
      retry ? h("button", { class: "f-btn small ghost", type: "button", on: { click: retry } }, "Try again") : null]);
  }
  function card(title, body, cls, right) {
    return h("section", { class: "f-card" + (cls ? " " + cls : "") }, [
      title ? h("div", { class: "f-spread" }, [h("h2", { class: "f-section-title", text: title }), right || null]) : null].concat(body));
  }
  function nowIso() { return new Date().toISOString(); }
  function todayPlus(days) { var t = new Date(Date.now() + days * 864e5); return t.toISOString().slice(0, 10); }

  // ------------------------------------------------------------------ header / nav
  function renderHeader() {
    var who = clear(document.getElementById("who"));
    if (!S.session) return;
    var u = S.session.user;
    who.appendChild(h("span", { class: "f-chip" }, [icon(isAsha() ? "heart-pulse" : "activity", "sm"),
      (isAsha() ? "ASHA worker" : isNurse() ? "Nurse / clinician" : u.role) + " · " + u.display_name]));
    if (S.patientId && S.cache.patient && S.cache.patient.id === S.patientId) {
      who.appendChild(h("span", { class: "f-chip patient" }, [icon("folder-open", "sm"), "Patient: " + name(S.cache.patient)]));
    }
  }
  var NAV = [["today", "Today", "timer"], ["patients", "My patients", "folder-open"], ["referrals", "Referrals", "external-link"]];
  function renderNav() {
    var nav = clear(document.getElementById("nav"));
    nav.hidden = !S.session;
    if (!S.session) return;
    NAV.forEach(function (n) {
      nav.appendChild(h("button", { type: "button", "aria-current": S.view === n[0] ? "page" : null, title: n[1], "aria-label": n[1],
        on: { click: function () { go(n[0]); } } }, [icon(n[2]), h("span", { text: n[1] })]));
    });
    nav.appendChild(h("div", { class: "f-nav-foot" }, h("button", { type: "button", title: "Switch role / sign out", "aria-label": "Switch role or sign out",
      on: { click: signOut } }, [icon("lock"), h("span", { text: "Switch role" })])));
  }
  function go(view, patientId, tab) {
    S.view = view;
    if (patientId !== undefined) S.patientId = patientId;
    if (tab) S.tab = tab;
    renderNav();
    renderHeader();
    main.scrollTop = 0;
    ({ today: viewToday, patients: viewPatients, referrals: viewReferrals, patient: viewPatient, visit: viewVisit,
       refer: viewRefer, assess: viewAssess, report: viewReport }[view] || viewToday)();
    main.focus();
  }

  // ------------------------------------------------------------------ welcome / sign-in
  function welcome(note) {
    S.session = null;
    S.patientId = null;
    renderNav();
    renderHeader();
    var w = h("div", { class: "f-welcome" });
    clear(main).appendChild(w);
    w.appendChild(h("div", null, [h("h1", { text: "Welcome to THODAR Field" }),
      h("p", { class: "f-muted", text: "Keep a mother's care connected between village visits and the health centre. Choose who is using this device." })]));
    if (note) w.appendChild(h("div", { class: "f-card tint-warn", text: note }));
    var server = h("p", { class: "f-small f-muted", text: "Checking the THODAR server…" });
    T.health().then(function (r) {
      clear(server).appendChild(r.ok ? h("span", null, [badge("Connected", "ok"), " THODAR server on this computer"])
        : h("span", null, [badge("Not running", "err"), " " + errText(r)]));
    });
    if (S.mode.demo) {
      T.demoAccounts().then(function (accs) {
        var grid = h("div", { class: "f-grid3" });
        accs.forEach(function (a) {
          var asha = a.role === "community_health_worker";
          grid.appendChild(h("button", { class: "f-role", type: "button", on: { click: function () { demoLogin(a.login); } } }, [
            h("span", { class: "f-role-icon" }, icon(asha ? "heart-pulse" : "activity")),
            h("b", { text: asha ? "ASHA worker" : "Nurse / clinician" }),
            h("span", { class: "f-muted", text: a.name }),
            h("span", { class: "f-small f-muted", text: asha ? "Home visits, follow-ups, referrals" : "Receive referrals, review history, record outcome" }),
          ]));
        });
        w.insertBefore(h("div", null, [h("h2", { text: "Demo accounts (local demo mode)" }), grid,
          h("p", { class: "f-small f-muted", text: "Each button signs in to the real THODAR server with that demo account. All patients are fictional." })]), server);
      });
    }
    var login = h("input", { class: "f-input", autocomplete: "username", "aria-label": "Login name" });
    var pw = h("input", { class: "f-input", type: "password", autocomplete: "current-password", "aria-label": "Password" });
    var msg = h("p", { class: "f-msg" });
    w.appendChild(card("Sign in with your account", [h("form", { class: "f-form", on: { submit: function (ev) {
      ev.preventDefault();
      msg.className = "f-msg"; msg.textContent = "Signing in…";
      T.login(login.value, pw.value).then(function (r) { pw.value = ""; afterLogin(r, msg); });
    } } }, [h("div", { class: "f-grid2" }, [h("label", { class: "f-field" }, [h("span", { text: "Login name" }), login]),
      h("label", { class: "f-field" }, [h("span", { text: "Password" }), pw])]),
      h("div", { class: "f-row" }, [h("button", { class: "f-btn", type: "submit" }, [icon("lock"), "Sign in"]), msg])])]));
    w.appendChild(server);
  }
  function demoLogin(login) { T.demoLogin(login).then(function (r) { afterLogin(r); }); }
  function afterLogin(r, msg) {
    if (!r || !r.ok) {
      if (msg) { msg.className = "f-msg err"; msg.textContent = errText(r); } else toast(errText(r), true);
      return;
    }
    S.session = r.data;
    var role = S.session.user.role;
    if (role !== "community_health_worker" && role !== "clinician") {
      T.logout();
      welcome("THODAR Field is for ASHA workers and nurses. Patients use the THODAR patient app.");
      return;
    }
    toast("Signed in as " + S.session.user.display_name);
    go("today", null);
  }
  function signOut() { T.logout().then(function () { S.cache = {}; welcome(); }); }

  // ------------------------------------------------------------------ Today
  function viewToday() {
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(loading("Loading today's work…"));
    call("worklist.get").then(function (r) {
      clear(w);
      if (!r.ok) { w.appendChild(errorCard(r, viewToday)); return; }
      var wl = r.data, asha = isAsha();
      var incoming = wl.referrals.filter(function (x) { return x.direction === "incoming"; });
      var outgoing = wl.referrals.filter(function (x) { return x.direction === "outgoing"; });
      w.appendChild(h("div", { class: "f-spread" }, [h("div", null, [h("h1", { text: "Today" }),
        h("p", { class: "f-muted", text: wl.user.facility + " · " + wl.caseload_count + " patients shared with your facility" })]),
        h("button", { class: "f-btn ghost small", type: "button", on: { click: viewToday } }, [icon("refresh-cw", "sm"), "Refresh"])]));
      function section(title, tone, items, render, empty) {
        w.appendChild(card(null, [h("div", { class: "f-spread" }, [h("h2", { class: "f-section-title" }, [title, h("span", { class: "f-count " + (items.length ? tone : ""), text: String(items.length) })])]),
          items.length ? h("div", { class: "f-list" }, items.map(render)) : h("p", { class: "f-muted", text: empty })]));
      }
      function fuItem(f) {
        return h("button", { class: "f-item", type: "button", on: { click: function () { go("patient", f.patient.id, "overview"); } } }, [
          h("div", { class: "f-item-main" }, [h("b", { text: f.patient.name }), h("span", { text: f.description }),
            h("div", { class: "f-small f-muted", text: (f.due_date ? "Due " + d(f.due_date) : "No date set") + " · asked by " + (f.requested_by || "—") })]),
          h("span", { class: "f-item-go" }, ["Open", icon("external-link", "sm")])]);
      }
      function refItem(x) {
        var waiting = x.status === "sent" || x.status === "received";
        return h("button", { class: "f-item", type: "button", on: { click: function () { go("patient", x.patient.id, "referrals"); } } }, [
          h("div", { class: "f-item-main" }, [h("b", { text: x.patient.name }),
            h("span", { text: (x.direction === "incoming" ? "From " + x.from_hospital : "To " + x.to_hospital) }),
            h("div", { class: "f-small f-muted", text: "Reason recorded: " + x.reason }),
            x.outcome_note ? h("div", { class: "f-small", text: "Outcome: " + x.outcome_note }) : null]),
          statusBadge(x.status), h("span", { class: "f-item-go" }, [waiting ? "Open" : "Review", icon("external-link", "sm")])]);
      }
      if (!asha) section("Referred to your facility", "warn", incoming, refItem, "No incoming referrals.");
      if (asha) section("Referrals you sent", "warn", outgoing, refItem, "No open referrals.");
      section("Overdue follow-ups", "err", wl.overdue_follow_ups, fuItem, "Nothing overdue.");
      section("Due in the next 7 days", "warn", wl.due_this_week, fuItem, "Nothing due this week.");
      if (wl.other_open_follow_ups.length) section("Other open follow-ups", "", wl.other_open_follow_ups, fuItem, "");
      w.appendChild(card("Recently updated records", [h("div", { class: "f-list" }, wl.recently_updated.map(function (p) {
        return h("button", { class: "f-item", type: "button", on: { click: function () { go("patient", p.id, "overview"); } } }, [
          h("div", { class: "f-item-main" }, [h("b", { text: p.name }), h("div", { class: "f-small f-muted", text: "Updated " + dt(p.updated_at) })]),
          h("span", { class: "f-item-go" }, ["Open", icon("external-link", "sm")])]);
      }))]));
      w.appendChild(h("p", { class: "f-small f-muted", text: wl.note }));
    });
  }
  var STATUS = { sent: ["Sent", "warn"], received: ["Received at facility", "info"], seen: ["Seen — outcome recorded", "ok"], closed: ["Closed", "idle"], cancelled: ["Cancelled", "idle"] };
  function statusBadge(s) { var x = STATUS[s] || [s, "idle"]; return badge(x[0], x[1]); }

  // ------------------------------------------------------------------ My patients
  function viewPatients() {
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(h("h1", { text: "My patients" }));
    var q = h("input", { class: "f-input", type: "search", placeholder: "Search by name", "aria-label": "Search patients" });
    var list = h("div", { class: "f-list" }, loading());
    w.appendChild(q);
    w.appendChild(list);
    call("patients.list").then(function (r) {
      if (!r.ok) { clear(list).appendChild(errorCard(r, viewPatients)); return; }
      function draw() {
        var s = q.value.trim().toLowerCase();
        clear(list);
        var items = r.data.items.filter(function (p) { return !s || name(p).toLowerCase().indexOf(s) !== -1; });
        if (!items.length) list.appendChild(h("p", { class: "f-muted", text: "No patients found." }));
        items.forEach(function (p) {
          var a = age(p.date_of_birth);
          list.appendChild(h("button", { class: "f-item", type: "button", on: { click: function () { go("patient", p.id, "overview"); } } }, [
            h("div", { class: "f-item-main" }, [h("b", { text: name(p) }), h("div", { class: "f-small f-muted", text: [a !== null ? a + " years" : null, p.sex, "updated " + dt(p.updated_at)].filter(Boolean).join(" · ") })]),
            p.is_synthetic ? badge("Synthetic", "sim") : null, h("span", { class: "f-item-go" }, ["Open", icon("external-link", "sm")])]));
        });
      }
      q.addEventListener("input", draw);
      draw();
    });
  }

  // ------------------------------------------------------------------ Referrals overview
  function viewReferrals() {
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(h("h1", { text: "Referrals" }));
    w.appendChild(loading());
    call("worklist.get").then(function (r) {
      w.removeChild(w.lastChild);
      if (!r.ok) { w.appendChild(errorCard(r, viewReferrals)); return; }
      if (!r.data.referrals.length) { w.appendChild(card(null, [h("p", { class: "f-muted", text: "No open referrals for your facility. Closed referrals stay in each patient's record." })])); return; }
      r.data.referrals.forEach(function (x) { w.appendChild(referralCard(x, x.patient.id, function () { viewReferrals(); }, true)); });
    });
  }

  function referralCard(x, patientId, after, showPatient) {
    var order = ["sent", "received", "seen", "closed"];
    var idx = order.indexOf(x.status);
    var steps = h("div", { class: "f-track", "aria-label": "Referral progress" }, ["Sent", "Received", "Seen", "Closed"].map(function (s, i) {
      return h("div", { class: "f-step" + (x.status === "cancelled" ? "" : i < idx || (i === idx && x.status === "closed") ? " done" : i === idx ? " now" : "") }, s);
    }));
    var actions = h("div", { class: "f-row" });
    var mine = x.direction;
    function upd(status, note) {
      call("referral.update", { patientId: patientId, referralId: x.id, body: { status: status, outcome_note: note } }).then(function (r) {
        if (!r.ok) { toast(errText(r), true); return; }
        toast(status === "received" ? "Referral marked as received" : status === "closed" ? "Referral closed — outcome noted" : "Referral updated");
        after();
      });
    }
    if (mine === "incoming" && x.status === "sent") actions.appendChild(h("button", { class: "f-btn", type: "button", on: { click: function () { upd("received"); } } }, [icon("check"), "Mark as received"]));
    if (mine === "incoming" && (x.status === "sent" || x.status === "received")) {
      actions.appendChild(h("button", { class: "f-btn ghost", type: "button", on: { click: function () { go("assess", patientId); } } }, [icon("scroll-text"), "Record assessment & outcome"]));
    }
    if (mine === "outgoing" && x.status === "seen") actions.appendChild(h("button", { class: "f-btn", type: "button", on: { click: function () { upd("closed"); } } }, [icon("check"), "I have noted the outcome — close"]));
    if (showPatient) actions.appendChild(h("button", { class: "f-btn ghost", type: "button", on: { click: function () { go("patient", patientId, "referrals"); } } }, "Open record"));
    return h("article", { class: "f-card" + (x.status === "seen" && mine === "outgoing" ? " tint-ok" : x.status === "sent" ? " tint-warn" : "") }, [
      h("div", { class: "f-spread" }, [h("h3", { text: (showPatient && x.patient ? x.patient.name + " · " : "") + x.from_hospital + " → " + x.to_hospital }), statusBadge(x.status)]),
      steps,
      h("dl", { class: "f-kv" }, [h("dt", { text: "Reason recorded" }), h("dd", { text: x.reason }),
        h("dt", { text: "Sent" }), h("dd", { text: dt(x.created_at) + " by " + (x.created_by || "—") }),
        h("dt", { text: "Last update" }), h("dd", { text: dt(x.updated_at) + (x.updated_by ? " by " + x.updated_by : "") }),
        x.outcome_note ? h("dt", { text: "Outcome" }) : null, x.outcome_note ? h("dd", null, h("b", { text: x.outcome_note })) : null]),
      actions]);
  }

  // ------------------------------------------------------------------ Patient profile
  function loadPatient(id) {
    var ops = { patient: "patient.get", encounters: "encounters.list", meds: "medications.list", fus: "followups.list", obs: "observations.list",
      allergies: "allergies.list", conditions: "conditions.list", refs: "referrals.list", devices: "devices.list", reports: "reports.list" };
    var keys = Object.keys(ops);
    return Promise.all(keys.map(function (k) { return call(ops[k], { patientId: id }); })).then(function (rs) {
      var out = { errors: {} };
      keys.forEach(function (k, i) {
        if (rs[i].ok) out[k] = k === "patient" ? rs[i].data : rs[i].data.items;
        else out.errors[k] = rs[i];
      });
      return out;
    });
  }
  var TABS = [["overview", "Overview"], ["visits", "Visits & history"], ["medicines", "Medicines"], ["referrals", "Referrals"],
    ["health", "Health data"], ["ver", "Medicine review (Vēr)"]];

  function viewPatient() {
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(loading("Opening record…"));
    var id = S.patientId;
    loadPatient(id).then(function (rec) {
      if (S.patientId !== id) return;
      clear(w);
      if (!rec.patient) { w.appendChild(errorCard(rec.errors.patient, viewPatient)); return; }
      S.cache = rec;
      renderHeader();
      var p = rec.patient, a = age(p.date_of_birth);
      var acts = h("div", { class: "f-row" });
      if (isAsha()) acts.appendChild(h("button", { class: "f-btn", type: "button", on: { click: function () { go("visit", id); } } }, [icon("scroll-text"), "Record visit"]));
      if (isNurse()) acts.appendChild(h("button", { class: "f-btn", type: "button", on: { click: function () { go("assess", id); } } }, [icon("scroll-text"), "Record assessment"]));
      acts.appendChild(h("button", { class: "f-btn ghost", type: "button", on: { click: function () { go("refer", id); } } }, [icon("external-link"), "Refer"]));
      w.appendChild(h("div", { class: "f-phead" }, [h("div", null, [h("h1", null, [name(p), " ", p.is_synthetic ? badge("Synthetic patient", "sim") : null]),
        h("p", { class: "f-muted", text: [a !== null ? a + " years" : "Age not recorded", p.sex, "THODAR ID " + p.id.slice(0, 8)].filter(Boolean).join(" · ") })]), acts]));
      if (rec.allergies && rec.allergies.length) {
        w.appendChild(h("div", { class: "f-allergy" }, [icon("triangle-alert"), "Allergy: " + rec.allergies.map(function (x) { return x.substance + (x.reaction ? " (" + x.reaction + ")" : ""); }).join("; ")]));
      }
      var open = (rec.refs || []).filter(function (x) { return ["sent", "received", "seen"].indexOf(x.status) !== -1; });
      if (open.length && isNurse() && open[0].direction === "incoming") {
        w.appendChild(h("div", { class: "f-card tint-warn" }, [h("b", { text: "Referred here from " + open[0].from_hospital + " on " + dt(open[0].created_at) + " by " + open[0].created_by + "." }),
          h("div", { text: "Reason recorded: " + open[0].reason })]));
      }
      var tabs = h("div", { class: "f-tabs", role: "tablist" });
      TABS.forEach(function (t) {
        tabs.appendChild(h("button", { class: "f-pill", type: "button", role: "tab", "aria-pressed": String(S.tab === t[0]),
          on: { click: function () { S.tab = t[0]; viewPatient(); } } }, t[1]));
      });
      w.appendChild(tabs);
      var body = h("div", { class: "f-wrap" });
      w.appendChild(body);
      ({ overview: tabOverview, visits: tabVisits, medicines: tabMedicines, referrals: tabReferrals, health: tabHealth, ver: tabVer }[S.tab] || tabOverview)(body, rec);
    });
  }

  function planText(rec) {
    var e = (rec.encounters || []).filter(function (x) { return x.reason && /plan recorded/i.test(x.reason); })[0];
    return e ? { text: e.reason, by: e.responsible_user_name, at: e.started_at, where: e.hospital_name } : null;
  }

  function tabOverview(body, rec) {
    var plan = planText(rec);
    if (plan) body.appendChild(card("Care plan recorded by the health centre", [h("p", { text: plan.text }),
      h("p", { class: "f-small f-muted", text: plan.where + " · " + plan.by + " · " + dt(plan.at) })], "tint-info"));
    var openFu = (rec.fus || []).filter(function (f) { return f.status === "requested" || f.status === "scheduled"; });
    body.appendChild(card("Open follow-ups", [openFu.length ? h("div", null, openFu.map(function (f) {
      return h("div", { class: "f-entry f-spread" }, [h("div", null, [h("b", { text: f.description }),
        h("div", { class: "f-small f-muted", text: (f.due_date ? "Due " + d(f.due_date) : "No date") + " · " + (f.created_at ? "added " + dt(f.created_at) : "") })]),
        h("div", { class: "f-row" }, [f.is_overdue ? badge("Overdue", "err") : badge("Open", "warn"),
          h("button", { class: "f-btn small ghost", type: "button", on: { click: function () { completeFollowUp(f); } } }, "Mark done")])]);
    })) : h("p", { class: "f-muted", text: "No open follow-ups." })]));
    var g = h("div", { class: "f-grid2" });
    g.appendChild(card("Conditions recorded", [rec.conditions ? (rec.conditions.length ? h("div", null, rec.conditions.map(function (c) {
      return h("div", { class: "f-entry" }, [h("b", { text: c.name }), " ", badge(c.status, c.status === "active" ? "info" : "idle"), h("div", null, src(c.source, c.verification))]);
    })) : h("p", { class: "f-muted", text: "None recorded." })) : errorCard(rec.errors.conditions)]));
    var latest = {};
    (rec.obs || []).forEach(function (o) { if (!latest[o.code] && o.source !== "simulated") latest[o.code] = o; });
    var LBL = { bp_systolic: "BP (upper)", bp_diastolic: "BP (lower)", body_weight: "Weight", symptom: "Last symptom noted", temperature: "Temperature" };
    g.appendChild(card("Last recorded (not wearable)", [Object.keys(latest).length ? h("dl", { class: "f-kv" }, [].concat.apply([], Object.keys(latest).map(function (k) {
      var o = latest[k];
      return [h("dt", { text: LBL[k] || k }), h("dd", null, [(o.value_number !== null && o.value_number !== undefined ? o.value_number + " " + (o.unit || "") : o.value_text) + " · " + d(o.observed_at) + " ", src(o.source)])];
    }))) : h("p", { class: "f-muted", text: "Nothing recorded yet." })]));
    body.appendChild(g);
    if (S.mode.demo) body.appendChild(card("QR record (demo)", [h("p", { text: "The patient's wearable carries a QR code. Scanning it opens her complete THODAR record in an ordinary browser, without login. In this demo it opens on this computer only." }),
      h("button", { class: "f-btn ghost", type: "button", on: { click: function () { T.openQrDemo().then(function (r) { if (!r.ok) toast(r.message || "Could not open", true); }); } } }, [icon("external-link"), "Open the demo patient's QR record in the browser"])]));
  }

  function completeFollowUp(f) {
    call("followup.update", { patientId: S.patientId, followUpId: f.id, body: { status: "completed", resolution_note: (isAsha() ? "Done (recorded by ASHA worker)" : "Done (recorded at facility)") } }).then(function (r) {
      if (!r.ok) { toast(errText(r), true); return; }
      toast("Follow-up marked done");
      viewPatient();
    });
  }

  function tabVisits(body, rec) {
    var items = [];
    (rec.encounters || []).forEach(function (e) { items.push({ t: e.started_at, kind: "visit", e: e }); });
    (rec.refs || []).forEach(function (r) { items.push({ t: r.created_at, kind: "referral", r: r }); });
    items.sort(function (a, b) { return Date.parse(b.t) - Date.parse(a.t); });
    var TYPE = { community_visit: "Home visit", outpatient: "Health centre visit", inpatient: "Admission", emergency: "Emergency", teleconsultation: "Teleconsultation" };
    body.appendChild(card("Care journey (newest first)", [items.length ? h("ol", { class: "f-timeline" }, items.map(function (it) {
      if (it.kind === "referral") {
        return h("li", null, [h("span", { class: "f-dot" }), h("div", null, [h("b", { text: "Referral: " + it.r.from_hospital + " → " + it.r.to_hospital }), " ", statusBadge(it.r.status),
          h("div", { class: "f-small f-muted", text: dt(it.t) + " · " + it.r.created_by }), h("div", { text: "Reason recorded: " + it.r.reason }),
          it.r.outcome_note ? h("div", null, [h("b", { text: "Outcome: " }), it.r.outcome_note]) : null])]);
      }
      var e = it.e;
      return h("li", null, [h("span", { class: "f-dot" }), h("div", null, [h("b", { text: (TYPE[e.encounter_type] || e.encounter_type) + " · " + e.hospital_name }),
        h("div", { class: "f-small f-muted", text: dt(e.started_at) + " · " + e.responsible_user_name }), e.reason ? h("div", { text: e.reason }) : null,
        e.clinical_notes ? h("div", { class: "f-card tint-info f-small" }, [h("b", { text: "Clinician-only note: " }), e.clinical_notes])
          : e.clinical_notes_restricted ? h("div", { class: "f-small f-muted", text: "A clinician-only note exists (not shown to ASHA workers)." }) : null])]);
    })) : h("p", { class: "f-muted", text: "No visits recorded." })]));
  }

  var EVENT = { prescribed: "Prescribed", dispensed: "Given out", administered: "Given by staff", patient_reported_taken: "Taken (reported)",
    patient_reported_missed: "Missed (reported)", discontinued: "Stopped", changed: "Changed", status_unknown: "Unknown" };
  function tabMedicines(body, rec) {
    body.appendChild(h("p", { class: "f-small f-muted", text: "Prescribed does not mean taken. Doses reported by the patient or ASHA worker stay 'not verified'." }));
    if (!rec.meds) { body.appendChild(errorCard(rec.errors.meds)); return; }
    if (!rec.meds.length) { body.appendChild(card(null, [h("p", { class: "f-muted", text: "No medicines recorded." })])); return; }
    rec.meds.forEach(function (m) {
      var evs = m.events.slice().sort(function (a, b) { return Date.parse(b.occurred_at) - Date.parse(a.occurred_at); });
      var last14 = evs.filter(function (e) { return Date.parse(e.occurred_at) > Date.now() - 14 * 864e5; });
      var taken = last14.filter(function (e) { return e.event_type === "patient_reported_taken"; }).length;
      var missed = last14.filter(function (e) { return e.event_type === "patient_reported_missed"; }).length;
      var actions = m.status === "active" && isAsha() ? h("div", { class: "f-row" }, [
        h("span", { class: "f-muted", text: "Patient says today's dose was:" }),
        h("button", { class: "f-btn small", type: "button", on: { click: function () { reportDose(m, "patient_reported_taken"); } } }, "Taken"),
        h("button", { class: "f-btn small ghost", type: "button", on: { click: function () { reportDose(m, "patient_reported_missed"); } } }, "Missed")]) : null;
      body.appendChild(card(m.name, [h("div", { class: "f-row" }, [badge(m.status, m.status === "active" ? "ok" : "idle"), src(m.source, m.verification),
        h("span", { class: "f-muted", text: [m.dose, m.frequency].filter(Boolean).join(" · ") })]),
        h("p", { class: "f-small", text: "Last 14 days (reported, not verified): " + taken + " taken, " + missed + " missed." }),
        actions,
        h("details", null, [h("summary", { text: "Full history (" + evs.length + " entries)" }), h("ul", null, evs.slice(0, 40).map(function (e) {
          return h("li", { class: "f-small" }, [(EVENT[e.event_type] || e.event_type) + " · " + dt(e.occurred_at) + " ", src(e.source, e.verification)]);
        }))])]));
    });
  }
  function reportDose(m, kind) {
    call("medication.event", { patientId: S.patientId, medicationId: m.id, body: { event_type: kind, occurred_at: nowIso(), note: "Reported by the patient during an ASHA visit" } }).then(function (r) {
      if (!r.ok) { toast(errText(r), true); return; }
      toast("Saved: " + (kind === "patient_reported_taken" ? "taken" : "missed") + " (patient report, not verified)");
      viewPatient();
    });
  }

  function tabReferrals(body, rec) {
    if (!rec.refs) { body.appendChild(errorCard(rec.errors.refs)); return; }
    body.appendChild(h("div", { class: "f-row" }, h("button", { class: "f-btn", type: "button", on: { click: function () { go("refer", S.patientId); } } }, [icon("external-link"), "New referral"])));
    if (!rec.refs.length) { body.appendChild(card(null, [h("p", { class: "f-muted", text: "No referrals yet." })])); return; }
    rec.refs.forEach(function (x) { body.appendChild(referralCard(x, S.patientId, viewPatient, false)); });
  }

  function tabHealth(body, rec) {
    var devs = rec.devices || [];
    body.appendChild(card("THODAR wearable", [devs.length ? h("div", null, devs.map(function (x) {
      return h("div", { class: "f-entry f-spread" }, [h("div", null, [h("b", { text: x.label || "THODAR wearable" }),
        h("div", { class: "f-small f-muted", text: "Serial " + x.serial + " · last data " + dt(x.last_seen_at) + " · " + (x.last_status || "no status") })]),
        h("div", { class: "f-row" }, [badge(x.status, x.status === "active" ? "ok" : "idle"), x.kind === "simulator" ? badge("SIMULATED data", "sim") : badge("Wearable", "info")])]);
    })) : h("p", { class: "f-muted", text: "No wearable registered." })]));
    var reps = rec.reports || [];
    body.appendChild(card("Hourly health reports", [h("p", { class: "f-small f-muted", text: "Made automatically by THODAR for every completed hour since the wearable was registered, and stored in the record." }),
      reps.length ? h("div", { class: "f-list" }, reps.slice(0, 24).map(function (r) {
        var tone = { complete: "ok", partial: "warn", no_data: "err" }[r.status];
        return h("button", { class: "f-item", type: "button", on: { click: function () { S.reportId = r.id; go("report", S.patientId); } } }, [
          h("div", { class: "f-item-main" }, [h("b", { text: d(r.window_start) + ", " + tm(r.window_start) + "–" + tm(r.window_end) }),
            h("div", { class: "f-small f-muted", text: r.measurement_count + " readings · " + r.data_quality_note })]),
          badge(r.status.replace("_", " "), tone), h("span", { class: "f-item-go" }, ["View", icon("external-link", "sm")])]);
      })) : h("p", { class: "f-muted", text: "No hourly reports yet." })]));
  }

  function viewReport() {
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(h("button", { class: "f-btn ghost small", type: "button", on: { click: function () { go("patient", S.patientId, "health"); } } }, "← Back to health data"));
    w.appendChild(loading());
    call("report.get", { patientId: S.patientId, reportId: S.reportId }).then(function (r) {
      w.removeChild(w.lastChild);
      if (!r.ok) { w.appendChild(errorCard(r)); return; }
      var x = r.data, s = x.summary, q = s.data_quality;
      w.appendChild(card("Hourly report · " + d(x.window_start) + ", " + tm(x.window_start) + "–" + tm(x.window_end), [
        h("div", { class: "f-row" }, [badge(x.status.replace("_", " "), { complete: "ok", partial: "warn", no_data: "err" }[x.status]), q.simulated_data_present ? badge("Includes SIMULATED data", "sim") : null]),
        h("p", { text: q.note }), h("p", { class: "f-small f-muted", text: s.disclaimer })]));
      var LBL = { heart_rate: "Heart rate", spo2: "SpO₂", temperature: "Temperature", resp_rate: "Breathing rate" };
      var codes = Object.keys(s.measurements);
      w.appendChild(card("Summary of readings", [codes.length ? h("table", { class: "f-table" }, [h("thead", null, h("tr", null, ["Reading", "Count", "Lowest", "Average", "Highest", "Change"].map(function (t) { return h("th", { text: t }); }))),
        h("tbody", null, codes.map(function (c) {
          var m = s.measurements[c], v = m.summary;
          return h("tr", null, [h("td", { text: (LBL[c] || c) + " (" + (m.unit === "degC" ? "°C" : m.unit) + ")" }), h("td", { class: "num", text: String(m.readings) }),
            h("td", { class: "num", text: v ? String(v.min) : "—" }), h("td", { class: "num", text: v ? String(v.mean) : "—" }), h("td", { class: "num", text: v ? String(v.max) : "—" }),
            h("td", { text: v ? v.trend + " (" + (v.change > 0 ? "+" : "") + v.change + ")" : "—" })]);
        }))]) : h("p", { class: "f-muted", text: "No wearable readings were received in this hour." })]));
      w.appendChild(card("Gaps and device status", [q.gaps_without_any_reading.length ? h("ul", null, q.gaps_without_any_reading.map(function (g) { return h("li", { text: tm(g.from) + "–" + tm(g.to) + ": no readings for " + g.minutes + " min" }); }))
        : h("p", { text: "No gaps." }), q.device_events.length ? h("ul", null, q.device_events.map(function (e) { return h("li", { text: tm(e.time) + " device " + e.event }); })) : null]));
    });
  }

  function tabVer(body) {
    body.appendChild(h("div", { class: "f-card tint-warn" }, [h("b", { text: "SYNTHETIC DATA — NOT CLINICALLY VALIDATED. " }),
      "Vēr checks the medicine history across hospitals with four fixed rules and shows anything a clinician may want to review. It does not diagnose, prove that a medicine caused anything, or recommend changes. Its reference list has not yet been checked against current drug labels."]));
    var box = h("div", { class: "f-wrap" }, loading("Checking medicine history…"));
    body.appendChild(box);
    call("ver.get", { patientId: S.patientId }).then(function (r) {
      clear(box);
      if (!r.ok) { box.appendChild(errorCard(r)); return; }
      var DET = { cascade: "Possible prescribing cascade", resurrection: "Previously stopped medicine prescribed again", orphan: "Medicine reason problem", false_failure: "Missed doses before a dose increase" };
      if (!r.data.findings.length) box.appendChild(card(null, [h("p", { text: "No findings: the four rules found nothing to review in this record." })]));
      r.data.findings.forEach(function (f) {
        var note = h("input", { class: "f-input", placeholder: "Note (needed to dismiss)", "aria-label": "Review note" });
        var rev = isNurse() && f.status === "open" ? h("div", { class: "f-row" }, [note,
          h("button", { class: "f-btn small", type: "button", on: { click: function () { review(f, "acknowledge", note.value); } } }, "Acknowledge"),
          h("button", { class: "f-btn small ghost", type: "button", on: { click: function () { review(f, "dismiss", note.value); } } }, "Dismiss")]) : null;
        box.appendChild(card(f.title, [h("div", { class: "f-row" }, [badge("Automated review", "sim"), badge(DET[f.detector] || f.detector, "warn"), badge(f.status, f.status === "open" ? "warn" : "ok")]),
          h("p", { text: f.explanation }),
          h("ol", { class: "f-timeline" }, f.evidence.chain.map(function (c) {
            return h("li", null, [h("span", { class: "f-dot" }), h("div", null, [h("b", { text: c.label }), h("div", { class: "f-small f-muted", text: dt(c.time) + (c.hospital ? " · " + c.hospital : "") }), c.source ? src(c.source, c.verification) : null])]);
          })),
          f.review_note ? h("p", { class: "f-small", text: "Review note: " + f.review_note + (f.reviewed_by ? " (" + f.reviewed_by + ")" : "") }) : null,
          isAsha() ? h("p", { class: "f-small f-muted", text: "For the clinician to review. Do not change any medicine because of this." }) : rev]));
      });
    });
  }
  function review(f, kind, note) {
    if (kind === "dismiss" && !note.trim()) { toast("Write why you are dismissing it.", true); return; }
    call("ver.finding." + kind, { patientId: S.patientId, findingId: f.id, body: { note: note } }).then(function (r) {
      if (!r.ok) { toast(errText(r), true); return; }
      toast(kind === "acknowledge" ? "Finding acknowledged" : "Finding dismissed");
      S.tab = "ver";
      viewPatient();
    });
  }

  // ------------------------------------------------------------------ Record visit (ASHA)
  var SYMPTOMS = ["Headache", "Swelling of feet or face", "Blurred vision", "Fever", "Tiredness", "Dizziness"];
  function choices(list) {
    var sel = {};
    var el = h("div", { class: "f-choices" }, list.map(function (s) {
      var b = h("button", { class: "f-choice", type: "button", "aria-pressed": "false", on: { click: function () {
        sel[s] = !sel[s];
        b.setAttribute("aria-pressed", String(!!sel[s]));
      } } }, s);
      return b;
    }));
    el.values = function () { return list.filter(function (s) { return sel[s]; }); };
    return el;
  }
  function viewVisit() {
    var id = S.patientId, rec = S.cache;
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(h("button", { class: "f-btn ghost small", type: "button", on: { click: function () { go("patient", id); } } }, "← Back to record"));
    w.appendChild(h("h1", { text: "Record home visit · " + name(rec.patient) }));
    var plan = planText(rec);
    if (plan) w.appendChild(h("div", { class: "f-card tint-info" }, [h("b", { text: "Plan recorded by " + plan.where + ": " }), plan.text]));
    var type = h("select", { class: "f-select", "aria-label": "Visit type" }, ["Routine home visit", "Follow-up visit", "Visit after a missed appointment"].map(function (t) { return h("option", { value: t }, t); }));
    var syms = choices(SYMPTOMS);
    var other = h("input", { class: "f-input", placeholder: "Anything else she reports (optional)", "aria-label": "Other symptom" });
    var none = choices(["No new problems reported"]);
    var meds = (rec.meds || []).filter(function (m) { return m.status === "active"; });
    var doseSel = {};
    var medBox = h("div", { class: "f-form" }, meds.length ? meds.map(function (m) {
      var row = h("div", { class: "f-choices" }, [["patient_reported_taken", "Taken"], ["patient_reported_missed", "Missed"], ["", "Not asked"]].map(function (o) {
        var b = h("button", { class: "f-choice", type: "button", "aria-pressed": o[0] === "" ? "true" : "false", on: { click: function () {
          doseSel[m.id] = o[0];
          row.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", "false"); });
          b.setAttribute("aria-pressed", "true");
        } } }, o[1]);
        return b;
      }));
      return h("div", null, [h("b", { text: m.name + " — yesterday's dose:" }), row]);
    }) : [h("p", { class: "f-muted", text: "No active medicines recorded." })]);
    var notes = h("textarea", { class: "f-text", maxlength: "400", placeholder: "Short notes (what she said, what you explained)", "aria-label": "Notes" });
    var fuNeed = choices(["Follow-up needed"]);
    var fuText = h("input", { class: "f-input", placeholder: "What should happen next?", "aria-label": "Follow-up description" });
    var fuDate = h("input", { class: "f-input", type: "date", value: todayPlus(3), "aria-label": "Follow-up date" });
    var msg = h("p", { class: "f-msg" });
    var save = h("button", { class: "f-btn", type: "button" }, [icon("check"), "Save visit"]);
    w.appendChild(card(null, [h("div", { class: "f-form" }, [
      h("label", { class: "f-field" }, [h("span", { text: "Type of visit" }), type]),
      h("div", { class: "f-field" }, [h("span", { text: "What does she report today? (tap all that apply)" }), syms, other, none]),
      h("div", { class: "f-field" }, [h("span", { text: "Medicines (as she tells you)" }), medBox]),
      h("label", { class: "f-field" }, [h("span", { text: "Notes" }), notes]),
      h("div", { class: "f-field" }, [h("span", { text: "Next step" }), fuNeed, h("div", { class: "f-grid2" }, [fuText, fuDate])]),
      h("p", { class: "f-hint", text: "Everything you save is marked 'ASHA recorded, not verified'. ASHA workers cannot record diagnoses or prescriptions." }),
      h("div", { class: "f-row" }, [save, msg])])]));
    save.addEventListener("click", function () {
      var symptoms = syms.values().concat(other.value.trim() ? [other.value.trim()] : []);
      var noneSel = none.values().length > 0;
      var at = nowIso();
      var reason = type.value + (symptoms.length ? ". Reports: " + symptoms.join(", ") : noneSel ? ". No new problems reported" : "") + (notes.value.trim() ? ". Notes: " + notes.value.trim() : "");
      save.disabled = true;
      msg.className = "f-msg"; msg.textContent = "Saving…";
      call("encounter.create", { patientId: id, body: { encounter_type: "community_visit", started_at: at, reason: reason.slice(0, 500) } }).then(function (r) {
        if (!r.ok) throw r;
        var encId = r.data.id, jobs = [];
        symptoms.forEach(function (s) { jobs.push(call("observation.create", { patientId: id, body: { code: "symptom", value_text: s, observed_at: at, encounter_id: encId } })); });
        if (!symptoms.length && noneSel) jobs.push(call("observation.create", { patientId: id, body: { code: "symptom", value_text: "No new problems reported", observed_at: at, encounter_id: encId } }));
        Object.keys(doseSel).forEach(function (mid) {
          if (doseSel[mid]) jobs.push(call("medication.event", { patientId: id, medicationId: mid, body: { event_type: doseSel[mid], occurred_at: new Date(Date.now() - 864e5).toISOString(), note: "Reported by the patient during an ASHA visit" } }));
        });
        if (fuNeed.values().length && fuText.value.trim()) jobs.push(call("followup.create", { patientId: id, body: { description: fuText.value.trim(), due_date: fuDate.value, encounter_id: encId } }));
        return Promise.all(jobs).then(function (rs) {
          var bad = rs.filter(function (x) { return !x.ok; });
          if (bad.length) throw bad[0];
          visitSaved(id, encId, symptoms, rs.length);
        });
      }).catch(function (r) { save.disabled = false; msg.className = "f-msg err"; msg.textContent = errText(r); });
    });
  }
  function visitSaved(id, encId, symptoms, n) {
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    S.lastVisit = { encId: encId, symptoms: symptoms };
    w.appendChild(card(null, [h("div", { class: "f-saved" }, [h("span", { class: "f-big-ok" }, [icon("circle-check"), "Visit saved to THODAR"]),
      h("p", { text: "Saved at " + dt(nowIso()) + (symptoms.length ? " · reported: " + symptoms.join(", ") : "") + " · " + (n + 1) + " entries added to the record." }),
      h("p", { class: "f-muted", text: "If the care plan says she should be seen at the health centre, create a referral now. THODAR does not decide this for you." }),
      h("div", { class: "f-row" }, [h("button", { class: "f-btn", type: "button", on: { click: function () { go("refer", id); } } }, [icon("external-link"), "Create referral"]),
        h("button", { class: "f-btn ghost", type: "button", on: { click: function () { go("patient", id, "visits"); } } }, "Back to record")])])], "tint-ok"));
  }

  // ------------------------------------------------------------------ Referral form
  function viewRefer() {
    var id = S.patientId, rec = S.cache;
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(h("button", { class: "f-btn ghost small", type: "button", on: { click: function () { go("patient", id); } } }, "← Back to record"));
    w.appendChild(h("h1", { text: "Refer " + name(rec.patient) }));
    var to = h("select", { class: "f-select", "aria-label": "Refer to" }, h("option", { value: "" }, "Loading facilities…"));
    var plan = planText(rec);
    var lastSyms = S.lastVisit && S.lastVisit.symptoms.length ? S.lastVisit.symptoms : null;
    var reason = h("textarea", { class: "f-text", maxlength: "1000", "aria-label": "Reason for referral" });
    if (lastSyms) reason.value = "Reported at today's home visit: " + lastSyms.join(", ") + "." + (plan ? " Referred as per the plan recorded at " + plan.where + " on " + d(plan.at) + "." : "");
    var msg = h("p", { class: "f-msg" });
    var send = h("button", { class: "f-btn", type: "button" }, [icon("external-link"), "Send referral"]);
    w.appendChild(card(null, [h("div", { class: "f-form" }, [
      h("label", { class: "f-field" }, [h("span", { text: "Refer to" }), to]),
      h("label", { class: "f-field" }, [h("span", { text: "Reason (what was recorded — edit as needed)" }), reason]),
      lastSyms ? h("p", { class: "f-hint", text: "The text above was filled in from what you recorded at today's visit. Check it before sending." }) : null,
      h("div", { class: "f-row" }, [send, msg])])]));
    call("facilities.list").then(function (r) {
      clear(to);
      if (!r.ok) { to.appendChild(h("option", { value: "" }, "Could not load facilities")); return; }
      r.data.items.filter(function (f) { return f.id !== S.session.user.hospital_id; }).forEach(function (f) {
        var o = h("option", { value: f.id }, f.name);
        if (/Primary Health Centre/.test(f.name)) o.selected = true;
        to.appendChild(o);
      });
    });
    send.addEventListener("click", function () {
      if (!reason.value.trim()) { msg.className = "f-msg err"; msg.textContent = "Write the reason for the referral."; return; }
      send.disabled = true;
      call("referral.create", { patientId: id, body: { to_hospital_id: to.value, reason: reason.value.trim(), encounter_id: S.lastVisit ? S.lastVisit.encId : null } }).then(function (r) {
        send.disabled = false;
        if (!r.ok) { msg.className = "f-msg err"; msg.textContent = errText(r); return; }
        S.lastVisit = null;
        toast("Referral sent to " + r.data.to_hospital);
        go("patient", id, "referrals");
      });
    });
  }

  // ------------------------------------------------------------------ Nurse assessment + outcome
  function viewAssess() {
    var id = S.patientId, rec = S.cache;
    var w = h("div", { class: "f-wrap" });
    clear(main).appendChild(w);
    w.appendChild(h("button", { class: "f-btn ghost small", type: "button", on: { click: function () { go("patient", id); } } }, "← Back to record"));
    w.appendChild(h("h1", { text: "Record assessment · " + name(rec.patient) }));
    var ref = (rec.refs || []).filter(function (x) { return x.direction === "incoming" && (x.status === "sent" || x.status === "received"); })[0];
    if (ref) w.appendChild(h("div", { class: "f-card tint-warn" }, [h("b", { text: "Referral from " + ref.from_hospital + " (" + dt(ref.created_at) + "): " }), ref.reason]));
    var what = h("textarea", { class: "f-text", maxlength: "500", placeholder: "What was done at this visit (visible to the care team, including the ASHA worker)", "aria-label": "Assessment summary" });
    var sys = h("input", { class: "f-input", type: "number", min: "40", max: "260", placeholder: "Upper (systolic)", "aria-label": "Blood pressure systolic" });
    var dia = h("input", { class: "f-input", type: "number", min: "20", max: "160", placeholder: "Lower (diastolic)", "aria-label": "Blood pressure diastolic" });
    var notes = h("textarea", { class: "f-text", maxlength: "2000", placeholder: "Clinician-only note (optional; not shown to ASHA workers or on the QR page)", "aria-label": "Clinician-only note" });
    var outcome = h("textarea", { class: "f-text", maxlength: "1000", placeholder: "Outcome for the referring ASHA worker (what happens next)", "aria-label": "Referral outcome" });
    var fu = h("input", { class: "f-input", placeholder: "Follow-up to add (optional)", "aria-label": "Follow-up" });
    var fuDate = h("input", { class: "f-input", type: "date", value: todayPlus(7), "aria-label": "Follow-up date" });
    var msg = h("p", { class: "f-msg" });
    var save = h("button", { class: "f-btn", type: "button" }, [icon("check"), ref ? "Save and send outcome" : "Save assessment"]);
    w.appendChild(card(null, [h("div", { class: "f-form" }, [
      h("label", { class: "f-field" }, [h("span", { text: "Assessment summary" }), what]),
      h("div", { class: "f-field" }, [h("span", { text: "Blood pressure measured now (mmHg, optional)" }), h("div", { class: "f-grid2" }, [sys, dia])]),
      h("label", { class: "f-field" }, [h("span", { text: "Clinician-only note" }), notes]),
      ref ? h("label", { class: "f-field" }, [h("span", { text: "Outcome for the referral" }), outcome]) : null,
      h("div", { class: "f-field" }, [h("span", { text: "Follow-up" }), h("div", { class: "f-grid2" }, [fu, fuDate])]),
      h("p", { class: "f-hint", text: "THODAR records what you enter. It does not interpret readings or suggest treatment." }),
      h("div", { class: "f-row" }, [save, msg])])]));
    save.addEventListener("click", function () {
      if (!what.value.trim()) { msg.className = "f-msg err"; msg.textContent = "Write a short assessment summary."; return; }
      if (ref && !outcome.value.trim()) { msg.className = "f-msg err"; msg.textContent = "Write the outcome for the referring worker."; return; }
      var at = nowIso();
      save.disabled = true;
      msg.className = "f-msg"; msg.textContent = "Saving…";
      call("encounter.create", { patientId: id, body: { encounter_type: "outpatient", started_at: at, reason: what.value.trim(), clinical_notes: notes.value.trim() } }).then(function (r) {
        if (!r.ok) throw r;
        var encId = r.data.id, jobs = [];
        if (ref && ref.status === "sent") jobs.push(call("referral.update", { patientId: id, referralId: ref.id, body: { status: "received" } }));
        return Promise.all(jobs).then(function () {
          var more = [];
          if (sys.value && dia.value) {
            more.push(call("observation.create", { patientId: id, body: { code: "bp_systolic", value_number: Number(sys.value), observed_at: at, encounter_id: encId } }));
            more.push(call("observation.create", { patientId: id, body: { code: "bp_diastolic", value_number: Number(dia.value), observed_at: at, encounter_id: encId } }));
          }
          if (fu.value.trim()) more.push(call("followup.create", { patientId: id, body: { description: fu.value.trim(), due_date: fuDate.value, encounter_id: encId } }));
          if (ref) more.push(call("referral.update", { patientId: id, referralId: ref.id, body: { status: "seen", outcome_note: outcome.value.trim(), outcome_encounter_id: encId } }));
          return Promise.all(more);
        });
      }).then(function (rs) {
        var bad = (rs || []).filter(function (x) { return !x.ok; });
        if (bad.length) throw bad[0];
        toast(ref ? "Assessment saved and outcome sent to " + ref.from_hospital : "Assessment saved");
        go("patient", id, ref ? "referrals" : "visits");
      }).catch(function (r) { save.disabled = false; msg.className = "f-msg err"; msg.textContent = errText(r); });
    });
  }

  // ------------------------------------------------------------------ boot
  function boot() {
    Icons.install();
    if (!T) { main.textContent = "THODAR Field must be opened from the THODAR application."; return; }
    Promise.all([T.mode(), T.session()]).then(function (x) {
      S.mode = x[0] || {};
      document.getElementById("demo-banner").hidden = !S.mode.demo;
      if (x[1] && x[1].signedIn) { S.session = x[1]; go("today"); } else welcome();
    });
  }
  window.ThodarField = { go: go, state: S };
  document.addEventListener("DOMContentLoaded", boot);
})();
