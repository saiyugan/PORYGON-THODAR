// Unit tests for the THODAR records integration: the main-process API client
// (against a local stub HTTP server), prefs/validation changes, and the
// renderer's pure display model. No real backend or patient data involved.
import test from "node:test";
import assert from "node:assert/strict";
import http from "node:http";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { ThodarClient, OPS } = require("../../main/thodar.js");
const { mergePrefs, DEFAULT_PREFS, normaliseServiceUrl, PAGES } = require("../../main/validate.js");
const M = require("../../renderer/js/records/model.js");

const PID = "11111111-2222-4333-8444-555555555555";
const FID = "66666666-7777-4888-9999-aaaaaaaaaaaa";
const TOKEN = "stub-token-value-xyz";

/** Minimal stand-in for the backend. `routes` maps "METHOD /path" to a handler. */
function stubServer(routes) {
  const seen = [];
  const server = http.createServer((req, res) => {
    let body = "";
    req.on("data", (c) => { body += c; });
    req.on("end", () => {
      seen.push({ method: req.method, url: req.url, auth: req.headers.authorization || null, body: body ? JSON.parse(body) : null });
      const fn = routes[`${req.method} ${req.url}`];
      const [status, payload, raw] = fn ? fn(req, body) : [404, { error: { status: 404, message: "Not Found" } }];
      res.writeHead(status, { "Content-Type": "application/json" });
      res.end(raw !== undefined ? raw : status === 204 ? "" : JSON.stringify(payload));
    });
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve({
    server, seen, url: `http://127.0.0.1:${server.address().port}`, close: () => new Promise((r) => server.close(r)),
  })));
}

const USER = { id: "u1", login: "dr.test", display_name: "Dr Test", role: "clinician", hospital_id: "h1", patient_id: null };
function authRoutes(extra) {
  return {
    "POST /auth/login": (_q, b) => (JSON.parse(b).password === "right-password"
      ? [200, { access_token: TOKEN, token_type: "bearer", expires_at: new Date(Date.now() + 3600e3).toISOString(), role: "clinician" }]
      : [401, { error: { status: 401, message: "Login name or password is incorrect." } }]),
    "GET /auth/me": (q) => (q.headers.authorization === `Bearer ${TOKEN}` ? [200, USER] : [401, { error: { status: 401, message: "Not signed in or session expired." } }]),
    "POST /auth/logout": () => [204, null],
    ...extra,
  };
}

test("thodar client: login keeps the token in the client and never exposes it", async () => {
  const s = await stubServer(authRoutes());
  const c = new ThodarClient({ baseUrl: s.url });
  const r = await c.login("dr.test", "right-password");
  assert.equal(r.ok, true);
  assert.equal(r.data.user.role, "clinician");
  assert.ok(!JSON.stringify(r).includes(TOKEN), "login result must not contain the token");
  assert.ok(!JSON.stringify(c.session()).includes(TOKEN), "session() must not contain the token");
  assert.equal(c.session().signedIn, true);
  await s.close();
});

test("thodar client: wrong password gives one generic message and no session", async () => {
  const s = await stubServer(authRoutes());
  const c = new ThodarClient({ baseUrl: s.url });
  const r = await c.login("dr.test", "wrong");
  assert.equal(r.ok, false);
  assert.equal(r.kind, "unauthenticated");
  assert.equal(c.session().signedIn, false);
  assert.equal((await c.login("", "x")).kind, "validation");
  await s.close();
});

test("thodar client: calls send the bearer token, unknown ops and bad ids never reach the server", async () => {
  const s = await stubServer(authRoutes({ [`GET /patients/${PID}`]: (q) => [200, { id: PID, auth: !!q.headers.authorization }] }));
  const c = new ThodarClient({ baseUrl: s.url });
  assert.equal((await c.call("patients.list")).kind, "unauthenticated"); // not signed in: no request
  await c.login("dr.test", "right-password");
  const before = s.seen.length;
  assert.equal((await c.call("patients.delete", { patientId: PID })).kind, "bad_request");
  assert.equal((await c.call("patient.get", { patientId: "../admin/users" })).kind, "bad_request");
  assert.equal((await c.call("observations.list", { patientId: PID, code: "x&y=1" })).kind, "bad_request");
  assert.equal(s.seen.length, before, "rejected calls must not reach the server");
  const ok = await c.call("patient.get", { patientId: PID });
  assert.equal(ok.ok, true);
  assert.equal(s.seen.at(-1).auth, `Bearer ${TOKEN}`);
  await s.close();
});

