"use strict";
/**
 * Main-process proxy to the local llama-server (Nemotron 3 Nano 4B).
 *
 * Why a proxy: the renderer has no network permission for http:// at all
 * (its CSP only allows the Engine WebSocket). Requests to the model go
 * through here, where we enforce:
 *   - loopback base URL only (validated in validate.js),
 *   - exactly two endpoints (/health, /v1/chat/completions),
 *   - request and response size caps, and a timeout,
 *   - cancellation by request id.
 * Bodies are never logged. Because these requests come from Node, not from
 * a web page, llama-server's CORS setting is irrelevant to the desktop app;
 * llama-server can therefore be started with a restrictive --cors-origins
 * (see tools/Start_Nemotron_Restricted.bat).
 */
const http = require("node:http");
const { normaliseServiceUrl, validateNemotronRequest } = require("./validate");

const MAX_RESPONSE_BYTES = 512 * 1024;
const inflight = new Map(); // id -> http.ClientRequest

function request(baseUrl, req, timeoutMs) {
  return new Promise((resolve) => {
    const base = normaliseServiceUrl(baseUrl, "nemotron");
    if (!base) return resolve({ ok: false, status: 0, error: "Nemotron address is not a loopback http:// URL." });
    const v = validateNemotronRequest(req);
    if (!v.ok) return resolve({ ok: false, status: 0, error: v.error });
    const id = typeof req.id === "string" && req.id.length <= 40 ? req.id : null;
    const target = new URL(v.path, base + "/");
    const limit = Math.min(Math.max(Number(timeoutMs) || 4000, 1000), 240000);
    let settled = false;
    const finish = (r) => {
      if (settled) return;
      settled = true;
      if (id) inflight.delete(id);
      clearTimeout(timer);
      resolve(r);
    };
    const r = http.request(
      { hostname: target.hostname, port: target.port, path: target.pathname, method: v.method,
        headers: v.body ? { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(v.body) } : {} },
      (res) => {
        const chunks = [];
        let size = 0;
        res.on("data", (c) => {
          size += c.length;
          if (size > MAX_RESPONSE_BYTES) {
            r.destroy();
            finish({ ok: false, status: res.statusCode, error: "Reply from the model server was too large." });
            return;
          }
          chunks.push(c);
        });
        res.on("end", () => finish({ ok: res.statusCode >= 200 && res.statusCode < 300, status: res.statusCode, text: Buffer.concat(chunks).toString("utf8") }));
        res.on("error", () => finish({ ok: false, status: res.statusCode, error: "Connection to the model server broke." }));
      }
    );
    const timer = setTimeout(() => {
      r.destroy();
      finish({ ok: false, status: 0, error: "timeout", aborted: true });
    }, limit);
    r.on("error", (e) => finish({ ok: false, status: 0, error: e && e.code === "ECONNREFUSED" ? "not reachable" : "network error" }));
    if (id) inflight.set(id, { req: r, finish });
    if (v.body) r.write(v.body);
    r.end();
  });
}

function cancel(id) {
  const entry = inflight.get(id);
  if (!entry) return false;
  entry.req.destroy();
  entry.finish({ ok: false, status: 0, error: "cancelled", aborted: true });
  return true;
}

module.exports = { request, cancel, MAX_RESPONSE_BYTES };
