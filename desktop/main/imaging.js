"use strict";
/**
 * Imaging Lab model access (main process).
 *
 * Models are folders written by imaging/scripts/train_*.py:
 *   <models dir>/<name>/model.onnx        the network
 *   <models dir>/<name>/model_meta.json   classes, input size, colour mode,
 *                                         normalisation, final-layer weights
 *   <models dir>/<name>/metrics.json      held-out test metrics (optional)
 *
 * The renderer can only (a) list models and (b) ask for one model's ONNX
 * bytes BY NAME; it never passes a path. Names are checked against a strict
 * pattern and against the folder listing, files are size-capped, and the
 * resolved path must stay inside the models folder. Images never come here:
 * they are decoded and run entirely inside the page.
 */
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

const NAME_RE = /^[a-z0-9_]{3,64}$/;
const MAX_ONNX = 200 * 1024 * 1024;
const MAX_JSON = 4 * 1024 * 1024;

function defaultModelsDir() {
  const env = process.env.KHACKS_IMAGING_MODELS_DIR;
  if (env && path.isAbsolute(env)) return env;
  return path.join(os.homedir(), "khacks-data", "imaging_processed", "models");
}

function readJson(file) {
  const st = fs.statSync(file);
  if (!st.isFile() || st.size > MAX_JSON) throw new Error("bad json file");
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

function inside(dir, file) {
  const rel = path.relative(dir, file);
  return rel && !rel.startsWith("..") && !path.isAbsolute(rel);
}

function summariseMetrics(m) {
  if (!m || typeof m !== "object") return null;
  const pick = (k) => (typeof m[k] === "number" ? m[k] : null);
  const out = { n: pick("n"), accuracy: pick("accuracy"), macro_f1: pick("macro_f1"), balanced_accuracy: pick("balanced_accuracy"),
    auroc: pick("auroc"), auroc_macro_ovr: pick("auroc_macro_ovr"), selected_epoch: pick("selected_epoch") };
  if (m.dice && typeof m.dice.mean === "number") { out.dice = m.dice.mean; out.iou = m.iou && m.iou.mean; }
  if (m.ci95_bootstrap) out.ci95 = m.ci95_bootstrap;
  if (m.split_counts) out.split_counts = m.split_counts;
  return out;
}

class ImagingModels {
  constructor(getDir) {
    this.getDir = getDir || defaultModelsDir;
  }

  dir() {
    return this.getDir() || defaultModelsDir();
  }

  list() {
    const dir = this.dir();
    const out = { dir, models: [], problems: [] };
    if (!dir || !fs.existsSync(dir)) return out;
    for (const name of fs.readdirSync(dir).sort()) {
      if (!NAME_RE.test(name)) continue;
      const folder = path.join(dir, name);
      try {
        if (!fs.statSync(folder).isDirectory()) continue;
        const onnx = path.join(folder, "model.onnx");
        const metaFile = path.join(folder, "model_meta.json");
        if (!fs.existsSync(onnx) || !fs.existsSync(metaFile)) continue;
        const meta = readJson(metaFile);
        const metricsFile = path.join(folder, "metrics.json");
        const metrics = fs.existsSync(metricsFile) ? summariseMetrics(readJson(metricsFile)) : null;
        const task = meta.task === "segmentation" ? "segmentation" : "classification";
        out.models.push({
          name,
          task,
          dataset: String(meta.dataset || ""),
          classes: Array.isArray(meta.classes) ? meta.classes.map(String).slice(0, 50) : [],
          input_size: Number(meta.input_size) || 224,
          colour_mode: meta.colour_mode === "L" ? "L" : "RGB",
          mean: Array.isArray(meta.mean) ? meta.mean.map(Number) : [0.485, 0.456, 0.406],
          std: Array.isArray(meta.std) ? meta.std.map(Number) : [0.229, 0.224, 0.225],
          threshold: typeof meta.threshold === "number" ? meta.threshold : 0.5,
          fc_weight: Array.isArray(meta.fc_weight) ? meta.fc_weight : null,
          fc_bias: Array.isArray(meta.fc_bias) ? meta.fc_bias : null,
          preprocessing: String(meta.preprocessing || ""),
          licence: String(meta.licence || ""),
          trained_at: String(meta.trained_at || ""),
          onnx_bytes: fs.statSync(onnx).size,
          metrics,
        });
      } catch (err) {
        out.problems.push(`${name}: ${err.message}`);
      }
    }
    return out;
  }

  /** ONNX bytes for one listed model (by name only). */
  load(name) {
    if (typeof name !== "string" || !NAME_RE.test(name)) throw new Error("invalid model name");
    const dir = this.dir();
    const file = path.join(dir, name, "model.onnx");
    if (!inside(dir, file)) throw new Error("invalid model path");
    const st = fs.statSync(file);
    if (!st.isFile() || st.size > MAX_ONNX) throw new Error("model file missing or too large");
    return new Uint8Array(fs.readFileSync(file));
  }
}

module.exports = { ImagingModels, defaultModelsDir, NAME_RE, summariseMetrics };