test("thodar client: follow-up update sends only status and note", async () => {
  const s = await stubServer(authRoutes({ [`PATCH /patients/${PID}/follow-ups/${FID}`]: (_q, b) => [200, JSON.parse(b)] }));
  const c = new ThodarClient({ baseUrl: s.url });
  await c.login("dr.test", "right-password");
  const r = await c.call("followup.update", { patientId: PID, followUpId: FID,
    body: { status: "completed", resolution_note: "Rechecked", hospital_id: "evil", resolved_by_user_id: "x" } });
  assert.deepEqual(r.data, { status: "completed", resolution_note: "Rechecked" });
  assert.equal((await c.call("followup.update", { patientId: PID, followUpId: FID, body: { status: "done" } })).kind, "validation");
  await s.close();
});

test("thodar client: maps backend errors to kinds and clears the session on 401", async () => {
  const s = await stubServer(authRoutes({
    "GET /patients": () => [401, { error: { status: 401, message: "Not signed in or session expired." } }],
    [`GET /patients/${PID}`]: () => [404, { error: { status: 404, message: "Patient record not found." } }],
    [`GET /patients/${PID}/encounters`]: () => [422, { error: { status: 422, message: "Request validation failed.", fields: [{ location: ["body"], problem: "x" }] } }],
    [`GET /patients/${PID}/medications`]: () => [500, null, "Internal Server Error"],
    [`GET /patients/${PID}/follow-ups`]: () => [200, null, "{not json"],
    "GET /admin/users": () => [403, { error: { status: 403, message: "Your role may not perform this action." } }],
  }));
  const c = new ThodarClient({ baseUrl: s.url });
  await c.login("dr.test", "right-password");
  assert.equal((await c.call("patient.get", { patientId: PID })).kind, "not_found");
  const v = await c.call("encounters.list", { patientId: PID });
  assert.equal(v.kind, "validation");
  assert.equal(v.fields.length, 1);
  assert.equal((await c.call("medications.list", { patientId: PID })).kind, "server");
  assert.equal((await c.call("followups.list", { patientId: PID })).kind, "malformed");
  assert.equal((await c.call("admin.users.list")).kind, "forbidden");
  assert.equal(c.session().signedIn, true);
  const gone = await c.call("patients.list");
  assert.equal(gone.kind, "unauthenticated");
  assert.equal(c.session().signedIn, false, "a 401 must end the local session");
  await s.close();
});

test("thodar client: server down and timeouts are reported, not hidden", async () => {
  const s = await stubServer({});
  const url = s.url;
  await s.close();
  const c = new ThodarClient({ baseUrl: url });
  const r = await c.health();
  assert.equal(r.ok, false);
  assert.equal(r.kind, "unavailable");
  const slow = http.createServer(() => { /* never answers */ });
  await new Promise((res) => slow.listen(0, "127.0.0.1", res));
  const c2 = new ThodarClient({ baseUrl: `http://127.0.0.1:${slow.address().port}`, timeoutMs: 200 });
  assert.equal((await c2.health()).kind, "timeout");
  slow.closeAllConnections();
  await new Promise((res) => slow.close(res));
});

test("thodar client: logout and server change end the session; expired sessions end locally", async () => {
  const s = await stubServer(authRoutes());
  const c = new ThodarClient({ baseUrl: s.url });
  await c.login("dr.test", "right-password");
  await c.logout();
  assert.equal(c.session().signedIn, false);
  assert.equal(s.seen.at(-1).url, "/auth/logout");
  await c.login("dr.test", "right-password");
  c.setBaseUrl("http://127.0.0.1:9999");
  assert.equal(c.session().signedIn, false);
  c.setBaseUrl(s.url);
  await c.login("dr.test", "right-password");
  c.expiresAt = new Date(Date.now() - 1000).toISOString();
  assert.equal(c.session().signedIn, false);
  await s.close();
});

test("thodar client: only loopback http addresses are accepted", () => {
  assert.equal(new ThodarClient({ baseUrl: "http://192.168.1.5:8770" }).baseUrl, null);
  assert.equal(new ThodarClient({ baseUrl: "https://127.0.0.1:8770" }).baseUrl, null);
  assert.equal(new ThodarClient({ baseUrl: "http://localhost:8770" }).baseUrl, "http://127.0.0.1:8770");
  assert.ok(Object.isFrozen(OPS));
});

