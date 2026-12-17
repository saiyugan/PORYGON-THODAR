/*
 * THODAR records: display vocabulary and pure helpers (no DOM, no network).
 * Shared by the records pages and the Node unit tests.
 *
 * The wording keeps provenance visible: a prescription is not proof that a
 * medicine was obtained, and a patient's report is not verified intake.
 */
(function (root) {
  "use strict";

  // Medication event types, exactly as the backend defines them.
  var EVENT = {
    prescribed: { label: "Prescribed", tone: "info", note: "A clinician prescribed it. This does not show the medicine was obtained or taken." },
    dispensed: { label: "Dispensed", tone: "info", note: "Supplied to the patient. This does not show it was taken." },
    administered: { label: "Administered by staff", tone: "ok", note: "A dose given by a healthcare professional." },
    patient_reported_taken: { label: "Reported taken", tone: "reported", note: "The patient or caregiver says a dose was taken. Not independently verified." },
    patient_reported_missed: { label: "Reported missed", tone: "warn", note: "The patient or caregiver says a dose was missed." },
    discontinued: { label: "Discontinued", tone: "err", note: "A clinician stopped this medication." },
    changed: { label: "Changed", tone: "warn", note: "A clinician changed this medication." },
    status_unknown: { label: "Status unknown", tone: "idle", note: "What happened is not known." },
  };

  var SOURCE = {
    clinician_entered: { label: "Clinician entered", tone: "ok" },
    patient_reported: { label: "Patient reported", tone: "reported" },
    caregiver_reported: { label: "Caregiver reported", tone: "reported" },
    device_measured: { label: "Device measured", tone: "info" },
    simulated: { label: "Simulated", tone: "sim" },
    recorded_replay: { label: "Recorded replay", tone: "sim" },
    imported_document: { label: "From a document", tone: "info" },
  };

  var VERIFICATION = {
    verified: { label: "Verified", tone: "ok" },
    unverified: { label: "Unverified", tone: "warn" },
    entered_in_error: { label: "Entered in error", tone: "err" },
  };

  var FOLLOW_UP = {
    requested: { label: "Requested", open: true },
    scheduled: { label: "Scheduled", open: true },
    completed: { label: "Completed", open: false },
    cancelled: { label: "Cancelled", open: false },
    insufficient_information: { label: "Insufficient information", open: false },
  };

  var ENCOUNTER_TYPE = {
    outpatient: "Outpatient", inpatient: "Inpatient", emergency: "Emergency",
    teleconsultation: "Teleconsultation", community_visit: "Community visit",
  };
  var ENCOUNTER_STATUS = { planned: "Planned", in_progress: "In progress", finished: "Finished", cancelled: "Cancelled" };
  var MEDICATION_STATUS = { active: "Active", completed: "Completed", discontinued: "Discontinued", on_hold: "On hold", unknown: "Status unknown" };

  var OBSERVATION = {
    heart_rate: { label: "Heart rate", decimals: 0 },
    spo2: { label: "SpO₂", decimals: 0 },
    temperature: { label: "Temperature", decimals: 1 },
    resp_rate: { label: "Respiratory rate", decimals: 0 },
    bp_systolic: { label: "Blood pressure, systolic", decimals: 0 },
    bp_diastolic: { label: "Blood pressure, diastolic", decimals: 0 },
    blood_glucose: { label: "Blood glucose", decimals: 0 },
    body_weight: { label: "Body weight", decimals: 1 },
    symptom: { label: "Symptom", decimals: 0 },
    clinical_observation: { label: "Clinical observation", decimals: 0 },
  };
  var UNIT = { degC: "°C", "breaths/min": "breaths/min" };

  var ROLE = { clinician: "Clinician", hospital_admin: "Hospital administrator", patient: "Patient", caregiver: "Caregiver" };

  function lookup(map, key, fallback) {
    return Object.prototype.hasOwnProperty.call(map, key) ? map[key] : fallback;
  }
  function eventInfo(type) { return lookup(EVENT, type, { label: String(type || "Unknown event"), tone: "idle", note: "" }); }
  function sourceInfo(src) { return lookup(SOURCE, src, { label: String(src || "Unknown source"), tone: "idle" }); }
  function verificationInfo(v) { return lookup(VERIFICATION, v, { label: String(v || "Unknown"), tone: "idle" }); }
  function followUpInfo(s) { return lookup(FOLLOW_UP, s, { label: String(s || "Unknown"), open: false }); }
  function roleLabel(r) { return lookup(ROLE, r, String(r || "")); }

  // ------------------------------------------------------------------ dates
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function pad(n) { return (n < 10 ? "0" : "") + n; }

  /** "2026-12-01" -> "1 Dec 2026" (calendar date, no time zone shift). */
  function fmtDate(iso) {
    if (typeof iso !== "string") return "—";
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
    if (!m) return "—";
    return Number(m[3]) + " " + MONTHS[Number(m[2]) - 1] + " " + m[1];
  }
  /** Timestamp -> local "1 Dec 2026, 14:05". */
  function fmtDateTime(iso) {
    var t = Date.parse(iso);
    if (!isFinite(t)) return "—";
    var d = new Date(t);
    return d.getDate() + " " + MONTHS[d.getMonth()] + " " + d.getFullYear() + ", " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }
  function ageYears(dobIso, now) {
    var m = typeof dobIso === "string" && /^(\d{4})-(\d{2})-(\d{2})$/.exec(dobIso);
    if (!m) return null;
    var n = now || new Date();
    var age = n.getFullYear() - Number(m[1]);
    if (n.getMonth() + 1 < Number(m[2]) || (n.getMonth() + 1 === Number(m[2]) && n.getDate() < Number(m[3]))) age -= 1;
    return age >= 0 ? age : null;
  }
  function shortId(id) { return typeof id === "string" ? id.slice(0, 8) : "—"; }
  function personName(p) {
    if (!p) return "—";
    return [p.given_name, p.family_name].filter(Boolean).join(" ") || "Unnamed record";
  }

  // ------------------------------------------------------------ observations
  function observationLabel(code) { return lookup(OBSERVATION, code, { label: String(code) }).label; }
  function observationValue(o) {
    if (!o) return "Unavailable";
    if (typeof o.value_number === "number" && isFinite(o.value_number)) {
      var dec = lookup(OBSERVATION, o.code, { decimals: 1 }).decimals;
      return o.value_number.toFixed(dec) + (o.unit ? " " + lookup(UNIT, o.unit, o.unit) : "");
    }
    if (typeof o.value_text === "string" && o.value_text) return o.value_text;
    return "Unavailable";
  }

  // --------------------------------------------------------------- follow-ups
  /** Overdue first, then other open ones by due date, then closed ones. */
  function sortFollowUps(list) {
    function rank(f) { return f.is_overdue ? 0 : followUpInfo(f.status).open ? 1 : 2; }
    return (list || []).slice().sort(function (a, b) {
      var r = rank(a) - rank(b);
      if (r) return r;
      return String(a.due_date || "9999").localeCompare(String(b.due_date || "9999"));
    });
  }
  function summariseFollowUps(list) {
    var s = { open: 0, overdue: 0, closed: 0 };
    (list || []).forEach(function (f) {
      if (f.is_overdue) s.overdue += 1;
      if (followUpInfo(f.status).open) s.open += 1; else s.closed += 1;
    });
    return s;
  }

  // -------------------------------------------------------- medication journey
  /** Events in time order plus plain statements of what is and is not recorded. */
  function medicationJourney(med) {
    var events = (med && Array.isArray(med.events) ? med.events : []).slice().sort(function (a, b) {
      return Date.parse(a.occurred_at) - Date.parse(b.occurred_at);
    });
    var count = {};
    events.forEach(function (e) { count[e.event_type] = (count[e.event_type] || 0) + 1; });
    var facts = [];
    if (!count.prescribed && med && med.source !== "clinician_entered") {
      facts.push("Recorded from a " + sourceInfo(med.source).label.toLowerCase() + " account; no prescription event is on file.");
    }
    facts.push(count.dispensed ? "Dispensing recorded " + count.dispensed + "×." : "No dispensing recorded.");
    facts.push(count.administered ? "Staff administration recorded " + count.administered + "×." : "No staff administration recorded.");
    var taken = count.patient_reported_taken || 0, missed = count.patient_reported_missed || 0;
    facts.push(taken || missed
      ? "Patient/caregiver reports (unverified): " + taken + " taken, " + missed + " missed."
      : "No patient or caregiver intake reports.");
    return { events: events, count: count, facts: facts };
  }

  // -------------------------------------------------------------- encounters
  function isOtherHospital(hospitalId, user) {
    return !!(user && user.hospital_id && hospitalId && hospitalId !== user.hospital_id);
  }
  /** Map user id -> display name from what the API already returned (encounters). */
  function knownPeople(encounters) {
    var m = {};
    (encounters || []).forEach(function (e) { if (e.responsible_user_id) m[e.responsible_user_id] = e.responsible_user_name; });
    return m;
  }

  // -------------------------------------------------------------- audit trail
  function auditCategory(action, outcome) {
    if (outcome === "denied") return { label: "Refused", tone: "err" };
    var a = String(action || "");
    if (a === "access.grant") return { label: "Access granted", tone: "ok" };
    if (a === "access.revoke") return { label: "Access revoked", tone: "warn" };
    if (/\.create$/.test(a)) return { label: "Created", tone: "info" };
    if (/\.(update|event)$/.test(a)) return { label: "Modified", tone: "warn" };
    if (/\.(view|list|log)$/.test(a)) return { label: "Viewed", tone: "idle" };
    return { label: "Other", tone: "idle" };
  }
  var AUDIT_SUBJECT = {
    patient: "patient record", encounter: "encounters", observation: "observations", medication: "medications",
    follow_up: "follow-ups", access: "sharing settings",
  };
  function auditSubject(action) {
    var key = String(action || "").split(".")[0];
    return lookup(AUDIT_SUBJECT, key, key || "record");
  }

  // ------------------------------------------------------------------ errors
  /** User-facing wording for a failed client call. Never includes record data. */
  function errorText(r) {
    if (!r || r.ok) return "";
    switch (r.kind) {
      case "unavailable": return "The THODAR records server is not reachable. Start it on this computer (backend/README.md) and try again.";
      case "timeout": return "The records server did not answer in time. Try again.";
      case "unauthenticated": return r.message || "Please sign in.";
      case "not_found": return "This record is not available to your account. It may not exist, or it has not been shared with your hospital.";
      case "forbidden": return r.message || "Your role may not do this.";
      case "validation": return r.message || "Some details were not accepted.";
      case "malformed": return "The server's reply was not understood.";
      case "server": return "The records server reported an internal error.";
      default: return r.message || "The request failed.";
    }
  }

  var api = {
    EVENT: EVENT, SOURCE: SOURCE, VERIFICATION: VERIFICATION, FOLLOW_UP: FOLLOW_UP,
    ENCOUNTER_TYPE: ENCOUNTER_TYPE, ENCOUNTER_STATUS: ENCOUNTER_STATUS, MEDICATION_STATUS: MEDICATION_STATUS,
    eventInfo: eventInfo, sourceInfo: sourceInfo, verificationInfo: verificationInfo, followUpInfo: followUpInfo,
    roleLabel: roleLabel, fmtDate: fmtDate, fmtDateTime: fmtDateTime, ageYears: ageYears, shortId: shortId,
    personName: personName, observationLabel: observationLabel, observationValue: observationValue,
    sortFollowUps: sortFollowUps, summariseFollowUps: summariseFollowUps, medicationJourney: medicationJourney,
    isOtherHospital: isOtherHospital, knownPeople: knownPeople, auditCategory: auditCategory,
    auditSubject: auditSubject, errorText: errorText, lookup: lookup,
  };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.RecordsModel = api;
})(this);
