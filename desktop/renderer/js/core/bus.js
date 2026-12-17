/*
 * Same-origin message bus between the app's own windows (BroadcastChannel).
 * Only our app:// pages can join it. Every message is shape-checked.
 *   main -> lab : {type:"snapshot", engine:{...}, preview:{...}}
 *   lab  -> main: {type:"preview", action, value}
 *   any  -> any : {type:"hello", from}
 */
(function () {
  "use strict";
  var ACTIONS = ["start", "pause", "stop", "reset", "scenario", "speed"];

  function valid(msg) {
    if (!msg || typeof msg !== "object" || typeof msg.type !== "string") return false;
    if (msg.type === "preview") {
      if (ACTIONS.indexOf(msg.action) === -1) return false;
      if (msg.action === "scenario") return ["normal", "deteriorating", "recovering"].indexOf(msg.value) !== -1;
      if (msg.action === "speed") return [1, 5, 10, 30].indexOf(msg.value) !== -1;
      return true;
    }
    return msg.type === "snapshot" || msg.type === "hello";
  }

  function Bus(name) {
    this.ch = new BroadcastChannel("khacks-bus");
    this.name = name;
    this.handlers = [];
    var self = this;
    this.ch.onmessage = function (ev) {
      if (!valid(ev.data)) return;
      self.handlers.forEach(function (fn) { fn(ev.data); });
    };
  }
  Bus.prototype.send = function (msg) { if (valid(msg)) this.ch.postMessage(msg); };
  Bus.prototype.on = function (fn) { this.handlers.push(fn); };
  Bus.valid = valid;

  window.Bus = Bus;
})();
