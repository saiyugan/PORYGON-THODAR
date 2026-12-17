/*
 * Imaging Lab: look at a local image and, when a trained practice model is
 * available, run it ON THIS COMPUTER (ONNX Runtime Web, WebAssembly) and show
 * the prediction with a CAM heatmap or a segmentation overlay.
 *
 * Honesty rules built in:
 *  - no model -> "Image preview only - no prediction has been generated."
 *  - every result names the model, its dataset and its held-out metrics
 *  - images are never sent anywhere (no network code here; Nemotron is never
 *    involved); embedded metadata (EXIF etc.) and file names are not shown
 *  - practice baselines on public datasets; not a diagnosis
 */
(function () {
  "use strict";
  var h = DOM.h;
  var MAX_BYTES = 60 * 1024 * 1024, MAX_SIDE = 10000;
  var S = { models: [], dir: "", model: null, sessions: {}, img: null, result: null, view: "overlay",
    zoom: 1, panX: 0, panY: 0, alpha: 0.45, busy: false, ortLoading: null };

  // ------------------------------------------------------------ ORT loader
  function loadOrt() {
    if (window.ort) return Promise.resolve(window.ort);
    if (S.ortLoading) return S.ortLoading;
    S.ortLoading = new Promise(function (res, rej) {
      var s = document.createElement("script");
      s.src = "vendor/ort/ort.wasm.min.js";
      s.onload = function () {
        try {
          window.ort.env.wasm.wasmPaths = new URL("vendor/ort/", location.href).href;
          window.ort.env.wasm.numThreads = 1;
          window.ort.env.wasm.proxy = false;
          res(window.ort);
        } catch (e) { rej(e); }
      };
      s.onerror = function () { rej(new Error("ONNX Runtime could not be loaded")); };
      document.head.appendChild(s);
    });
    return S.ortLoading;
  }
  function session(m) {
    if (S.sessions[m.name]) return S.sessions[m.name];
    S.sessions[m.name] = Promise.all([loadOrt(), window.khacks.imaging.load(m.name)]).then(function (r) {
      return r[0].InferenceSession.create(r[1], { executionProviders: ["wasm"], graphOptimizationLevel: "all" });
    });
    S.sessions[m.name].catch(function () { delete S.sessions[m.name]; });
    return S.sessions[m.name];
  }

  // ------------------------------------------------------------------ UI
  function mount(root, app) {
    S.app = app;
    S.file = h("input", { type: "file", accept: ".png,.jpg,.jpeg,.bmp,image/png,image/jpeg,image/bmp", class: "visually-hidden", "aria-label": "Choose an image file" });
    S.file.addEventListener("change", function () { if (S.file.files[0]) openFile(S.file.files[0]); S.file.value = ""; });
    S.canvas = h("canvas", { class: "img-canvas", role: "img", "aria-label": "Image viewer" });
    S.empty = h("div", { class: "img-empty" }, [DOM.icon("image", "lg"), h("strong", { text: "Drop a PNG or JPEG image here" }),
      h("span", { class: "faint", text: "or use Choose image. The image stays on this computer." })]);
    S.viewer = h("div", { class: "img-viewer", tabindex: "0", "aria-label": "Image viewer; scroll to zoom, drag to pan" }, [S.canvas, S.empty]);
    wireViewer();
    S.viewSeg = segm("View", [["original", "Original"], ["input", "Model input"], ["overlay", "Overlay"]], S.view, function (v) { S.view = v; draw(); });
    S.alphaIn = h("input", { type: "range", min: "0", max: "100", value: String(S.alpha * 100), "aria-label": "Overlay opacity",
      on: { input: function () { S.alpha = Number(S.alphaIn.value) / 100; draw(); } } });
    S.meta = h("dl", { class: "kv img-meta" });
    S.modelSel = h("select", { class: "input", "aria-label": "Model", on: { change: function () { pickModel(S.modelSel.value); } } });
    S.modelStatus = DOM.statusEl();
    S.runBtn = h("button", { class: "btn primary", type: "button", on: { click: run } }, [DOM.icon("scan", "sm"), h("span", { text: "Run model" })]);
    S.result = h("div", { class: "img-result", "aria-live": "polite" });
    S.prov = h("div", { class: "img-prov" });
    S.dirText = h("p", { class: "faint num clip img-dir" });

    DOM.append(root, [
      h("div", { class: "notice info" }, [DOM.icon("info"), h("div", null, [h("strong", { text: "Practice models, not a diagnosis. " }),
        "Baselines trained before the event on public datasets to rehearse the workflow. Not validated, not a medical device. Images are processed only on this computer and are never sent to Nemotron or any other service; file names and embedded metadata are not read or shown."])]),
      h("div", { class: "img-grid" }, [
        h("section", { class: "panel img-main" }, [
          h("div", { class: "panel-head" }, [h("h3", { text: "Image" }), S.viewSeg,
            h("button", { class: "btn", type: "button", on: { click: function () { S.file.click(); } } }, [DOM.icon("upload", "sm"), "Choose image"])]),
          S.viewer,
          h("div", { class: "img-tools" }, [
            h("button", { class: "btn ghost icon-btn", type: "button", "aria-label": "Zoom in", on: { click: function () { zoomBy(1.25); } } }, [DOM.icon("zoom-in", "sm")]),
            h("button", { class: "btn ghost icon-btn", type: "button", "aria-label": "Zoom out", on: { click: function () { zoomBy(0.8); } } }, [DOM.icon("zoom-out", "sm")]),
            h("button", { class: "btn ghost", type: "button", on: { click: function () { S.zoom = 1; S.panX = 0; S.panY = 0; draw(); } } }, [DOM.icon("maximize", "sm"), "Fit"]),
            h("label", { class: "img-alpha" }, [h("span", { text: "Overlay" }), S.alphaIn]),
            S.file,
          ]),
        ]),
        h("div", { class: "img-side" }, [
          h("section", { class: "panel" }, [
            h("div", { class: "panel-head" }, [h("h3", { text: "Model" }), S.modelStatus]),
            h("div", { class: "panel-body img-model" }, [
              S.modelSel,
              h("div", { class: "controls" }, [S.runBtn,
                h("button", { class: "btn ghost", type: "button", on: { click: refresh } }, [DOM.icon("refresh-cw", "sm"), "Refresh"]),
                h("button", { class: "btn ghost", type: "button", on: { click: chooseFolder } }, [DOM.icon("folder-open", "sm"), "Models folder…"])]),
              S.dirText,
            ]),
          ]),
          h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Result" })]), h("div", { class: "panel-body" }, S.result)]),
          h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Image details" })]), h("div", { class: "panel-body" }, S.meta)]),
          h("section", { class: "panel" }, [h("div", { class: "panel-head" }, [h("h3", { text: "Provenance & limitations" })]), h("div", { class: "panel-body" }, S.prov)]),
        ]),
      ]),
    ]);
    renderResult();
    renderMeta();
    refresh();
    new ResizeObserver(draw).observe(S.viewer);
  }

  function segm(label, items, cur, onPick) {
    var el = h("div", { class: "seg", role: "group", "aria-label": label });
    items.forEach(function (it) {
      var b = h("button", { type: "button", "data-view": it[0], "aria-pressed": String(it[0] === cur), on: { click: function () {
        el.querySelectorAll("button").forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); }); onPick(it[0]); } } }, it[1]);
      el.appendChild(b);
    });
    return el;
  }

  function refresh() {
    return window.khacks.imaging.list().then(function (r) {
      S.models = r.models || [];
      S.dir = r.dir || "";
      DOM.setText(S.dirText, "Models folder: " + (S.dir || "not set"));
      DOM.clear(S.modelSel);
      if (!S.models.length) S.modelSel.appendChild(h("option", { value: "", text: "No trained models found" }));
      S.models.forEach(function (m) { S.modelSel.appendChild(h("option", { value: m.name, text: label(m) })); });
      S.modelSel.disabled = !S.models.length;
      var keep = S.model && S.models.filter(function (m) { return m.name === S.model.name; })[0];
      pickModel(keep ? keep.name : S.models[0] && S.models[0].name);
    }).catch(function (e) {
      S.models = [];
      S.modelStatus.set("err", "Model list failed", e.message);
    });
  }
  function chooseFolder() { window.khacks.imaging.chooseFolder().then(function (r) { if (r && r.changed) refresh(); }); }
  function label(m) {
    var names = { cxr_tb: "Chest X-ray TB screening", pad_ufes_20: "Skin lesion (smartphone)", sipakmed: "Cervical cell type",
      montgomery: "Chest X-ray lung segmentation", isic2016_task1: "Skin lesion segmentation" };
    return (names[m.dataset] || m.dataset) + " — " + m.name;
  }
  function pickModel(name) {
    S.model = S.models.filter(function (m) { return m.name === name; })[0] || null;
    if (S.model) S.modelSel.value = S.model.name;
    S.result.data = null;
    S.last = null;
    renderProv();
    renderResult();
    updateButtons();
    draw();
  }
  function updateButtons() {
    S.runBtn.disabled = !S.model || !S.img || S.busy;
    if (!S.model) S.modelStatus.set("idle", "No model", "preview only");
    else if (S.busy) S.modelStatus.set("busy", "Running", null);
    else S.modelStatus.set("ok", "Ready", S.model.task);
  }

  // ---------------------------------------------------------------- image
  function openFile(file) {
    if (!/^image\/(png|jpeg|bmp)$/.test(file.type) && !/\.(png|jpe?g|bmp)$/i.test(file.name)) { flash("Only PNG, JPEG and BMP images are supported."); return; }
    if (file.size > MAX_BYTES) { flash("That file is larger than 60 MB."); return; }
    file.arrayBuffer().then(function (buf) {
      var bytes = new Uint8Array(buf);
      var depth = ImagingPre.pngBitDepth(bytes);
      return createImageBitmap(new Blob([buf], { type: file.type || "image/png" }), { colorSpaceConversion: "none", premultiplyAlpha: "none" })
        .then(function (bmp) {
          if (bmp.width > MAX_SIDE || bmp.height > MAX_SIDE) throw new Error("image larger than 10000 px");
          var c = document.createElement("canvas");
          c.width = bmp.width; c.height = bmp.height;
          var ctx = c.getContext("2d", { willReadFrequently: true });
          ctx.drawImage(bmp, 0, 0);
          S.img = { bmp: bmp, canvas: c, w: bmp.width, h: bmp.height, rgba: ctx.getImageData(0, 0, bmp.width, bmp.height).data,
            bytes: file.size, type: file.type || "unknown", depth: depth };
          S.zoom = 1; S.panX = 0; S.panY = 0;
          S.result.data = null; S.last = null; S.overlay = null;
          renderMeta(); renderResult(); updateButtons(); draw();
        });
    }).catch(function (e) { flash("The image could not be opened: " + e.message); });
  }
  function flash(msg) { S.app.log.add("app", "warn", "Imaging Lab: " + msg); DOM.clear(S.result); S.result.appendChild(h("div", { class: "notice warn" }, [DOM.icon("triangle-alert"), h("div", { text: msg })])); }

  function renderMeta() {
    DOM.clear(S.meta);
    var rows = S.img ? [["Dimensions", S.img.w + " × " + S.img.h + " px"], ["Format", S.img.type.replace("image/", "").toUpperCase()],
      ["Bit depth", S.img.depth ? S.img.depth + "-bit PNG" + (S.img.depth > 8 ? " (decoded to 8-bit; percentile window applied)" : "") : "8-bit"],
      ["File size", (S.img.bytes / 1024).toFixed(0) + " KB"], ["Not shown", "file name, EXIF and other embedded metadata"]]
      : [["Image", "none loaded"]];
    rows.forEach(function (r) { S.meta.appendChild(h("dt", { text: r[0] })); S.meta.appendChild(h("dd", { text: r[1] })); });
  }

  // ------------------------------------------------------------ inference
  function run() {
    if (!S.model || !S.img || S.busy) return;
    var m = S.model, t0 = performance.now();
    S.busy = true; updateButtons();
    DOM.clear(S.result); S.result.appendChild(h("div", { class: "status", "data-tone": "busy" }, [h("i", { class: "glyph" }), h("span", { text: "Running " + m.name + " on this computer…" })]));
    var pre = ImagingPre.preprocess(S.img.rgba, S.img.w, S.img.h, { size: m.input_size, mode: m.colour_mode, mean: m.mean, std: m.std,
      window16: S.img.depth === 16 });
    S.inputView = pre.view;
    session(m).then(function (sess) {
      var ort = window.ort;
      var feeds = {};
      feeds[sess.inputNames[0]] = new ort.Tensor("float32", pre.tensor, [1, 3, m.input_size, m.input_size]);
      return sess.run(feeds).then(function (out) { return { sess: sess, out: out }; });
    }).then(function (r) {
      var ms = performance.now() - t0, res = { model: m.name, task: m.task, ms: ms };
      if (m.task === "classification") {
        var logits = Array.from(r.out[r.sess.outputNames[0]].data);
        var mx = Math.max.apply(null, logits), ex = logits.map(function (v) { return Math.exp(v - mx); }), sum = ex.reduce(function (a, b) { return a + b; }, 0);
        res.probs = ex.map(function (v) { return v / sum; });
        res.top = res.probs.indexOf(Math.max.apply(null, res.probs));
        var feat = r.out[r.sess.outputNames[1]];
        if (feat && m.fc_weight) S.overlay = camOverlay(feat, m.fc_weight[res.top]);
      } else {
        var lg = r.out[r.sess.outputNames[0]], n = m.input_size, mask = new Uint8Array(n * n), area = 0;
        var psum = 0;
        for (var i = 0; i < n * n; i += 1) { var p = 1 / (1 + Math.exp(-lg.data[i])); psum += p; if (p > m.threshold) { mask[i] = 1; area += 1; } }
        res.areaFraction = area / (n * n);
        res.meanProb = psum / (n * n);
        S.overlay = maskOverlay(mask, n);
      }
      S.last = res;
      window.__imagingLast = res;
      S.app.log.add("app", "info", "Imaging Lab ran " + m.name + " locally (" + ms.toFixed(0) + " ms)");
      renderResult(); draw();
    }).catch(function (e) {
      S.last = null;
      flash("The model could not run: " + (e && e.message ? e.message : e));
    }).then(function () { S.busy = false; updateButtons(); });
  }

  // CAM = sum_k w_k A_k (exact Grad-CAM for a global-average-pool + linear head), ReLU, normalised
  function camOverlay(feat, w) {
    var C = feat.dims[1], fh = feat.dims[2], fw = feat.dims[3], d = feat.data, cam = new Float32Array(fh * fw), mx = 0;
    for (var k = 0; k < C; k += 1) for (var i = 0; i < fh * fw; i += 1) cam[i] += w[k] * d[k * fh * fw + i];
    for (i = 0; i < cam.length; i += 1) { cam[i] = Math.max(0, cam[i]); mx = Math.max(mx, cam[i]); }
    var c = document.createElement("canvas"); c.width = fw; c.height = fh;
    var ctx = c.getContext("2d"), img = ctx.createImageData(fw, fh);
    for (i = 0; i < cam.length; i += 1) { var v = mx ? cam[i] / mx : 0, col = turbo(v); img.data.set([col[0], col[1], col[2], Math.round(255 * Math.min(1, v * 1.4))], i * 4); }
    ctx.putImageData(img, 0, 0);
    return { canvas: c, smooth: true, kind: "cam" };
  }
  function maskOverlay(mask, n) {
    var c = document.createElement("canvas"); c.width = n; c.height = n;
    var ctx = c.getContext("2d"), img = ctx.createImageData(n, n), acc = hexRgb(Theme.css("--accent"));
    for (var i = 0; i < mask.length; i += 1) if (mask[i]) img.data.set([acc[0], acc[1], acc[2], 255], i * 4);
    ctx.putImageData(img, 0, 0);
    return { canvas: c, smooth: false, kind: "mask" };
  }
  function hexRgb(x) { var n = parseInt((x || "#3fb6a8").slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
  function turbo(t) { // compact perceptual ramp (blue -> cyan -> yellow -> red)
    var stops = [[48, 18, 59], [40, 120, 235], [30, 210, 170], [210, 230, 50], [250, 130, 20], [180, 20, 10]];
    var x = Math.min(0.9999, Math.max(0, t)) * (stops.length - 1), i = Math.floor(x), f = x - i;
    return stops[i].map(function (v, j) { return Math.round(v + (stops[i + 1][j] - v) * f); });
  }

  function renderResult() {
    DOM.clear(S.result);
    if (!S.model) {
      S.result.appendChild(h("p", { class: "img-preview-only", text: "Image preview only — no prediction has been generated." }));
      S.result.appendChild(h("p", { class: "faint sim-note", text: "No trained model was found in the models folder. Train one with imaging/scripts/train_classifier.py or choose another folder." }));
      return;
    }
    if (!S.last) {
      S.result.appendChild(h("p", { class: "img-preview-only", text: "Image preview only — no prediction has been generated." }));
      S.result.appendChild(h("p", { class: "faint sim-note", text: S.img ? "Press Run model to run " + S.model.name + " on this computer." : "Load an image first." }));
      return;
    }
    var r = S.last, m = S.model;
    if (r.task === "classification") {
      S.result.appendChild(h("div", { class: "img-top" }, [h("span", { class: "faint", text: "Model output" }),
        h("b", { text: m.classes[r.top] }), h("span", { class: "num", text: (r.probs[r.top] * 100).toFixed(1) + " % model confidence" })]));
      var list = h("ul", { class: "img-bars" });
      r.probs.map(function (p, i) { return [p, i]; }).sort(function (a, b) { return b[0] - a[0]; }).forEach(function (pi) {
        list.appendChild(h("li", null, [h("span", { class: "clip", text: m.classes[pi[1]] }),
          h("span", { class: "img-bar" }, [h("i", { style: { width: (pi[0] * 100).toFixed(1) + "%" } })]), h("span", { class: "num", text: (pi[0] * 100).toFixed(1) + " %" })]));
      });
      S.result.appendChild(list);
      S.result.appendChild(h("p", { class: "faint sim-note", text: "Confidence is the model's softmax output, not a probability of disease. The heatmap (CAM) shows where the model's evidence for this output lies; it is not proof the output is right." }));
    } else {
      S.result.appendChild(h("div", { class: "img-top" }, [h("span", { class: "faint", text: "Segmentation" }),
        h("b", { text: (r.areaFraction * 100).toFixed(1) + " % of the model input marked" }), h("span", { class: "num", text: "threshold " + m.threshold })]));
    }
    S.result.appendChild(h("p", { class: "faint num sim-note", text: m.name + " · " + r.ms.toFixed(0) + " ms on this computer (WebAssembly CPU)" }));
  }

  function renderProv() {
    DOM.clear(S.prov);
    if (!S.model) { S.prov.appendChild(h("p", { class: "faint", text: "No model selected." })); return; }
    var m = S.model, mt = m.metrics || {};
    var rows = [["Model", m.name], ["Task", m.task], ["Trained on", m.dataset], ["Input", m.input_size + " px, " + (m.colour_mode === "L" ? "greyscale" : "colour")]];
    if (mt.accuracy !== null && mt.accuracy !== undefined) rows.push(["Held-out accuracy", (mt.accuracy * 100).toFixed(1) + " % (n = " + mt.n + ")"]);
    if (mt.macro_f1 !== null && mt.macro_f1 !== undefined) rows.push(["Macro F1", mt.macro_f1.toFixed(3)]);
    if (mt.auroc) rows.push(["AUROC", mt.auroc.toFixed(3)]);
    if (mt.auroc_macro_ovr) rows.push(["AUROC (macro, one-vs-rest)", mt.auroc_macro_ovr.toFixed(3)]);
    if (mt.dice !== undefined) rows.push(["Dice (held-out mean)", mt.dice.toFixed(3) + " (n = " + mt.n + ")"]);
    if (m.licence) rows.push(["Data licence", m.licence]);
    var dl = h("dl", { class: "kv" });
    rows.forEach(function (r) { dl.appendChild(h("dt", { text: r[0] })); dl.appendChild(h("dd", { text: String(r[1]) })); });
    S.prov.appendChild(dl);
    S.prov.appendChild(h("p", { class: "faint sim-note", text: "Limitations: one public dataset, no external validation, images resized without keeping aspect ratio, labels as provided by the dataset. A practice baseline for the hackathon, not a clinical tool." }));
  }

  // ---------------------------------------------------------------- viewer
  function wireViewer() {
    var drag = null;
    S.viewer.addEventListener("dragover", function (e) { e.preventDefault(); S.viewer.classList.add("drop"); });
    S.viewer.addEventListener("dragleave", function () { S.viewer.classList.remove("drop"); });
    S.viewer.addEventListener("drop", function (e) { e.preventDefault(); S.viewer.classList.remove("drop"); var f = e.dataTransfer.files[0]; if (f) openFile(f); });
    S.viewer.addEventListener("wheel", function (e) { if (!S.img) return; e.preventDefault(); zoomBy(e.deltaY < 0 ? 1.12 : 0.89); }, { passive: false });
    S.viewer.addEventListener("pointerdown", function (e) { if (!S.img) return; drag = { x: e.clientX, y: e.clientY, px: S.panX, py: S.panY }; S.viewer.setPointerCapture(e.pointerId); });
    S.viewer.addEventListener("pointermove", function (e) { if (!drag) return; S.panX = drag.px + (e.clientX - drag.x); S.panY = drag.py + (e.clientY - drag.y); draw(); });
    S.viewer.addEventListener("pointerup", function () { drag = null; });
    S.viewer.addEventListener("keydown", function (e) { if (e.key === "+" || e.key === "=") zoomBy(1.25); if (e.key === "-") zoomBy(0.8); if (e.key === "0") { S.zoom = 1; S.panX = 0; S.panY = 0; draw(); } });
  }
  function zoomBy(f) { S.zoom = Math.min(12, Math.max(0.25, S.zoom * f)); draw(); }

  function draw() {
    if (!S.canvas) return;
    var r = S.viewer.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1);
    var W = Math.max(1, Math.round(r.width * dpr)), H = Math.max(1, Math.round(r.height * dpr));
    if (S.canvas.width !== W || S.canvas.height !== H) { S.canvas.width = W; S.canvas.height = H; }
    var ctx = S.canvas.getContext("2d");
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, W, H);
    S.empty.hidden = !!S.img;
    if (!S.img) return;
    var fit = Math.min(W / S.img.w, H / S.img.h) * 0.96 * S.zoom;
    var dw = S.img.w * fit, dh = S.img.h * fit, x = (W - dw) / 2 + S.panX * dpr, y = (H - dh) / 2 + S.panY * dpr;
    if (S.view === "input" && S.inputView && S.model) {
      var n = S.model.input_size, c = document.createElement("canvas"); c.width = n; c.height = n;
      var cx = c.getContext("2d"), img = cx.createImageData(n, n);
      for (var i = 0; i < n * n; i += 1) {
        var R = S.inputView[0][i], G = S.inputView.length > 1 ? S.inputView[1][i] : R, B = S.inputView.length > 1 ? S.inputView[2][i] : R;
        img.data.set([R, G, B, 255], i * 4);
      }
      cx.putImageData(img, 0, 0);
      var side = Math.min(dw, dh);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(c, (W - side) / 2 + S.panX * dpr, (H - side) / 2 + S.panY * dpr, side, side);
      return;
    }
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(S.img.bmp, x, y, dw, dh);
    if (S.view === "overlay" && S.overlay) {
      ctx.globalAlpha = S.alpha;
      ctx.imageSmoothingEnabled = S.overlay.smooth;
      ctx.drawImage(S.overlay.canvas, x, y, dw, dh);
      ctx.globalAlpha = 1;
    }
  }

  Pages.imaging = { mount: mount, update: function () {}, onShow: function () { refresh(); setTimeout(draw, 0); } };
})();