test("prefs: thodar endpoint defaults, validation and new pages", () => {
  assert.equal(DEFAULT_PREFS.endpoints.thodar, "http://127.0.0.1:8770");
  assert.equal(normaliseServiceUrl("ws://127.0.0.1:8770", "thodar"), null);
  assert.equal(mergePrefs(DEFAULT_PREFS, { endpoints: { thodar: "http://10.0.0.2:8770" } }).endpoints.thodar, "http://127.0.0.1:8770");
  assert.equal(mergePrefs(DEFAULT_PREFS, { endpoints: { thodar: "http://127.0.0.1:8771" } }).endpoints.thodar, "http://127.0.0.1:8771");
  assert.equal(mergePrefs({ ...DEFAULT_PREFS, endpoints: { engine: "ws://127.0.0.1:8765" } }, {}).endpoints.thodar, "http://127.0.0.1:8770");
  for (const p of ["records", "patients", "account"]) {
    assert.ok(PAGES.includes(p));
    assert.equal(mergePrefs(DEFAULT_PREFS, { lastPage: p }).lastPage, p);
  }
});

test("records model: medication journey keeps every step separate and honest", () => {
  const med = { source: "clinician_entered", events: [
    { event_type: "patient_reported_missed", occurred_at: "2026-12-03T08:00:00Z" },
    { event_type: "prescribed", occurred_at: "2026-11-17T10:00:00Z" },
    { event_type: "patient_reported_taken", occurred_at: "2026-12-02T08:00:00Z" },
  ] };
  const j = M.medicationJourney(med);
  assert.deepEqual(j.events.map((e) => e.event_type), ["prescribed", "patient_reported_taken", "patient_reported_missed"]);
  assert.ok(j.facts.includes("No dispensing recorded."));
  assert.ok(j.facts.includes("No staff administration recorded."));
  assert.ok(j.facts.some((f) => f.includes("(unverified): 1 taken, 1 missed")));
  assert.notEqual(M.eventInfo("prescribed").label, M.eventInfo("patient_reported_taken").label);
  assert.match(M.eventInfo("prescribed").note, /does not show/);
  const reported = M.medicationJourney({ source: "patient_reported", events: [] });
  assert.match(reported.facts[0], /no prescription event/);
  for (const t of ["prescribed", "dispensed", "administered", "patient_reported_taken", "patient_reported_missed", "discontinued", "changed", "status_unknown"]) {
    assert.ok(M.EVENT[t], t);
  }
});

test("records model: follow-ups sort overdue first and counts are derived", () => {
  const list = [
    { id: "a", status: "completed", is_overdue: false, due_date: "2026-01-01" },
    { id: "b", status: "requested", is_overdue: false, due_date: "2026-12-30" },
    { id: "c", status: "requested", is_overdue: true, due_date: "2026-12-01" },
    { id: "d", status: "scheduled", is_overdue: false, due_date: null },
  ];
  assert.deepEqual(M.sortFollowUps(list).map((f) => f.id), ["c", "b", "d", "a"]);
  assert.deepEqual(M.summariseFollowUps(list), { open: 3, overdue: 1, closed: 1 });
});

test("records model: formatting never invents values", () => {
  assert.equal(M.fmtDate("2026-12-01"), "1 Dec 2026");
  assert.equal(M.fmtDate(null), "—");
  assert.equal(M.fmtDateTime("not a date"), "—");
  assert.equal(M.ageYears("1968-04-12", new Date(2026, 11, 17)), 58);
  assert.equal(M.ageYears(null), null);
  assert.equal(M.observationValue({ code: "bp_systolic", value_number: 152, unit: "mmHg" }), "152 mmHg");
  assert.equal(M.observationValue({ code: "temperature", value_number: 36.44, unit: "degC" }), "36.4 °C");
  assert.equal(M.observationValue({ code: "heart_rate", value_number: null, value_text: null }), "Unavailable");
  assert.equal(M.sourceInfo("simulated").tone, "sim");
  assert.equal(M.sourceInfo("weird").label, "weird");
});

