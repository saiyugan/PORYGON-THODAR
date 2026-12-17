/*
 * THODAR patient/caregiver web app. Everything shown comes from the backend
 * on the same origin. The login token is kept in sessionStorage (cleared when
 * the tab closes) and sent only to this server. Text is always inserted with
 * textContent, never as HTML.
 */
(function () {
  "use strict";

  var S = { token: sessionStorage.getItem("thodar.token"), me: null, pid: null, tab: "record", tz: 330 };
  var main = document.getElementById("main");

  // ------------------------------------------------------------------ helpers
  function h(tag, attrs, kids) {
    var el = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      var v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === "text") el.textContent = v;
      else if (k === "on") Object.keys(v).forEach(function (ev) { el.addEventListener(ev, v[ev]); });
      else el.setAttribute(k, v === true ? "" : String(v));
    });
    [].concat(kids || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      el.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    });
    return el;
  }
  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
  function badge(text, tone) { return h("span", { class: "b " + (tone || ""), text: text }); }
  function empty(t) { return h("p", { class: "empty", text: t }); }
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  /** Show a UTC timestamp in the patient's configured offset (default IST). */
  function local(iso) {
    var t = Date.parse(iso);
    if (!isFinite(t)) return null;
    return new Date(t + S.tz * 60000);
  }
  function fmtDT(iso) { var d = local(iso); return d ? d.getUTCDate() + " " + MONTHS[d.getUTCMonth()] + " " + d.getUTCFullYear() + ", " + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()) : "—"; }
  function fmtT(iso) { var d = local(iso); return d ? pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()) : "—"; }
  function fmtDay(iso) { var d = local(iso); return d ? d.getUTCDate() + " " + MONTHS[d.getUTCMonth()] + " " + d.getUTCFullYear() : "—"; }
  function fmtD(s) { var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s || ""); return m ? Number(m[3]) + " " + MONTHS[Number(m[2]) - 1] + " " + m[1] : "—"; }
  function tzLabel() { var a = Math.abs(S.tz); return "UTC" + (S.tz >= 0 ? "+" : "-") + pad(Math.floor(a / 60)) + ":" + pad(a % 60); }

  var LABEL = { heart_rate: "Heart rate", spo2: "SpO₂", temperature: "Temperature", resp_rate: "Respiratory rate",
    bp_systolic: "BP systolic", bp_diastolic: "BP diastolic", blood_glucose: "Blood glucose", body_weight: "Body weight",
    symptom: "Symptom", clinical_observation: "Clinical observation" };
  var EVENT = { prescribed: "Prescribed (not proof of intake)", dispensed: "Dispensed", administered: "Given by staff",
    patient_reported_taken: "Reported taken (unverified)", patient_reported_missed: "Reported missed",
    discontinued: "Discontinued", changed: "Changed", status_unknown: "Status unknown" };
  var SOURCE = { clinician_entered: "clinician", patient_reported: "you reported", caregiver_reported: "caregiver reported",
    device_measured: "wearable", simulated: "SIMULATED", recorded_replay: "recorded replay" };
  function src(s, v) {
    var out = [badge(SOURCE[s] || s, s === "simulated" ? "sim" : "")];
    if (v) out.push(badge(v, v === "verified" ? "ok" : "warn"));
    return out;
  }
  function value(num, text, unit) {
    if (typeof num === "number") return num + (unit ? " " + (unit === "degC" ? "°C" : unit) : "");
    return text || "Unavailable";
  }

  function api(method, path, body) {
    var opts = { method: method, headers: { Accept: "application/json" } };
    if (S.token) opts.headers.Authorization = "Bearer " + S.token;
    if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
    return fetch(path, opts).then(function (r) {
      if (r.status === 204) return { ok: true, status: 204, data: null };
      return r.json().then(function (d) { return { ok: r.ok, status: r.status, data: d }; },
        function () { return { ok: false, status: r.status, data: null }; });
    }, function () { return { ok: false, status: 0, data: null }; }).then(function (res) {
      if (res.status === 401 && S.token) { signOut("Your session has ended. Please sign in again."); }
      return res;
    });
  }
  function errText(r) {
    if (r.status === 0) return "The THODAR server is not reachable.";
    var m = r.data && r.data.error && r.data.error.message;
    return m || "Request failed (HTTP " + r.status + ").";
  }
  function loading() { clear(main).appendChild(h("p", { class: "muted", text: "Loading…" })); }
  function errorView(r) { clear(main).appendChild(h("section", null, [h("p", { class: "msg err", text: errText(r) }), h("button", { class: "ghost", on: { click: render } }, "Try again")])); }

  // ------------------------------------------------------------------ session
  function signOut(note) {
    if (S.token) api("POST", "/auth/logout");
    S.token = null; S.me = null; S.pid = null;
    sessionStorage.removeItem("thodar.token");
    loginView(note);
  }

  function loginView(note) {
    document.getElementById("tabs").hidden = true;
    clear(document.getElementById("who"));
    var login = h("input", { autocomplete: "username", "aria-label": "Login name" });
    var pw = h("input", { type: "password", autocomplete: "current-password", "aria-label": "Password" });
    var msg = h("p", { class: "msg" + (note ? " err" : ""), text: note || "" });
    var btn = h("button", { type: "submit" }, "Sign in");
    clear(main).appendChild(h("section", null, [
      h("h1", { text: "Sign in" }),
      h("p", { class: "muted", text: "For patients and caregivers. Hospital staff use the THODAR hospital dashboard." }),
      h("form", { on: { submit: function (ev) {
        ev.preventDefault();
        btn.disabled = true; msg.textContent = "Signing in…"; msg.className = "msg";
        api("POST", "/auth/login", { login: login.value.trim(), password: pw.value }).then(function (r) {
          btn.disabled = false; pw.value = "";
          if (!r.ok) { msg.textContent = r.status === 401 ? "Login name or password is incorrect." : errText(r); msg.className = "msg err"; return; }
          S.token = r.data.access_token;
          sessionStorage.setItem("thodar.token", S.token);
          start();
        });
      } } }, [h("label", null, ["Login name", login]), h("label", null, ["Password", pw]), btn, msg]),
    ]));
  }

  var TABS = [["record", "My record"], ["reports", "Hourly Health Reports"], ["wearable", "Wearable"], ["qr", "QR code"], ["add", "Report"]];

  function start() {
    loading();
    api("GET", "/auth/me").then(function (r) {
      if (!r.ok) { loginView(r.status === 401 ? null : errText(r)); return; }
      S.me = r.data;
      if (S.me.role !== "patient" && S.me.role !== "caregiver") {
        clear(main).appendChild(h("section", null, [h("p", { text: "This app is for patients and caregivers. Hospital staff use the THODAR hospital dashboard." }),
          h("button", { class: "ghost", on: { click: function () { signOut(); } } }, "Sign out")]));
        return;
      }
      var who = clear(document.getElementById("who"));
      who.appendChild(document.createTextNode(S.me.display_name + " · " + S.me.role));
      who.appendChild(h("button", { on: { click: function () { signOut(); } } }, "Sign out"));
      if (S.me.role === "patient") { S.pid = S.me.patient_id; buildTabs(); render(); return; }
      api("GET", "/patients").then(function (pr) {
        if (!pr.ok) { errorView(pr); return; }
        if (!pr.data.items.length) { clear(main).appendChild(h("section", null, empty("No patient has shared their record with you yet."))); return; }
        S.pid = pr.data.items[0].id;
        buildTabs(); render();
      });
    });
  }

  function buildTabs() {
    var nav = clear(document.getElementById("tabs"));
    nav.hidden = false;
    TABS.filter(function (t) { return S.me.role === "patient" || ["record", "reports", "add"].indexOf(t[0]) !== -1; }).forEach(function (t) {
      nav.appendChild(h("button", { "data-tab": t[0], "aria-current": S.tab === t[0] ? "page" : null, on: { click: function () {
        S.tab = t[0];
        nav.querySelectorAll("button").forEach(function (b) { if (b.dataset.tab === S.tab) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
        render();
      } } }, t[1]));
    });
  }

  function render() {
    ({ record: recordView, reports: reportsView, wearable: wearableView, qr: qrView, add: addView }[S.tab] || recordView)();
  }

  // ------------------------------------------------------------------ record
  function recordView() {
    loading();
    api("GET", "/patients/" + S.pid + "/full-record").then(function (r) {
      if (!r.ok) { errorView(r); return; }
      var R = r.data, p = R.patient;
      S.tz = typeof p.utc_offset_minutes === "number" ? p.utc_offset_minutes : 330;
      clear(main);
      main.appendChild(h("section", null, [
        h("h1", null, [[p.given_name, p.family_name].filter(Boolean).join(" "), p.is_synthetic ? badge("synthetic demo", "sim") : null]),
        h("p", { class: "muted", text: "Born " + fmtD(p.date_of_birth) + " · " + (p.sex || "sex not recorded") + " · THODAR ID " + p.id.slice(0, 8) }),
        h("p", { class: "muted small", text: "Last updated " + fmtDT(R.last_updated) + " (" + tzLabel() + "). Shared with: " + (R.shared_with_hospitals.join(", ") || "no hospital") }),
      ]));
      main.appendChild(h("section", null, [h("h2", { text: "Allergies" }), R.allergies.length ? h("div", null, R.allergies.map(function (a) {
        return h("div", { class: "item" }, [h("strong", { text: a.substance }), badge(a.severity, a.severity === "severe" ? "err" : "warn"),
          h("div", { text: "Reaction: " + (a.reaction || "not recorded") }), h("div", { class: "muted small" }, ["Recorded " + fmtDT(a.recorded_at) + " "].concat(src(a.source, a.verification)))]);
      })) : empty("No allergies recorded.")]));
      main.appendChild(h("section", null, [h("h2", { text: "Medications" }),
        h("p", { class: "muted small", text: "A prescription is not proof a medicine was taken. Your own reports are marked unverified." }),
        R.medications.length ? h("div", null, R.medications.map(function (m) {
          return h("div", { class: "item" }, [h("strong", { text: m.name }), badge(m.status, m.status === "active" ? "ok" : ""),
            h("div", { text: [m.dose, m.frequency, m.route].filter(Boolean).join(" · ") || "Dose not recorded" }),
            h("div", { class: "muted small", text: "Prescriber: " + (m.prescriber || "not recorded") + (m.hospital ? " · " + m.hospital : "") }),
            whyBlock(m),
            h("ul", { class: "small" }, m.events.map(function (e) { return h("li", null, [(EVENT[e.event_type] || e.event_type) + " · " + fmtDT(e.occurred_at) + " "].concat(src(e.source, e.verification))); }))]);
        })) : empty("No medications recorded.")]));
      main.appendChild(h("section", null, [h("h2", { text: "Medication review (Vēr, automated)" }),
        h("p", { class: "infobox", text: "SYNTHETIC DATA — NOT CLINICALLY VALIDATED. These are automatic checks of your medication history for your doctors to review. They are not a diagnosis. Do not stop or change any medicine because of them; talk to your doctor." }),
        R.ver_findings.length ? h("div", null, R.ver_findings.map(function (f) {
          return h("div", { class: "item" }, [h("strong", { text: f.title }), badge("automated", "sim"), badge(f.status, f.status === "open" ? "warn" : "ok"),
            h("div", { class: "small", text: f.explanation }),
            h("ol", { class: "small muted" }, f.chain.map(function (c) { return h("li", { text: fmtDT(c.time) + " · " + c.label + (c.hospital ? " · " + c.hospital : "") }); }))]);
        })) : empty("No automated findings.")]));
      main.appendChild(h("section", null, [h("h2", { text: "Medical history" }), R.conditions.length ? h("div", null, R.conditions.map(function (c) {
        return h("div", { class: "item" }, [h("strong", { text: c.name }), badge(c.status), h("div", { class: "muted small" }, ["Onset " + fmtD(c.onset_date) + " · recorded " + fmtDT(c.recorded_at) + " "].concat(src(c.source, c.verification)))]);
      })) : empty("No conditions recorded.")]));
      main.appendChild(h("section", null, [h("h2", { text: "Follow-ups" }), R.follow_ups.length ? h("div", null, R.follow_ups.map(function (f) {
        var open = f.status === "requested" || f.status === "scheduled";
        var overdue = open && f.due_date && f.due_date < new Date().toISOString().slice(0, 10);
        return h("div", { class: "item" }, [h("strong", { text: f.description }), badge(f.status, open ? "warn" : "ok"), overdue ? badge("overdue", "err") : null,
          h("div", { class: "muted small", text: "Due " + fmtD(f.due_date) + " · requested by " + (f.requested_by_hospital || "—") })]);
      })) : empty("No follow-ups.")]));
      main.appendChild(h("section", null, [h("h2", { text: "Hospital visits" }), R.encounters.length ? h("div", null, R.encounters.map(function (e) {
        return h("div", { class: "item" }, [h("strong", { text: e.hospital || "Hospital" }), badge(e.encounter_type), h("div", { text: e.reason || "" }),
          h("div", { class: "muted small", text: fmtDT(e.started_at) + " · " + (e.responsible_clinician || "") + (e.has_clinician_only_notes ? " · clinician-only notes exist" : "") })]);
      })) : empty("No hospital visits recorded.")]));
      main.appendChild(h("section", null, [h("h2", { text: "Documents" }), R.documents.length ? h("div", null, R.documents.map(function (d) {
        return h("div", { class: "item" }, [h("strong", { text: d.title }), badge(d.category.replace(/_/g, " ")),
          h("div", { class: "row" }, [h("span", { class: "muted small", text: fmtD(d.document_date) + " · " + Math.max(1, Math.round(d.size_bytes / 1024)) + " KB" }),
            h("button", { class: "ghost", on: { click: function () { openDocument(d); } } }, "Open")])]);
      })) : empty("No documents uploaded.")]));
    });
  }

  var RELATION = { treats: "For", triggered_by: "Possibly linked symptom", stopped_because: "Stopped because",
    changed_because: "Changed because", restarted_after: "Restarted after", reason_unknown: "Purpose not known" };

  /** What a medicine is for, who recorded it, and a way to say "I'm not sure". */
  function whyBlock(m) {
    var msg = h("span", { class: "msg small" });
    var list = m.reasons && m.reasons.length ? h("ul", { class: "small" }, m.reasons.map(function (r) {
      return h("li", null, [h("strong", { text: (RELATION[r.relation] || r.relation) + ": " }), (r.about || r.category || "—") + " "]
        .concat(src(r.source, r.verification)).concat([h("span", { class: "muted", text: " " + (r.hospital || r.recorded_by || "") + " · " + fmtDT(r.recorded_at) })]));
    })) : h("p", { class: "small empty", text: "No one has recorded what this medicine is for." });
    var ask = m.status === "active" ? h("button", { class: "ghost", on: { click: function () {
      api("POST", "/patients/" + S.pid + "/medications/" + m.id + "/reasons", { relation: "reason_unknown", reason_text: "Patient is not sure what this medicine is for" }).then(function (x) {
        msg.className = "msg small " + (x.ok ? "ok" : "err");
        msg.textContent = x.ok ? "Noted for your doctors (your report, unverified)." : errText(x);
      });
    } } }, "I'm not sure what this is for") : null;
    return h("div", null, [list, h("div", { class: "row" }, [ask, msg])]);
  }

  function openDocument(d) {
    var w = window.open("", "_blank");
    fetch("/patients/" + S.pid + "/documents/" + d.id + "/content", { headers: { Authorization: "Bearer " + S.token } }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.blob();
    }).then(function (b) {
      var url = URL.createObjectURL(b);
      if (w) w.location = url; else window.location = url;
    }).catch(function () { if (w) w.close(); alert("The document could not be opened."); });
  }

  // ------------------------------------------------------------ hourly reports
  function reportsView() {
    loading();
    api("GET", "/patients/" + S.pid + "/hourly-reports?limit=168").then(function (r) {
      if (!r.ok) { errorView(r); return; }
      clear(main);
      var sec = h("section", null, [h("h2", { text: "Hourly Health Reports" }),
        h("p", { class: "muted small", text: "One report for every completed hour since your wearable was registered, created automatically by THODAR. Times in " + tzLabel() + "." })]);
      main.appendChild(sec);
      if (!r.data.items.length) { sec.appendChild(empty("No reports yet. Reports start after a wearable is registered and its first hour has ended.")); return; }
      var lastDay = null;
      r.data.items.forEach(function (rep) {
        var day = fmtDay(rep.window_start);
        if (day !== lastDay) { sec.appendChild(h("div", { class: "day", text: day })); lastDay = day; }
        var tone = { complete: "ok", partial: "warn", no_data: "err" }[rep.status];
        sec.appendChild(h("button", { class: "rep", on: { click: function () { reportDetail(rep.id); } } }, [
          h("span", null, [h("strong", { text: fmtT(rep.window_start) + " – " + fmtT(rep.window_end) }), h("span", { class: "muted small", text: rep.data_quality_note })]),
          h("span", null, [badge(rep.status.replace("_", " "), tone), h("div", { class: "muted small num", text: rep.measurement_count + " readings" })]),
        ]));
      });
    });
  }

  function reportDetail(id) {
    loading();
    api("GET", "/patients/" + S.pid + "/hourly-reports/" + id).then(function (r) {
      if (!r.ok) { errorView(r); return; }
      var d = r.data, s = d.summary, q = s.data_quality;
      clear(main);
      main.appendChild(h("button", { class: "ghost", on: { click: reportsView } }, "← All reports"));
      main.appendChild(h("section", null, [
        h("h2", { text: fmtDay(d.window_start) + ", " + fmtT(d.window_start) + " – " + fmtT(d.window_end) }),
        h("p", null, [badge(d.status.replace("_", " "), { complete: "ok", partial: "warn", no_data: "err" }[d.status]), " ", q.note]),
        q.simulated_data_present ? h("p", null, badge("includes simulated data", "sim")) : null,
        h("p", { class: "muted small", text: "Generated " + fmtDT(d.generated_at) + " · revision " + d.revision + ". " + s.disclaimer }),
      ]));
      var codes = Object.keys(s.measurements);
      main.appendChild(h("section", null, [h("h2", { text: "Measurements" }), codes.length ? h("table", null, [
        h("tr", null, ["Measurement", "Readings", "Min", "Mean", "Max", "Change"].map(function (t) { return h("th", { text: t }); })),
      ].concat(codes.map(function (c) {
        var m = s.measurements[c], x = m.summary;
        return h("tr", null, [h("td", { text: (LABEL[c] || c) + " (" + (m.unit === "degC" ? "°C" : m.unit) + ")" }), h("td", { class: "num", text: m.readings }),
          h("td", { class: "num", text: x ? x.min : "—" }), h("td", { class: "num", text: x ? x.mean : "—" }), h("td", { class: "num", text: x ? x.max : "—" }),
          h("td", { text: x ? x.trend + " (" + (x.change > 0 ? "+" : "") + x.change + ")" : "—" })]);
      }))) : empty("No wearable readings were received in this hour."),
      q.measurement_types_not_received.length ? h("p", { class: "muted small", text: "Not received this hour: " + q.measurement_types_not_received.map(function (c) { return LABEL[c] || c; }).join(", ") }) : null]));
      main.appendChild(h("section", null, [h("h2", { text: "Data quality and device status" }),
        q.gaps_without_any_reading.length ? h("ul", null, q.gaps_without_any_reading.map(function (g) { return h("li", { text: fmtT(g.from) + "–" + fmtT(g.to) + ": no readings for " + g.minutes + " min" }); })) : h("p", { text: "No gaps." }),
        q.device_events.length ? h("ul", null, q.device_events.map(function (e) { return h("li", { text: fmtT(e.time) + " device " + e.event + (e.detail ? " (" + e.detail + ")" : "") }); })) : h("p", { class: "muted small", text: "No device events reported." })]));
      main.appendChild(h("section", null, [h("h2", { text: "Medication" }), s.medication_events.length ? h("ul", null, s.medication_events.map(function (e) {
        return h("li", null, [fmtT(e.time) + " " + e.medication + " " + (e.dose || "") + ": " + (EVENT[e.event_type] || e.event_type) + " "].concat(src(e.source, e.verification)));
      })) : empty("No medication events this hour.")]));
      main.appendChild(h("section", null, [h("h2", { text: "Your reports" }), s.patient_reported.length ? h("ul", null, s.patient_reported.map(function (e) {
        return h("li", { text: fmtT(e.time) + " " + (LABEL[e.code] || e.code) + ": " + value(e.value_number, e.value_text, e.unit) });
      })) : empty("Nothing reported this hour.")]));
      main.appendChild(h("section", null, [h("h2", { text: "All readings (" + d.readings.length + ")" }), d.readings.length ? h("table", null, [
        h("tr", null, ["Time", "Measurement", "Value", "Source"].map(function (t) { return h("th", { text: t }); })),
      ].concat(d.readings.map(function (x) {
        var t = local(x.time);
        return h("tr", null, [h("td", { text: pad(t.getUTCHours()) + ":" + pad(t.getUTCMinutes()) + ":" + pad(t.getUTCSeconds()) }), h("td", { text: LABEL[x.code] || x.code }),
          h("td", { class: "num", text: value(x.value, null, x.unit) }), h("td", null, src(x.source))]);
      }))) : empty("No readings.")]));
    });
  }

  // ------------------------------------------------------------------ wearable
  function wearableView() {
    loading();
    api("GET", "/patients/" + S.pid + "/devices").then(function (r) {
      if (!r.ok) { errorView(r); return; }
      clear(main);
      var active = r.data.items.filter(function (d) { return d.status === "active"; });
      main.appendChild(h("section", null, [h("h2", { text: "My wearable" }), r.data.items.length ? h("div", null, r.data.items.map(function (d) {
        return h("div", { class: "item" }, [h("strong", { text: d.label || "THODAR wearable" }), badge(d.status, d.status === "active" ? "ok" : ""), d.kind === "simulator" ? badge("simulator", "sim") : null,
          h("div", { class: "muted small", text: "Serial " + d.serial + " · registered " + fmtDT(d.registered_at) + " · last data " + fmtDT(d.last_seen_at) + " · status " + (d.last_status || "no data yet") }),
          d.status === "active" ? h("button", { class: "danger", on: { click: function () {
            if (!confirm("Deregister this wearable? It will stop sending data to your record.")) return;
            api("POST", "/patients/" + S.pid + "/devices/" + d.id + "/deregister").then(function (x) { if (!x.ok) alert(errText(x)); wearableView(); });
          } } }, "Deregister") : null]);
      })) : empty("No wearable registered yet.")]));
      var serial = h("input", { placeholder: "e.g. THD-2026-000123", "aria-label": "Serial number" });
      var kind = h("select", { "aria-label": "Device type" }, [h("option", { value: "wearable" }, "THODAR wearable"), h("option", { value: "simulator" }, "Software simulator (demo; data labelled simulated)")]);
      var replace = active.length ? h("label", null, [h("span", null, [h("input", { type: "checkbox", id: "replace", class: "check" }), " Replace my current wearable (" + active[0].serial + ")"])]) : null;
      var msg = h("div", { class: "msg" });
      main.appendChild(h("section", null, [h("h2", { text: "Register a wearable" }), h("label", null, ["Serial number (on the wrist unit)", serial]), h("label", null, ["Type", kind]), replace,
        h("button", { on: { click: function () {
          var body = { serial: serial.value.trim(), kind: kind.value };
          var cb = document.getElementById("replace");
          if (cb && cb.checked) body.replaces_device_id = active[0].id;
          api("POST", "/patients/" + S.pid + "/devices", body).then(function (x) {
            if (!x.ok) { msg.className = "msg err"; msg.textContent = errText(x); return; }
            clear(msg).className = "msg ok";
            msg.appendChild(h("p", { text: "Registered. Enter this device key in the wrist unit's setup. It is shown only once:" }));
            msg.appendChild(h("div", { class: "key", text: x.data.device_key }));
          });
        } } }, "Register"), msg]));
    });
  }

  // ------------------------------------------------------------------ QR code
  function qrView() {
    loading();
    api("GET", "/patients/" + S.pid + "/qr").then(function (r) {
      clear(main);
      var sec = h("section", null, [h("h2", { text: "QR code for my complete record" }),
        h("div", { class: "warnbox", text: "Anyone who scans this code, or has its link, can read your complete THODAR medical record without signing in. That is how it helps responders in an emergency. Revoke it at once if your wearable is lost." })]);
      main.appendChild(sec);
      if (r.ok) {
        var img = h("img", { alt: "QR code linking to your THODAR record", src: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(r.data.svg) });
        sec.appendChild(h("div", { class: "qr" }, [img, h("div", { class: "url", text: r.data.url }),
          h("p", { class: "muted small", text: "Created " + fmtDT(r.data.created_at) + " · last opened " + (r.data.last_used_at ? fmtDT(r.data.last_used_at) : "never") })]));
        if (r.data.url.indexOf("127.0.0.1") !== -1 || r.data.url.indexOf("localhost") !== -1) {
          sec.appendChild(h("p", { class: "infobox", text: "This link points to this computer only, so a phone cannot open it yet. The server must be made reachable from the phone's network first (see backend/README.md)." }));
        }
        sec.appendChild(h("div", { class: "row" }, [
          h("button", { class: "ghost", on: { click: function () { if (confirm("Make a new QR code? The current one stops working immediately.")) api("POST", "/patients/" + S.pid + "/qr", {}).then(qrDone); } } }, "Regenerate"),
          h("button", { class: "danger", on: { click: function () { if (confirm("Revoke the QR code? Nobody can open your record with it any more.")) api("POST", "/patients/" + S.pid + "/qr/revoke").then(qrDone); } } }, "Revoke"),
        ]));
      } else if (r.status === 404) {
        sec.appendChild(empty("You have no active QR code."));
        sec.appendChild(h("button", { on: { click: function () { api("POST", "/patients/" + S.pid + "/qr", {}).then(qrDone); } } }, "Create QR code"));
      } else {
        sec.appendChild(h("p", { class: "msg err", text: errText(r) }));
      }
    });
  }
  function qrDone(x) { if (!x.ok) alert(errText(x)); qrView(); }

  // ------------------------------------------------------------------ report symptoms / doses
  function addView() {
    loading();
    api("GET", "/patients/" + S.pid + "/medications").then(function (r) {
      if (!r.ok) { errorView(r); return; }
      clear(main);
      var text = h("textarea", { rows: 3, maxlength: 1000, "aria-label": "Symptom" });
      var smsg = h("div", { class: "msg" });
      main.appendChild(h("section", null, [h("h2", { text: "Report a symptom" }), h("label", null, ["What do you notice?", text]),
        h("button", { on: { click: function () {
          if (!text.value.trim()) { smsg.className = "msg err"; smsg.textContent = "Describe the symptom first."; return; }
          api("POST", "/patients/" + S.pid + "/observations", { code: "symptom", value_text: text.value.trim(), observed_at: new Date().toISOString() }).then(function (x) {
            smsg.className = "msg " + (x.ok ? "ok" : "err"); smsg.textContent = x.ok ? "Saved to your record (marked as reported by you)." : errText(x);
            if (x.ok) text.value = "";
          });
        } } }, "Save symptom"), smsg]));
      var active = r.data.items.filter(function (m) { return m.status === "active"; });
      main.appendChild(h("section", null, [h("h2", { text: "Medication taken or missed" }), active.length ? h("div", null, active.map(function (m) {
        var mmsg = h("div", { class: "msg" });
        function report(kind) {
          api("POST", "/patients/" + S.pid + "/medications/" + m.id + "/events", { event_type: kind, occurred_at: new Date().toISOString() }).then(function (x) {
            mmsg.className = "msg " + (x.ok ? "ok" : "err"); mmsg.textContent = x.ok ? "Saved (" + (kind === "patient_reported_taken" ? "taken" : "missed") + ", unverified report)." : errText(x);
          });
        }
        return h("div", { class: "item" }, [h("strong", { text: m.name }), h("div", { class: "muted small", text: [m.dose, m.frequency].filter(Boolean).join(" · ") }),
          h("div", { class: "row" }, [h("button", { on: { click: function () { report("patient_reported_taken"); } } }, "I took it now"),
            h("button", { class: "ghost", on: { click: function () { report("patient_reported_missed"); } } }, "I missed it")]), mmsg]);
      })) : empty("No active medications.")]));
    });
  }

  if (S.token) start(); else loginView();
})();
