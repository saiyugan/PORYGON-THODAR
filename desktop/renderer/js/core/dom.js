/* Tiny DOM helpers. Text is always set with textContent, never parsed as HTML. */
(function () {
  "use strict";

  function h(tag, attrs, children) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "class") el.className = v;
        else if (k === "text") el.textContent = v;
        else if (k === "on") Object.keys(v).forEach(function (ev) { el.addEventListener(ev, v[ev]); });
        else if (k === "style") Object.keys(v).forEach(function (p) { el.style.setProperty(p, v[p]); });
        else if (k === "dataset") Object.keys(v).forEach(function (d) { el.dataset[d] = v[d]; });
        else el.setAttribute(k, v === true ? "" : String(v));
      });
    }
    append(el, children);
    return el;
  }

  function append(el, children) {
    if (children === null || children === undefined || children === false) return el;
    if (!Array.isArray(children)) children = [children];
    children.forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      el.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
    });
    return el;
  }

  function clear(el) {
    while (el.firstChild) el.removeChild(el.firstChild);
    return el;
  }

  function icon(name, cls) {
    return window.Icons.el(name, cls);
  }

  /** <span class="status" data-tone=...><i class="glyph"></i><span>label</span> <span class="txt">detail</span></span> */
  function status(tone, label, detail) {
    var s = h("span", { class: "status", "data-tone": tone, role: "status" }, [
      h("i", { class: "glyph", "aria-hidden": "true" }),
      h("span", { text: label }),
    ]);
    if (detail) append(s, h("span", { class: "txt", text: detail }));
    return s;
  }

  function setStatus(el, tone, label, detail) {
    el.dataset.tone = tone;
    clear(el);
    append(el, [h("i", { class: "glyph", "aria-hidden": "true" }), h("span", { text: label })]);
    if (detail) append(el, h("span", { class: "txt", text: detail }));
  }

  /** A status element that only re-renders when its content changes. */
  function statusEl(cls) {
    var el = h("span", { class: "status" + (cls ? " " + cls : ""), "data-tone": "idle" });
    var sig = null;
    el.set = function (tone, label, detail) {
      var s = tone + "|" + label + "|" + (detail || "");
      if (s === sig) return el;
      sig = s;
      setStatus(el, tone, label, detail);
      return el;
    };
    return el;
  }

  function setText(el, text) {
    if (el && el.textContent !== text) el.textContent = text;
  }

  function fmtClock(t) {
    var d = new Date(t);
    var p = function (n) { return (n < 10 ? "0" : "") + n; };
    return p(d.getHours()) + ":" + p(d.getMinutes()) + ":" + p(d.getSeconds());
  }

  window.DOM = { h: h, append: append, clear: clear, icon: icon, status: status, statusEl: statusEl, setStatus: setStatus, setText: setText, fmtClock: fmtClock };
})();
