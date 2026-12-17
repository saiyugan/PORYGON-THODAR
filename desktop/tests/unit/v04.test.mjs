// Unit tests for the v0.4 additions: imaging model access (main process),
// Pillow-compatible preprocessing, explainable alert rules and new prefs.
import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { ImagingModels, NAME_RE } = require("../../main/imaging.js");
const { mergePrefs, DEFAULT_PREFS, normaliseServiceUrl } = require("../../main/validate.js");
const Pre = require("../../renderer/js/imaging/preprocess.js");
const Alerts = require("../../renderer/js/core/alerts.js");

function modelDir() {
  const dir = mkdtempSync(join(tmpdir(), "khacks-models-"));
  const m = join(dir, "cxr_tb_resnet18_224");
  mkdirSync(m);
  writeFileSync(join(m, "model.onnx"), Buffer.from([1, 2, 3, 4]));
  writeFileSync(join(m, "model_meta.json"), JSON.stringify({ dataset: "cxr_tb", classes: ["normal", "tuberculosis"], input_size: 224, colour_mode: "L" }));
  writeFileSync(join(m, "metrics.json"), JSON.stringify({ n: 100, accuracy: 0.9, macro_f1: 0.88, auroc: 0.95, per_class: {} }));
  mkdirSync(join(dir, "Bad Name"));
  mkdirSync(join(dir, "no_onnx_here"));
  writeFileSync(join(dir, "no_onnx_here", "model_meta.json"), "{}");
  return dir;
}

test("imaging: lists only well-formed model folders and summarises metrics", () => {
  const im = new ImagingModels(() => modelDir());
  const r = im.list();
  assert.equal(r.models.length, 1);
  const m = r.models[0];
  assert.equal(m.name, "cxr_tb_resnet18_224");
  assert.equal(m.colour_mode, "L");
  assert.deepEqual(m.classes, ["normal", "tuberculosis"]);
  assert.equal(m.metrics.auroc, 0.95);
  assert.equal(m.task, "classification");
});

test("imaging: loads by name only; rejects traversal and unknown names", () => {
  const dir = modelDir();
  const im = new ImagingModels(() => dir);
  assert.deepEqual([...im.load("cxr_tb_resnet18_224")], [1, 2, 3, 4]);
  for (const bad of ["../x", "..", "a/b", "CAPS", "x", "a".repeat(70), null, 5]) {
    assert.throws(() => im.load(bad));
  }
  assert.throws(() => im.load("not_present_model"));
  assert.ok(NAME_RE.test("isic2016_task1_unet_192"));
});

test("imaging: missing models folder gives an empty list, not an error", () => {
  const im = new ImagingModels(() => join(tmpdir(), "khacks-definitely-missing-" + Date.now()));
  assert.deepEqual(im.list().models, []);
});

test("prefs: replay endpoint is loopback-only; imagingModelsDir never comes from the renderer", () => {
  const p = mergePrefs(DEFAULT_PREFS, { endpoints: { replay: "ws://localhost:9000" }, imagingModelsDir: "C:\\evil" });
  assert.equal(p.endpoints.replay, "ws://127.0.0.1:9000");
  assert.equal(p.imagingModelsDir, null);
  assert.equal(normaliseServiceUrl("ws://example.com:8766", "replay"), null);
  assert.equal(normaliseServiceUrl("http://127.0.0.1:8766", "replay"), null);
  const old = mergePrefs({ ...DEFAULT_PREFS, endpoints: { engine: "ws://127.0.0.1:8765", nemotron: "http://127.0.0.1:8080" } }, {});
  assert.equal(old.endpoints.replay, "ws://127.0.0.1:8766"); // older preference files gain the default
  assert.equal(mergePrefs(DEFAULT_PREFS, { lastPage: "imaging" }).lastPage, "imaging");
  assert.equal(mergePrefs(DEFAULT_PREFS, { lastPage: "replay" }).lastPage, "replay");
});

test("preprocess: Pillow-compatible resize, L conversion and normalisation", () => {
  // identity size keeps values; constant image stays constant after any resize
  const flat = new Uint8Array(50 * 40).fill(77);
  assert.ok(Pre.resizePlane(flat, 50, 40, 17, 23).every((v) => v === 77));
  const ramp = Uint8Array.from({ length: 8 }, (_, i) => i * 30);
  assert.deepEqual([...Pre.resizePlane(ramp, 8, 1, 8, 1)], [...ramp]);
  // Pillow L = (R*19595 + G*38470 + B*7471 + 0x8000) >> 16
  const rgba = new Uint8ClampedArray([255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255, 10, 20, 30, 255]);
  assert.deepEqual([...Pre.toPlanes(rgba, 2, 2, "L", false)[0]], [76, 150, 29, 18]);
  const out = Pre.preprocess(new Uint8ClampedArray(4 * 4 * 4).fill(255), 4, 4, { size: 2, mode: "RGB", mean: [0.5, 0.5, 0.5], std: [0.5, 0.5, 0.5] });
  assert.equal(out.tensor.length, 12);
  assert.ok(out.tensor.every((v) => Math.abs(v - 1) < 1e-6));
  assert.equal(Pre.pngBitDepth(new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10, ...new Array(16).fill(0), 16])), 16);
  assert.equal(Pre.pngBitDepth(new Uint8Array([255, 216, 255])), null);
});

test("alerts: explainable rules fire with previous/current/change and stay quiet on steady data", () => {
  const mk = (f) => Array.from({ length: 1300 }, (_, i) => ({ t: i * 100, v: f(i * 0.1) }));
  const steady = { heart_rate: mk(() => 82), spo2: mk(() => 97), temperature: mk(() => 36.4), resp_rate: mk(() => 16) };
  assert.deepEqual(Alerts.evaluate(steady, 129900), []);
  const worse = { heart_rate: mk((s) => 80 + s / 5), spo2: mk(() => 95), temperature: mk((s) => 36.6 - s / 400), resp_rate: mk((s) => 15 + s / 40) };
  const a = Alerts.evaluate(worse, 129900);
  const ids = a.map((x) => x.id).sort();
  assert.deepEqual(ids, ["hr_rise", "rr_rise", "spo2_low", "temp_drop"]);
  const hr = a.find((x) => x.id === "hr_rise");
  assert.ok(hr.change >= 6 && hr.previous < hr.current && /60 s/.test(hr.explanation));
  // not enough history yet -> nothing
  assert.deepEqual(Alerts.evaluate({ heart_rate: mk((s) => 80 + s).slice(0, 50) }, 5000), []);
});
