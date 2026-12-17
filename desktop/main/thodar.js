"use strict";
/**
 * Main-process client for the THODAR patient-record backend (loopback HTTP).
 *
 * Why here and not in the page:
 *   - The renderer's CSP and request filter allow no http:// at all, and we
 *     keep it that way.
 *   - The login token stays in this process's memory only. It is never sent
 *     to a page, never written to disk and never logged. Restarting the app
 *     signs the user out.
 *   - Pages can only ask for a fixed list of operations (OPS). Ids and bodies
 *     are checked here, and the backend checks everything again: this client
 *     enforces nothing about who may see what; the backend does.
 * Results are plain objects, never exceptions:
 *   { ok: true, status, data }
 *   { ok: false, status, kind, message, fields? }   kind is one of
 *   unauthenticated | forbidden | not_found | validation | conflict | server |
 *   unavailable | timeout | malformed | bad_request
 */
const http = require("node:http");
const { normaliseServiceUrl } = require("./validate");

const ID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const CODE_RE = /^[a-z0-9_]{1,40}$/;
const MAX_RESPONSE_BYTES = 2 * 1024 * 1024;
const DEFAULT_TIMEOUT_MS = 10000;
const FOLLOW_UP_STATUSES = ["requested", "scheduled", "completed", "cancelled", "insufficient_information"];

/** Every operation a page may request. path() receives validated params. */
const OPS = Object.freeze({
  "hospitals.list": { method: "GET", path: () => "/hospitals" },
  "patients.list": { method: "GET", path: () => "/patients" },
  "patient.get": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}` },
  "encounters.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/encounters` },
  "observations.list": {
    method: "GET", ids: ["patientId"],
    path: (p) => `/patients/${p.patientId}/observations` + (p.code ? `?code=${p.code}` : ""),
  },
  "medications.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/medications` },
  "followups.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/follow-ups` },
  "followup.update": {
    method: "PATCH", ids: ["patientId", "followUpId"],
    path: (p) => `/patients/${p.patientId}/follow-ups/${p.followUpId}`, body: followUpBody,
  },
  "grants.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/access-grants` },
  "accessLog.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/access-log` },
  "admin.users.list": { method: "GET", path: () => "/admin/users" },
  "conditions.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/conditions` },
  "allergies.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/allergies` },
  "documents.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/documents` },
  "devices.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/devices` },
  "reports.list": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/hourly-reports?limit=168` },
  "report.get": { method: "GET", ids: ["patientId", "reportId"], path: (p) => `/patients/${p.patientId}/hourly-reports/${p.reportId}` },
  // Vēr (clinician review; the backend enforces roles and access grants)
  "ver.get": { method: "GET", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/ver` },
  "ver.reason.add": {
    method: "POST", ids: ["patientId", "medicationId"],
    path: (p) => `/patients/${p.patientId}/medications/${p.medicationId}/reasons`, body: reasonBody,
  },
  "ver.finding.acknowledge": {
    method: "POST", ids: ["patientId", "findingId"],
    path: (p) => `/patients/${p.patientId}/ver/findings/${p.findingId}/acknowledge`, body: noteBody(false),
  },
  "ver.finding.dismiss": {
    method: "POST", ids: ["patientId", "findingId"],
    path: (p) => `/patients/${p.patientId}/ver/findings/${p.findingId}/dismiss`, body: noteBody(true),
  },
  "ver.draft": { method: "POST", ids: ["patientId"], path: (p) => `/patients/${p.patientId}/ver/review-draft`, body: draftBody },
});

const RELATIONS = ["treats", "triggered_by", "stopped_because", "changed_because", "restarted_after", "reason_unknown"];
const CATEGORIES = ["adverse_effect", "ineffective", "condition_resolved", "patient_preference", "other", "unknown"];
function shortText(v, max) { return typeof v === "string" && v.trim() && v.length <= max ? v.trim() : null; }
function reasonBody(b) {
  if (!b || !RELATIONS.includes(b.relation)) return null;
  const out = { relation: b.relation };
  if (b.category !== undefined && b.category !== null && b.category !== "") {
    if (!CATEGORIES.includes(b.category)) return null;
    out.category = b.category;
  }
  for (const k of ["condition_id", "observation_id", "medication_event_id", "related_medication_id"]) {
    if (b[k]) { if (!ID_RE.test(b[k])) return null; out[k] = b[k]; }
  }
  if (b.reason_text) { const t = shortText(b.reason_text, 500); if (!t) return null; out.reason_text = t; }
  return out;
}
function noteBody(required) {
  return (b) => {
    const t = b && b.note ? shortText(b.note, 500) : null;
    if (required && !t) return null;
    return t ? { note: t } : {};
  };
}
function draftBody(b) {
  const name = b && shortText(b.medication_name, 200);
  if (!name || !["new", "increase_dose", "add_on"].includes(b.intent || "new")) return null;
  const out = { medication_name: name, intent: b.intent || "new" };
  if (b.for_medication_id) { if (!ID_RE.test(b.for_medication_id)) return null; out.for_medication_id = b.for_medication_id; }
  return out;
}

