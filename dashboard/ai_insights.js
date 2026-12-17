/*
 * K! Hacks Dashboard v0.2 (+ desktop v0.3) - Nemotron AI Insights (logic only, no DOM).
 * Shared with desktop/ via desktop/scripts/sync-shared.mjs.
 *
 * Talks to the user's own local llama.cpp server (llama-server) running
 * NVIDIA Nemotron 3 Nano 4B, through its OpenAI-compatible HTTP API:
 *     GET  <base>/health               -> {"status":"ok"} when the model is loaded
 *     POST <base>/v1/chat/completions  -> chat completion
 * Default base URL: http://127.0.0.1:8080 (what C:\AI\Start_Nemotron.bat uses).
 *
 * Design rules (see dashboard/README.md):
 *   - Analysis only runs when the user clicks "Analyse". Never per message.
 *   - The model receives a small, bounded numeric summary computed here,
 *     never raw message streams, and never patient data.
 *   - The reply is forced into a JSON shape, validated, length-capped and
 *     later shown with textContent (never innerHTML).
 *   - The dashboard adds the source label and disclaimer itself; it does not
 *     trust the model to do so.
 *   - No diagnosis, no treatment advice, no alarm language is requested.
 */
(function (root) {
  "use strict";

  var DEFAULT_BASE_URL = "http://127.0.0.1:8080";
  var MAX_OBSERVATIONS = 6;
  var MAX_LIMITATIONS = 4;
  var MAX_SUMMARY_CHARS = 700;
  var MAX_ITEM_CHARS = 300;

  var KEYS = ["heart_rate", "spo2", "temperature", "resp_rate"];

  var SYSTEM_PROMPT = [
    "You describe short summaries of SYNTHETIC physiological telemetry for a software engineering demo.",
    "Rules:",
    "1. Use only the numbers in the provided JSON. Never invent a measurement, value, unit or time.",
    "2. Describe trends and changes in plain, neutral language (e.g. 'rose from 82 to 88 bpm').",
    "3. Do NOT diagnose, name diseases, judge whether anyone is healthy or in danger, or suggest treatment, medication or actions for a patient.",
    "4. The data is not from a real patient. Do not describe it as a patient's condition.",
    "5. Each measurement has a 'trend' word (rose, fell or unchanged) comparing its first and last value. Use exactly that word; never say a value rose when its trend is 'fell'.",
    "6. If something cannot be told from the data, say so in data_limitations.",
    "7. When the JSON says \"synthetic\": true, the FIRST item of data_limitations must state that the values are synthetic (simulated), not measured from a patient or sensor.",
    "8. Be brief. Reply only with the JSON object requested.",
  ].join("\n");

  var RESPONSE_SCHEMA = {
    type: "object",
    properties: {
      summary: { type: "string" },
      observations: { type: "array", items: { type: "string" }, maxItems: MAX_OBSERVATIONS },
      data_limitations: { type: "array", items: { type: "string" }, maxItems: MAX_LIMITATIONS },
    },
    required: ["summary", "observations", "data_limitations"],
  };

  function round(value, digits) {
    var f = Math.pow(10, digits);
    return Math.round(value * f) / f;
  }

  /** Statistics for one series of {t, v} points (v === null = gap) inside a window. */
  function seriesStats(points, now, windowMs) {
    var cutoff = now - windowMs;
    var vals = [];
    var firstT = null;
    var lastT = null;
    for (var i = 0; i < points.length; i += 1) {
      var p = points[i];
      if (p.v === null || typeof p.v !== "number" || !isFinite(p.v) || p.t < cutoff) {
        continue;
      }
      if (firstT === null) { firstT = p.t; }
      lastT = p.t;
      vals.push(p.v);
    }
    if (vals.length === 0) {
      return null;
    }
    var sum = 0;
    var min = Infinity;
    var max = -Infinity;
    vals.forEach(function (v) {
      sum += v;
      if (v < min) { min = v; }
      if (v > max) { max = v; }
    });
    return {
      samples: vals.length,
      span_seconds: round((lastT - firstT) / 1000, 1),
      first: round(vals[0], 2),
      last: round(vals[vals.length - 1], 2),
      min: round(min, 2),
      max: round(max, 2),
      mean: round(sum / vals.length, 2),
      change: round(vals[vals.length - 1] - vals[0], 2),
      // Direction worded by the dashboard, so the model does not have to infer it.
      trend: vals[vals.length - 1] > vals[0] ? "rose" : (vals[vals.length - 1] < vals[0] ? "fell" : "unchanged"),
    };
  }

  /**
   * Build the bounded summary sent to the model.
   *  input = {
   *    streamLabel: "Engine Live (WebSocket)" | "Browser Simulation Preview",
   *    histories: {heart_rate: [{t, v}, ...], ...},
   *    latest:    {heart_rate: {value, unit, source, quality}, ...} (may be partial),
   *    now, windowMs,
   *    context:   small object of extra plain facts (scenario name for preview,
   *               sequence range for Engine Live). Only strings/numbers are kept.
   *  }
   * Returns null when there is nothing to analyse.
   */
  function buildSummary(input) {
    var measurements = {};
    var any = false;
    KEYS.forEach(function (key) {
      var stats = seriesStats((input.histories && input.histories[key]) || [], input.now, input.windowMs);
      var latest = input.latest && input.latest[key];
      if (!stats) {
        measurements[key] = { available: false };
        return;
      }
      any = true;
      measurements[key] = {
        available: true,
        unit: latest && typeof latest.unit === "string" ? latest.unit : null,
        source: latest && typeof latest.source === "string" ? latest.source : null,
        quality: latest && typeof latest.quality === "string" ? latest.quality : null,
        stats: stats,
      };
    });
    if (!any) {
      return null;
    }
    var context = {};
    if (input.context) {
      Object.keys(input.context).forEach(function (k) {
        var v = input.context[k];
        if (typeof v === "string") { context[k] = v.slice(0, 120); }
        else if (typeof v === "number" && isFinite(v)) { context[k] = v; }
      });
    }
    return {
      data_stream: String(input.streamLabel || "unknown").slice(0, 80),
      synthetic: true,
      window_seconds: round(input.windowMs / 1000, 0),
      context: context,
      measurements: measurements,
    };
  }

  /** The OpenAI-compatible request body for llama-server. */
  function buildRequest(summary) {
    return {
      messages: [
        { role: "system", content: SYSTEM_PROMPT },
        {
          role: "user",
          content: "Summarise this synthetic telemetry window. JSON data:\n" + JSON.stringify(summary),
        },
      ],
      max_tokens: 350,
      temperature: 0.2,
      // Nemotron 3 Nano's "thinking" mode used up whole replies in earlier tests;
      // the launcher already passes --reasoning off, this keeps other launchers safe.
      chat_template_kwargs: { enable_thinking: false },
      response_format: {
        type: "json_schema",
        json_schema: { name: "telemetry_summary", schema: RESPONSE_SCHEMA },
      },
    };
  }

  function cleanText(value, maxChars) {
    // Drop control characters (keep plain newlines), trim, cap length.
    var text = String(value).replace(/[\u0000-\u0009\u000B-\u001F\u007F]/g, " ").trim();
    if (text.length > maxChars) {
      text = text.slice(0, maxChars - 1) + "\u2026";
    }
    return text;
  }

  function cleanList(list, maxItems) {
    if (!Array.isArray(list)) { return null; }
    var out = [];
    for (var i = 0; i < list.length && out.length < maxItems; i += 1) {
      if (typeof list[i] === "string" && list[i].trim().length > 0) {
        out.push(cleanText(list[i], MAX_ITEM_CHARS));
      }
    }
    return out;
  }

  /**
   * Validate a llama-server chat completion response.
   * Returns {ok: true, summary, observations, dataLimitations, usage}
   *      or {ok: false, error}.
   */
  function parseResponse(body) {
    if (!body || typeof body !== "object" || !Array.isArray(body.choices) || body.choices.length === 0) {
      return { ok: false, error: "The model server returned no choices." };
    }
    var message = body.choices[0] && body.choices[0].message;
    var content = message && message.content;
    if (typeof content !== "string" || content.trim() === "") {
      return { ok: false, error: "The model returned an empty answer." };
    }
    var parsed;
    try {
      parsed = JSON.parse(content);
    } catch (error) {
      return { ok: false, error: "The model's answer was not valid JSON." };
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return { ok: false, error: "The model's answer was not a JSON object." };
    }
    if (typeof parsed.summary !== "string" || parsed.summary.trim() === "") {
      return { ok: false, error: "The model's answer had no summary." };
    }
    var observations = cleanList(parsed.observations, MAX_OBSERVATIONS);
    var limitations = cleanList(parsed.data_limitations, MAX_LIMITATIONS);
    if (observations === null || limitations === null) {
      return { ok: false, error: "The model's answer was missing its lists." };
    }
    var usage = body.usage && typeof body.usage === "object" ? {
      prompt_tokens: Number(body.usage.prompt_tokens) || 0,
      completion_tokens: Number(body.usage.completion_tokens) || 0,
    } : null;
    return {
      ok: true,
      summary: cleanText(parsed.summary, MAX_SUMMARY_CHARS),
      observations: observations,
      dataLimitations: limitations,
      usage: usage,
    };
  }

  var ALIASES = {
    heart_rate: ["heart_rate", "heart rate", "hr"],
    spo2: ["spo2", "sp o2", "oxygen saturation", "o2 saturation", "o2sat"],
    temperature: ["temperature", "temp"],
    resp_rate: ["resp_rate", "respiratory rate", "resp rate", "respiration rate", "breathing rate", "rr"],
  };
  var UP_WORDS = /\b(rose|risen|rising|increase|increased|increasing|went up|higher|climbed|grew)\b/;
  var DOWN_WORDS = /\b(fell|fallen|falling|decrease|decreased|decreasing|went down|lower|dropped|declined)\b/;
  var FLAT_WORDS = /\b(unchanged|constant|steady|stable|remained|stayed the same|flat)\b/;

  function mentions(sentence, key) {
    return ALIASES[key].some(function (alias) {
      return new RegExp("(^|[^a-z0-9_])" + alias.replace(/ /g, "\\s+") + "([^a-z0-9_]|$)").test(sentence);
    });
  }

  /**
   * Deterministic check of the model's wording against the dashboard's own
   * numbers. For each clause that names exactly one measurement and uses an
   * up/down/flat word, compare with that measurement's computed trend.
   * Returns a list of plain-text warnings (empty when nothing contradicts).
   */
  function checkConsistency(texts, summary) {
    var warnings = [];
    var seen = {};
    (texts || []).forEach(function (text) {
      // Clauses: split on sentence ends, semicolons, commas and "and"
      // (but not on decimal points such as 36.4).
      String(text).toLowerCase().split(/(?:\.(?!\d))|[;,\n]|\band\b|\bwhile\b|\bwhereas\b/).forEach(function (clause) {
        var keys = KEYS.filter(function (k) { return mentions(clause, k); });
        if (keys.length !== 1) { return; }
        var key = keys[0];
        var m = summary && summary.measurements && summary.measurements[key];
        if (!m || !m.available) {
          if (!seen[key + "na"]) {
            warnings.push("The AI text mentions " + key + ", but no " + key + " data was sent to it.");
            seen[key + "na"] = true;
          }
          return;
        }
        var up = UP_WORDS.test(clause);
        var down = DOWN_WORDS.test(clause);
        var flat = FLAT_WORDS.test(clause);
        if ((up ? 1 : 0) + (down ? 1 : 0) + (flat ? 1 : 0) !== 1) { return; }
        var claimed = up ? "rose" : (down ? "fell" : "unchanged");
        if (claimed !== m.stats.trend && !seen[key]) {
          warnings.push("The AI says " + key + " " + claimed + ", but the measured values " +
            (m.stats.trend === "unchanged" ? "were unchanged" : m.stats.trend) + " (" + m.stats.first + " \u2192 " + m.stats.last + "). Trust the table.");
          seen[key] = true;
        }
      });
    });
    return warnings;
  }

  /** True for http(s) URLs whose host is this computer (127.x.x.x, ::1, localhost). */
  function isLoopbackUrl(url) {
    try {
      var host = new URL(url).hostname.replace(/^\[|\]$/g, "");
      return host === "localhost" || host === "::1" || /^127(\.\d{1,3}){3}$/.test(host);
    } catch (error) {
      return false;
    }
  }

  /** Accept only plain http(s) base URLs; strip a trailing slash. */
  function normaliseBaseUrl(url) {
    if (typeof url !== "string" || !/^https?:\/\/[^\s/]+(:\d+)?\/?$/i.test(url.trim())) {
      return null;
    }
    return url.trim().replace(/\/$/, "");
  }

  /**
   * fetch() options. When an https:// page (for example the Vercel deployment)
   * calls an http:// loopback server, Chrome's Local Network Access rules need
   * targetAddressSpace: "loopback"; the user is then asked for permission once.
   */
  function fetchOptions(baseUrl, pageProtocol, extra) {
    var options = extra || {};
    if (pageProtocol === "https:" && isLoopbackUrl(baseUrl) && /^http:/i.test(baseUrl)) {
      options.targetAddressSpace = "loopback";
    }
    return options;
  }

  /**
   * Check the local server. Resolves to one of:
   *   {state: "ready"}            model loaded
   *   {state: "loading"}          server up, model still loading (HTTP 503)
   *   {state: "offline", detail}  nothing answering, or the browser refused
   */
  function checkHealth(fetchImpl, baseUrl, pageProtocol, timeoutMs) {
    var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, timeoutMs || 4000) : null;
    var opts = fetchOptions(baseUrl, pageProtocol, { method: "GET", cache: "no-store" });
    if (controller) { opts.signal = controller.signal; }
    return fetchImpl(baseUrl + "/health", opts).then(function (res) {
      if (timer) { clearTimeout(timer); }
      if (res.status === 503) { return { state: "loading" }; }
      if (!res.ok) { return { state: "offline", detail: "HTTP " + res.status }; }
      return res.json().then(function (body) {
        return body && body.status === "ok" ? { state: "ready" } : { state: "loading" };
      }, function () { return { state: "offline", detail: "unexpected /health reply" }; });
    }, function (error) {
      if (timer) { clearTimeout(timer); }
      return { state: "offline", detail: error && error.name === "AbortError" ? "timed out" : "not reachable" };
    });
  }

  var SYNTHETIC_NOTICE = "[Added by the app] These values are synthetic (simulated) test data, not measurements from a patient or sensor.";
  var SYNTHETIC_WORDS = /\b(synthetic|simulated|simulation|not (from )?(a )?real patient|not real|artificial)\b/i;

  /**
   * Make sure a completed analysis of synthetic data says so. If the model
   * already listed a limitation that mentions synthetic/simulated data, the
   * result is returned unchanged; otherwise the app's own notice is put
   * first, clearly marked as added by the app (not written by the model).
   * The list stays within MAX_LIMITATIONS.
   */
  function ensureSyntheticLimitation(result, summary) {
    if (!result || !result.ok || !summary || summary.synthetic !== true) { return result; }
    var list = Array.isArray(result.dataLimitations) ? result.dataLimitations : [];
    var mentioned = list.some(function (item) { return SYNTHETIC_WORDS.test(item); });
    result.syntheticNoticeAdded = !mentioned;
    if (!mentioned) {
      result.dataLimitations = [SYNTHETIC_NOTICE].concat(list).slice(0, MAX_LIMITATIONS);
    }
    return result;
  }

  /** Run one analysis. Resolves to parseResponse()'s result (never rejects). */
  function analyse(fetchImpl, baseUrl, pageProtocol, summary, timeoutMs) {
    var controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, timeoutMs || 180000) : null;
    var opts = fetchOptions(baseUrl, pageProtocol, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildRequest(summary)),
    });
    if (controller) { opts.signal = controller.signal; }
    var started = Date.now();
    return fetchImpl(baseUrl + "/v1/chat/completions", opts).then(function (res) {
      if (timer) { clearTimeout(timer); }
      if (!res.ok) {
        return { ok: false, error: "The model server answered HTTP " + res.status + "." };
      }
      return res.json().then(function (body) {
        var result = ensureSyntheticLimitation(parseResponse(body), summary);
        result.seconds = (Date.now() - started) / 1000;
        return result;
      }, function () {
        return { ok: false, error: "The model server's reply was not JSON." };
      });
    }, function (error) {
      if (timer) { clearTimeout(timer); }
      return {
        ok: false,
        error: error && error.name === "AbortError"
          ? "The analysis took too long and was cancelled."
          : "Could not reach the local model server.",
      };
    });
  }

  var api = {
    DEFAULT_BASE_URL: DEFAULT_BASE_URL,
    SYSTEM_PROMPT: SYSTEM_PROMPT,
    RESPONSE_SCHEMA: RESPONSE_SCHEMA,
    seriesStats: seriesStats,
    buildSummary: buildSummary,
    buildRequest: buildRequest,
    parseResponse: parseResponse,
    checkConsistency: checkConsistency,
    ensureSyntheticLimitation: ensureSyntheticLimitation,
    SYNTHETIC_NOTICE: SYNTHETIC_NOTICE,
    isLoopbackUrl: isLoopbackUrl,
    normaliseBaseUrl: normaliseBaseUrl,
    fetchOptions: fetchOptions,
    checkHealth: checkHealth,
    analyse: analyse,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    root.AIInsights = api;
  }
})(this);