test("records model: audit categories and error wording", () => {
  assert.equal(M.auditCategory("patient.view", "denied").label, "Refused");
  assert.equal(M.auditCategory("access.grant", "allowed").label, "Access granted");
  assert.equal(M.auditCategory("access.revoke", "allowed").label, "Access revoked");
  assert.equal(M.auditCategory("patient.create", "allowed").label, "Created");
  assert.equal(M.auditCategory("follow_up.update", "allowed").label, "Modified");
  assert.equal(M.auditCategory("encounter.list", "allowed").label, "Viewed");
  assert.match(M.errorText({ ok: false, kind: "not_found" }), /not available to your account/);
  assert.match(M.errorText({ ok: false, kind: "unavailable" }), /not reachable/);
  assert.equal(M.errorText({ ok: true }), "");
});

test("thodar client: revised-brief read operations and document download", async () => {
  const DOC = "77777777-8888-4999-aaaa-bbbbbbbbbbbb";
  const RID = "12345678-1234-4123-8123-123456789abc";
  const s = await stubServer(authRoutes({
    [`GET /patients/${PID}/hourly-reports?limit=168`]: () => [200, { items: [], count: 0 }],
    [`GET /patients/${PID}/hourly-reports/${RID}`]: () => [200, { id: RID }],
    [`GET /patients/${PID}/allergies`]: () => [200, { items: [], count: 0 }],
    [`GET /patients/${PID}/documents/${DOC}/content`]: () => [200, null, "plain text body"],
  }));
  const c = new ThodarClient({ baseUrl: s.url });
  await c.login("dr.test", "right-password");
  assert.equal((await c.call("reports.list", { patientId: PID })).ok, true);
  assert.equal((await c.call("report.get", { patientId: PID, reportId: RID })).data.id, RID);
  assert.equal((await c.call("report.get", { patientId: PID, reportId: "x" })).kind, "bad_request");
  assert.equal((await c.call("allergies.list", { patientId: PID })).ok, true);
  assert.equal((await c.call("observations.list", { patientId: PID, code: "spo2" })).kind, "not_found"); // digits allowed, reaches server
  // the stub sends JSON content-type, which is not an openable document type
  assert.equal((await c.fetchDocument({ patientId: PID, documentId: DOC })).kind, "malformed");
  assert.equal((await c.fetchDocument({ patientId: PID, documentId: "../x" })).kind, "bad_request");
  await s.close();
});

test("thodar client: Vēr write operations send only validated fields", async () => {
  const MID = "99999999-8888-4777-8666-555555555555";
  const FIND = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee";
  const echo = (_q, b) => [200, JSON.parse(b)];
  const s = await stubServer(authRoutes({
    [`POST /patients/${PID}/medications/${MID}/reasons`]: echo,
    [`POST /patients/${PID}/ver/findings/${FIND}/dismiss`]: echo,
    [`POST /patients/${PID}/ver/findings/${FIND}/acknowledge`]: echo,
    [`POST /patients/${PID}/ver/review-draft`]: echo,
  }));
  const c = new ThodarClient({ baseUrl: s.url });
  await c.login("dr.test", "right-password");
  const r = await c.call("ver.reason.add", { patientId: PID, medicationId: MID,
    body: { relation: "treats", category: "", condition_id: "", reason_text: " Hypertension ", source: "clinician_entered", verification: "verified" } });
  assert.deepEqual(r.data, { relation: "treats", reason_text: "Hypertension" }); // provenance fields never sent from the client
  assert.equal((await c.call("ver.reason.add", { patientId: PID, medicationId: MID, body: { relation: "causes" } })).kind, "validation");
  assert.equal((await c.call("ver.reason.add", { patientId: PID, medicationId: MID, body: { relation: "treats", condition_id: "../x" } })).kind, "validation");
  assert.equal((await c.call("ver.finding.dismiss", { patientId: PID, findingId: FIND, body: { note: "  " } })).kind, "validation");
  assert.deepEqual((await c.call("ver.finding.dismiss", { patientId: PID, findingId: FIND, body: { note: "Explained" } })).data, { note: "Explained" });
  assert.deepEqual((await c.call("ver.finding.acknowledge", { patientId: PID, findingId: FIND, body: {} })).data, {});
  assert.deepEqual((await c.call("ver.draft", { patientId: PID, body: { medication_name: "Zocor", intent: "new", for_medication_id: "" } })).data,
    { medication_name: "Zocor", intent: "new" });
  assert.equal((await c.call("ver.draft", { patientId: PID, body: { medication_name: "Zocor", intent: "prescribe_now" } })).kind, "validation");
  await s.close();
});