/** Document types the app will hand to the operating system to open. */
const OPENABLE = { "application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "text/plain": ".txt" };

function followUpBody(b) {
  if (!b || typeof b !== "object" || !FOLLOW_UP_STATUSES.includes(b.status)) return null;
  const out = { status: b.status };
  if (b.resolution_note !== undefined && b.resolution_note !== null && b.resolution_note !== "") {
    if (typeof b.resolution_note !== "string" || b.resolution_note.length > 1000) return null;
    out.resolution_note = b.resolution_note;
  }
  return out;
}

const KIND_BY_STATUS = { 400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found", 409: "conflict", 422: "validation" };

function failure(status, kind, message, fields) {
  const r = { ok: false, status, kind, message };
  if (Array.isArray(fields)) r.fields = fields.slice(0, 20);
  return r;
}

class ThodarClient {
  constructor({ baseUrl, timeoutMs } = {}) {
    this.baseUrl = normaliseServiceUrl(baseUrl, "thodar");
    this.timeoutMs = timeoutMs || DEFAULT_TIMEOUT_MS;
    this._clear();
  }

  _clear() {
    this.token = null;
    this.user = null;
    this.expiresAt = null;
    this.generation = (this.generation || 0) + 1;
  }

  /** Changing the server address ends the session (the token belongs to the old server). */
  setBaseUrl(url) {
    const next = normaliseServiceUrl(url, "thodar");
    if (next && next !== this.baseUrl) {
      this.baseUrl = next;
      this._clear();
    }
  }

  /** What a page may know about the session: never the token. */
  session() {
    if (this.token && this.expiresAt && Date.parse(this.expiresAt) <= Date.now()) this._clear();
    return { signedIn: !!this.token, user: this.user, expiresAt: this.expiresAt, server: this.baseUrl };
  }

  _send(method, path, { body, auth } = {}) {
    return new Promise((resolve) => {
      if (!this.baseUrl) return resolve(failure(0, "unavailable", "The THODAR server address is not a loopback http:// URL."));
      const payload = body === undefined ? null : JSON.stringify(body);
      const target = new URL(path, this.baseUrl + "/");
      const headers = { Accept: "application/json" };
      if (payload !== null) {
        headers["Content-Type"] = "application/json";
        headers["Content-Length"] = Buffer.byteLength(payload);
      }
      if (auth) headers.Authorization = `Bearer ${this.token}`;
      let settled = false;
      const finish = (r) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(r);
      };
      const req = http.request({ hostname: target.hostname, port: target.port, path: target.pathname + target.search, method, headers }, (res) => {
        const chunks = [];
        let size = 0;
        res.on("data", (c) => {
          size += c.length;
          if (size > MAX_RESPONSE_BYTES) {
            req.destroy();
            finish(failure(res.statusCode, "malformed", "The server's reply was too large."));
            return;
          }
          chunks.push(c);
        });
        res.on("end", () => {
          const status = res.statusCode;
          if (status === 204) return finish({ ok: true, status, data: null });
          let data;
          try {
            data = JSON.parse(Buffer.concat(chunks).toString("utf8"));
          } catch {
            return finish(failure(status, status >= 500 ? "server" : "malformed",
              status >= 500 ? "The THODAR server reported an internal error." : "The server's reply was not valid JSON."));
          }
          if (status >= 200 && status < 300) return finish({ ok: true, status, data });
          const err = data && data.error && typeof data.error === "object" ? data.error : {};
          const kind = KIND_BY_STATUS[status] || (status >= 500 ? "server" : "bad_request");
          const message = typeof err.message === "string" ? err.message.slice(0, 300)
            : status >= 500 ? "The THODAR server reported an internal error." : `Request failed (HTTP ${status}).`;
          finish(failure(status, kind, message, err.fields));
        });
        res.on("error", () => finish(failure(res.statusCode, "unavailable", "The connection to the THODAR server broke.")));
      });
      const timer = setTimeout(() => {
        req.destroy();
        finish(failure(0, "timeout", "The THODAR server did not answer in time."));
      }, this.timeoutMs);
      req.on("error", (e) => finish(failure(0, "unavailable",
        e && e.code === "ECONNREFUSED" ? "The THODAR server is not running on this computer." : "Could not reach the THODAR server.")));
      if (payload !== null) req.write(payload);
      req.end();
    });
  }

  health() {
    return this._send("GET", "/health");
  }

  async login(login, password) {
    if (typeof login !== "string" || !login.trim() || login.length > 80 || typeof password !== "string" || !password || password.length > 200) {
      return failure(0, "validation", "Enter a login name and password.");
    }
    this._clear();
    const gen = this.generation;
    const r = await this._send("POST", "/auth/login", { body: { login: login.trim(), password } });
    if (!r.ok) return r.status === 401 ? failure(401, "unauthenticated", "Login name or password is incorrect.") : r;
    const d = r.data;
    if (!d || typeof d.access_token !== "string" || typeof d.expires_at !== "string") {
      return failure(r.status, "malformed", "The server's sign-in reply was not understood.");
    }
    if (gen !== this.generation) return failure(0, "unauthenticated", "Sign-in was cancelled.");
    this.token = d.access_token;
    this.expiresAt = d.expires_at;
    const me = await this._send("GET", "/auth/me", { auth: true });
    if (!me.ok || !me.data || typeof me.data.role !== "string") {
      this._clear();
      return me.ok ? failure(me.status, "malformed", "The server's account reply was not understood.") : me;
    }
    this.user = me.data;
    return { ok: true, status: 200, data: this.session() };
  }

  async logout() {
    const hadToken = !!this.token;
    const r = hadToken ? await this._send("POST", "/auth/logout", { auth: true }) : null;
    this._clear();
    return { ok: true, status: 200, data: { signedIn: false, serverConfirmed: !!(r && r.ok) } };
  }

  /** Download one document's bytes (for opening it with the system viewer). */
  async fetchDocument(params) {
    const p = params && typeof params === "object" ? params : {};
    if (![p.patientId, p.documentId].every((x) => typeof x === "string" && ID_RE.test(x))) return failure(0, "bad_request", "Invalid record identifier.");
    if (!this.session().signedIn) return failure(401, "unauthenticated", "Please sign in.");
    return new Promise((resolve) => {
      const target = new URL(`/patients/${p.patientId}/documents/${p.documentId}/content`, this.baseUrl + "/");
      const req = http.request({ hostname: target.hostname, port: target.port, path: target.pathname, method: "GET",
        headers: { Authorization: `Bearer ${this.token}` } }, (res) => {
        const chunks = [];
        let size = 0;
        res.on("data", (c) => { size += c.length; if (size > 6 * 1024 * 1024) req.destroy(); else chunks.push(c); });
        res.on("end", () => {
          const type = String(res.headers["content-type"] || "").split(";")[0].trim();
          if (res.statusCode !== 200) return resolve(failure(res.statusCode, KIND_BY_STATUS[res.statusCode] || "server", "The document could not be downloaded."));
          if (!OPENABLE[type]) return resolve(failure(200, "malformed", "This document type cannot be opened."));
          resolve({ ok: true, status: 200, contentType: type, extension: OPENABLE[type], data: Buffer.concat(chunks) });
        });
      });
      req.setTimeout(this.timeoutMs, () => { req.destroy(); resolve(failure(0, "timeout", "The THODAR server did not answer in time.")); });
      req.on("error", () => resolve(failure(0, "unavailable", "Could not reach the THODAR server.")));
      req.end();
    });
  }

  async call(op, params) {
    const spec = Object.prototype.hasOwnProperty.call(OPS, op) ? OPS[op] : null;
    if (!spec) return failure(0, "bad_request", "Unknown operation.");
    const p = params && typeof params === "object" ? params : {};
    for (const k of spec.ids || []) {
      if (typeof p[k] !== "string" || !ID_RE.test(p[k])) return failure(0, "bad_request", "Invalid record identifier.");
    }
    if (p.code !== undefined && (typeof p.code !== "string" || !CODE_RE.test(p.code))) return failure(0, "bad_request", "Invalid observation code.");
    let body;
    if (spec.body) {
      body = spec.body(p.body);
      if (!body) return failure(0, "validation", "The update was not valid.");
    }
    if (!this.session().signedIn) return failure(401, "unauthenticated", "Please sign in.");
    const gen = this.generation;
    const r = await this._send(spec.method, spec.path(p), { body, auth: true });
    if (!r.ok && r.status === 401) {
      if (gen === this.generation) this._clear();
      return failure(401, "unauthenticated", "Your session has ended. Please sign in again.");
    }
    return r;
  }
}

module.exports = { ThodarClient, OPS, ID_RE, FOLLOW_UP_STATUSES, OPENABLE };
