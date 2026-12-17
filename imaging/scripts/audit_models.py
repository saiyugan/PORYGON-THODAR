"""Independent audit of the four imaging baselines (no retraining).

For every model it:
  1. rebuilds the index and QC from the raw files and re-derives the split with the
     same deterministic rule, then checks it equals the split stored in the training
     cache (proves the split manifest is reproducible);
  2. checks group separation (patient / image groups never in two splits) and exact
     pixel duplicates across splits, on the cached (resized) arrays;
  3. re-runs the SAVED weights on the held-out test split with onnxruntime and with
     PyTorch, recomputes every metric with khimg.metrics and compares with the stored
     metrics.json (proves which weights produced the reported numbers);
  4. adds what the training-time report did not have:
       - group-level (patient) bootstrap CIs, Wilson CIs per class,
       - for the binary TB model: thresholds chosen on VALIDATION only, then applied
         once to test; per-source (Montgomery / Shenzhen) results; a shortcut check
         (share of CAM evidence inside the lung field predicted by the lung U-Net),
       - for segmentation: per-image Dice/IoU distribution, HD95 boundary distance,
         worst cases (ids kept LOCAL only).
Project outputs (aggregate, no file names): imaging/models/<name>/audit.json
Local outputs (ids allowed, never uploaded): ~/khacks-data/imaging_processed/audit/<name>_cases.json
Split manifests (local): ~/khacks-data/imaging_processed/audit/<dataset>_split_manifest.csv

    venv\\Scripts\\python.exe imaging\\scripts\\audit_models.py [model ...]
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
# QC files rebuilt during the audit go to a temporary folder, never over the project reports
os.environ.setdefault("KHACKS_IMAGING_REPORTS", tempfile.mkdtemp(prefix="khacks_audit_reports_"))
sys.path.insert(0, str(HERE.parent))
import onnxruntime as ort  # noqa: E402
import torch  # noqa: E402
from scipy import ndimage  # noqa: E402

from khimg import MODELS_DOC, PROCESSED  # noqa: E402
from khimg import datasets as D  # noqa: E402
from khimg import qc as Q  # noqa: E402
from khimg.imageio import load_uint8, resize_uint8, to_tensor_array  # noqa: E402
from khimg.metrics import classification_report, segmentation_report  # noqa: E402
from khimg.models import UNet, build_classifier  # noqa: E402

AUDIT_LOCAL = PROCESSED / "audit"
MODELS = {
    "montgomery_unet_256": {"dataset": "montgomery", "task": "seg", "size": 256, "mode": "L"},
    "isic2016_task1_unet_192": {"dataset": "isic2016_task1", "task": "seg", "size": 192, "mode": "RGB"},
    "cxr_tb_resnet18_224": {"dataset": "cxr_tb", "task": "cls", "size": 224, "mode": "L"},
    "pad_ufes_20_resnet18_224": {"dataset": "pad_ufes_20", "task": "cls", "size": 224, "mode": "RGB"},
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def wilson(k, n, z=1.96):
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 4), round(float(c + h), 4)]


def to_input(X):
    t = X.astype(np.float32) / 255.0
    if t.ndim == 3:
        t = np.repeat(t[..., None], 3, -1)
    t = t.transpose(0, 3, 1, 2)
    m = np.array([0.485, 0.456, 0.406], np.float32).reshape(1, 3, 1, 1)
    s = np.array([0.229, 0.224, 0.225], np.float32).reshape(1, 3, 1, 1)
    return ((t - m) / s).astype(np.float32)


def rebuild_split(ds, mode):
    """Index + QC + split, exactly as prepare_dataset.py does it."""
    idx = D.INDEXERS[ds]()
    report, full = Q.run_qc(ds, idx.reset_index(drop=True), mode)
    split = Q.make_splits(full)
    keep = full.ok & split.notna()
    sub = full[keep].copy()
    sub["split"] = split[keep].astype(str).values
    sub["group_hash"] = [hashlib.sha256(g.encode()).hexdigest()[:12] for g in sub.group]
    return sub, report


def split_checks(cache, sub):
    sp = cache["split"]
    gh = cache["group_hash"]
    out = {"cache_rows": int(len(sp)), "rebuilt_rows": int(len(sub)),
           "split_reproduced_exactly": bool(len(sub) == len(sp) and (sub.split.values == sp).all()
                                            and (sub.group_hash.values == gh).all())}
    sets = {s: set(gh[sp == s]) for s in ("train", "val", "test")}
    out["groups_per_split"] = {s: len(v) for s, v in sets.items()}
    out["groups_shared"] = {"train&val": len(sets["train"] & sets["val"]), "train&test": len(sets["train"] & sets["test"]),
                            "val&test": len(sets["val"] & sets["test"])}
    # exact duplicates of the resized model inputs across splits
    h = np.array([hashlib.sha1(x.tobytes()).hexdigest() for x in cache["X"]])
    hs = {s: set(h[sp == s]) for s in ("train", "val", "test")}
    out["identical_model_inputs_shared"] = {"train&test": len(hs["train"] & hs["test"]), "val&test": len(hs["val"] & hs["test"]),
                                            "train&val": len(hs["train"] & hs["val"])}
    if "excluded" in set(sp):
        out["excluded_rows"] = int((sp == "excluded").sum())
    # duplicates by original file hash (from QC) across splits
    fh = {s: set(sub.sha256[sub.split == s]) for s in ("train", "val", "test")}
    out["identical_source_files_shared"] = {"train&test": len(fh["train"] & fh["test"]), "val&test": len(fh["val"] & fh["test"]),
                                            "train&val": len(fh["train"] & fh["val"])}
    return out


def onnx_session(local):
    return ort.InferenceSession(str(local / "model.onnx"), providers=["CPUExecutionProvider"])


def run_onnx(sess, X, bs=16):
    outs = []
    name = sess.get_inputs()[0].name
    for i in range(0, len(X), bs):
        o = sess.run(None, {name: to_input(X[i:i + bs])})
        outs.append(o)
    return [np.concatenate([o[j] for o in outs]) for j in range(len(outs[0]))]


def compare(stored, recomputed, keys):
    rows = {}
    for k in keys:
        a, b = stored, recomputed
        for part in k.split("."):
            a = a.get(part) if isinstance(a, dict) else None
            b = b.get(part) if isinstance(b, dict) else None
        rows[k] = {"stored": a, "recomputed": b,
                   "match": a is not None and b is not None and abs(float(a) - float(b)) < 1e-6}
    return rows


def group_bootstrap(y, prob, groups, k, n=1000, seed=2026):
    from sklearn.metrics import f1_score, roc_auc_score
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    pos = {g: np.where(groups == g)[0] for g in ug}
    acc, f1, auc = [], [], []
    for _ in range(n):
        ix = np.concatenate([pos[g] for g in rng.choice(ug, len(ug), replace=True)])
        yb, pb = y[ix], prob[ix]
        acc.append((pb.argmax(1) == yb).mean())
        f1.append(f1_score(yb, pb.argmax(1), average="macro", labels=list(range(k)), zero_division=0))
        try:
            auc.append(roc_auc_score(yb, pb[:, 1]) if k == 2 else roc_auc_score(yb, pb, multi_class="ovr", average="macro", labels=list(range(k))))
        except ValueError:
            pass
    ci = lambda a: [round(float(np.percentile(a, 2.5)), 4), round(float(np.percentile(a, 97.5)), 4)]  # noqa: E731
    return {"unit": "group (patient) resampling", "groups": int(len(ug)), "accuracy": ci(acc), "macro_f1": ci(f1), "auroc": ci(auc)}


def cam_maps(feats, fc_w, cls):
    w = fc_w[cls][:, None, None]
    c = np.maximum((feats * w).sum(0), 0)
    return c / c.max() if c.max() > 0 else c


def audit_classifier(name, cfg, cache, sub, meta, stored, local, cases):
    X, y, sp = cache["X"], cache["y"], cache["split"]
    classes = meta["classes"]
    k = len(classes)
    sess = onnx_session(local)
    te, va = sp == "test", sp == "val"
    logits, feats = run_onnx(sess, X[te])
    prob = np.exp(logits - logits.max(1, keepdims=True))
    prob /= prob.sum(1, keepdims=True)
    rep = classification_report(y[te], prob, classes)
    out = {"recomputed_vs_stored": compare(stored, rep, ["accuracy", "macro_f1", "balanced_accuracy"] +
                                           (["auroc", "auprc"] if k == 2 else ["auroc_macro_ovr"]) +
                                           ["calibration.expected_calibration_error"]),
           "confusion_matrix_recomputed": rep["confusion_matrix"],
           "confusion_matrix_matches_stored": rep["confusion_matrix"] == stored.get("confusion_matrix"),
           "per_class": {}}
    cm = np.array(rep["confusion_matrix"])
    for i, c in enumerate(classes):
        tp = int(cm[i, i]); n = int(cm[i].sum()); pp = int(cm[:, i].sum())
        out["per_class"][c] = {"support": n, "sensitivity": rep["per_class"][c]["recall_sensitivity"],
                               "sensitivity_wilson95": wilson(tp, n), "precision": rep["per_class"][c]["precision"],
                               "precision_wilson95": wilson(tp, pp), "specificity": rep["per_class"][c]["specificity"],
                               "auroc_ovr": rep["per_class"][c]["auroc_ovr"]}
    out["bootstrap_image_level_stored"] = stored.get("ci95_bootstrap")
    out["bootstrap_group_level"] = group_bootstrap(y[te], prob, cache["group_hash"][te], k)
    # PyTorch vs ONNX on the whole test split
    model = build_classifier(k, pretrained=False)
    model.load_state_dict(torch.load(local / "model.pt", map_location="cpu"))
    model.eval()
    with torch.no_grad():
        tl = torch.cat([model(torch.from_numpy(to_input(X[te][i:i + 16]))) for i in range(0, int(te.sum()), 16)]).numpy()
    out["torch_vs_onnx_all_test"] = {"images": int(te.sum()), "max_abs_logit_diff": float(np.abs(tl - logits).max()),
                                     "top_class_agreement": float((tl.argmax(1) == logits.argmax(1)).mean())}
    if k == 2:
        vl, _ = run_onnx(sess, X[va])
        pv = np.exp(vl - vl.max(1, keepdims=True)); pv = (pv / pv.sum(1, keepdims=True))[:, 1]
        pt = prob[:, 1]
        yv, yt = y[va], y[te]
        from sklearn.metrics import roc_curve
        fpr, tpr, thr = roc_curve(yv, pv)
        j = int(np.argmax(tpr - fpr))
        t_youden = float(thr[j])
        ok90 = np.where(tpr >= 0.90)[0]
        t_s90 = float(thr[ok90[0]]) if len(ok90) else None

        def at(t):
            pr = (pt >= t).astype(int)
            tp = int(((pr == 1) & (yt == 1)).sum()); fn = int(((pr == 0) & (yt == 1)).sum())
            tn = int(((pr == 0) & (yt == 0)).sum()); fp = int(((pr == 1) & (yt == 0)).sum())
            return {"threshold": round(t, 4), "sensitivity": round(tp / (tp + fn), 4), "sensitivity_wilson95": wilson(tp, tp + fn),
                    "specificity": round(tn / (tn + fp), 4), "specificity_wilson95": wilson(tn, tn + fp),
                    "tp": tp, "fn": fn, "tn": tn, "fp": fp}
        out["thresholds"] = {"rule": "chosen on the validation split only, then applied once to test",
                             "default_0.5": at(0.5), "youden_on_val": at(t_youden),
                             "sens>=0.90_on_val": at(t_s90) if t_s90 is not None else None}
        # per source and shortcut checks (TB)
        if cfg["dataset"] == "cxr_tb":
            srcmap = {hashlib.sha256(g.encode()).hexdigest()[:12]: g.split("/")[0] for g in sub.group}
            src = np.array([srcmap[g] for g in cache["group_hash"][te]])
            out["per_source"] = {}
            for s in sorted(set(src)):
                m = src == s
                r = classification_report(yt[m], prob[m], classes, n_boot=0) if len(set(yt[m])) > 1 else {}
                out["per_source"][s] = {"n": int(m.sum()), "tb_prevalence": float(yt[m].mean()), "accuracy": r.get("accuracy"),
                                        "auroc": r.get("auroc"),
                                        "tb_sensitivity": r.get("per_class", {}).get("tuberculosis", {}).get("recall_sensitivity"),
                                        "specificity": r.get("per_class", {}).get("normal", {}).get("recall_sensitivity"),
                                        "mean_tb_prob_in_normals": float(pt[m & (yt == 0)].mean()) if (m & (yt == 0)).any() else None}
            out["source_mix_all_splits"] = {s: {sp_: int(((np.array([srcmap[g] for g in cache["group_hash"]]) == s) & (sp == sp_)).sum())
                                                for sp_ in ("train", "val", "test")} for s in ("montgomery", "shenzhen")}
            out["shortcut_check"] = lung_cam_check(sub, cache, te, feats, np.array(meta["fc_weight"]), prob)
        miss = np.where((yt == 1) & (pt < 0.5))[0]
        cases["missed_tb_test_rows"] = [{"test_row": int(i), "p_tb": round(float(pt[i]), 3)} for i in miss]
    # worst errors (local only)
    pred = prob.argmax(1)
    wrong = np.where(pred != y[te])[0]
    conf = prob[wrong, pred[wrong]]
    tid = sub[sub.split == "test"].path.map(lambda p: Path(p).name).values if "path" in sub else None
    cases["most_confident_errors"] = [{"file": str(tid[i]) if tid is not None else int(i), "true": classes[int(y[te][i])],
                                       "pred": classes[int(pred[i])], "p": round(float(c), 3)}
                                      for i, c in sorted(zip(wrong, conf), key=lambda t: -t[1])[:15]]
    out["error_summary"] = {"errors": int(len(wrong)), "of": int(te.sum()),
                            "most_common_confusions": sorted(({"true": classes[a], "pred": classes[b], "count": int(cm[a, b])}
                                                              for a in range(k) for b in range(k) if a != b and cm[a, b]),
                                                             key=lambda d: -d["count"])[:6]}
    return out


def lung_cam_check(sub, cache, te, feats, fc_w, prob):
    """Share of the predicted-class CAM inside the lung field (lung U-Net on the original image)."""
    lm = PROCESSED / "models" / "montgomery_unet_256"
    meta = json.loads((lm / "model_meta.json").read_text())
    sess = onnx_session(lm)
    rows = sub[sub.split == "test"]
    inside, area = [], []
    for j, (_, r) in enumerate(rows.iterrows()):
        a = resize_uint8(load_uint8(r.path, "L"), int(meta["input_size"]))
        x = to_tensor_array(a)[None]
        lg = sess.run(None, {sess.get_inputs()[0].name: x})[0][0, 0]
        lung = 1 / (1 + np.exp(-lg)) > meta.get("threshold", 0.5)
        lung = np.array(lung, dtype=np.float32)
        c = cam_maps(feats[j], fc_w, int(prob[j].argmax()))
        cz = ndimage.zoom(c, (lung.shape[0] / c.shape[0], lung.shape[1] / c.shape[1]), order=1)
        cz = np.maximum(cz, 0)
        if cz.sum() > 0:
            inside.append(float((cz * lung).sum() / cz.sum()))
            area.append(float(lung.mean()))
    inside, area = np.array(inside), np.array(area)
    return {"method": "predicted-class CAM (last ResNet block) vs lung field predicted by montgomery_unet_256 on the original image",
            "images": int(len(inside)), "mean_share_of_cam_inside_lungs": round(float(inside.mean()), 4),
            "median_share": round(float(np.median(inside)), 4), "mean_lung_area_fraction": round(float(area.mean()), 4),
            "images_with_<50%_cam_inside_lungs": int((inside < 0.5).sum()),
            "interpretation": "share well above the lung area fraction means the evidence sits mostly over the lungs; "
                              "it does not prove the model uses pathology rather than other cues"}


def hd95(p, g):
    if not p.any() or not g.any():
        return None
    bp = p ^ ndimage.binary_erosion(p)
    bg = g ^ ndimage.binary_erosion(g)
    dg = ndimage.distance_transform_edt(~bg)
    dp = ndimage.distance_transform_edt(~bp)
    d = np.concatenate([dg[bp], dp[bg]])
    return float(np.percentile(d, 95))


def audit_segmenter(name, cfg, cache, sub, meta, stored, local, cases):
    X, M, sp = cache["X"], cache["M"], cache["split"]
    te = sp == "test"
    sess = onnx_session(local)
    (lg,) = run_onnx(sess, X[te])[:1]
    pr = 1 / (1 + np.exp(-lg[:, 0])) > meta.get("threshold", 0.5)
    rep = segmentation_report(pr, M[te])
    out = {"recomputed_vs_stored": compare(stored, rep, ["dice.mean", "dice.median", "dice.p10", "iou.mean",
                                                         "sensitivity.mean", "specificity.mean", "pooled_dice"])}
    model = UNet(in_ch=3)
    model.load_state_dict(torch.load(local / "model.pt", map_location="cpu"))
    model.eval()
    with torch.no_grad():
        tl = torch.cat([model(torch.from_numpy(to_input(X[te][i:i + 8]))) for i in range(0, int(te.sum()), 8)]).numpy()
    out["torch_vs_onnx_all_test"] = {"images": int(te.sum()), "max_abs_logit_diff": float(np.abs(tl - lg).max()),
                                     "mask_pixel_disagreement": float(((1 / (1 + np.exp(-tl[:, 0])) > meta.get("threshold", 0.5)) != pr).mean())}
    p = pr.reshape(len(pr), -1); g = M[te].reshape(len(pr), -1)
    tp = (p & g).sum(1); fp = (p & ~g).sum(1); fn = (~p & g).sum(1)
    dice = 2 * tp / np.maximum(2 * tp + fp + fn, 1)
    h = [hd95(pr[i], M[te][i]) for i in range(len(pr))]
    hv = np.array([v for v in h if v is not None])
    fg = M[te].reshape(len(pr), -1).mean(1)
    out["per_image"] = {"dice_min": round(float(dice.min()), 4), "dice_p5": round(float(np.percentile(dice, 5)), 4),
                        "dice_<0.80_count": int((dice < 0.80).sum()), "dice_<0.50_count": int((dice < 0.50).sum()),
                        "hd95_px_median": round(float(np.median(hv)), 2), "hd95_px_p90": round(float(np.percentile(hv, 90)), 2),
                        "image_size_px": int(cfg["size"]), "empty_predictions": int((~pr.reshape(len(pr), -1).any(1)).sum()),
                        "foreground_fraction_mean": round(float(fg.mean()), 4)}
    out["note_specificity"] = ("pixel specificity is dominated by the large background and is high for almost any mask; "
                               "Dice, IoU and HD95 are the informative measures")
    names = sub[sub.split == "test"].path.map(lambda q: Path(q).name).values
    order = np.argsort(dice)[:10]
    cases["worst_dice"] = [{"file": str(names[i]), "dice": round(float(dice[i]), 4), "hd95_px": h[i],
                            "gt_area": round(float(fg[i]), 4), "pred_area": round(float(p[i].mean()), 4)} for i in order]
    return out


def main(names):
    AUDIT_LOCAL.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name in names:
        cfg = MODELS[name]
        t0 = time.time()
        local = PROCESSED / "models" / name
        doc = MODELS_DOC / name
        meta = json.loads((local / "model_meta.json").read_text())
        stored = json.loads((doc / "metrics.json").read_text())
        cache_path = PROCESSED / cfg["dataset"] / f"cache_{cfg['size']}_{cfg['mode']}.npz"
        cache = dict(np.load(cache_path))
        sub, qc = rebuild_split(cfg["dataset"], cfg["mode"])
        cases = {}
        res = {"model": name, "audited": time.strftime("%Y-%m-%d %H:%M"),
               "provenance": {"model.onnx_sha256": sha(local / "model.onnx"), "model.pt_sha256": sha(local / "model.pt"),
                              "cache": cache_path.name, "cache_sha256": sha(cache_path),
                              "metrics_json_selected_epoch": stored.get("selected_epoch"),
                              "selection_metric": stored.get("selection_metric", "val Dice")},
               "split_integrity": split_checks(cache, sub),
               "qc_rebuilt": {k: qc.get(k) for k in ("images_indexed", "images_decoded_ok", "exact_duplicate_files_count",
                                                     "near_duplicate_pixel_hash_count", "groups_count")}}
        if cfg["task"] == "cls":
            res.update(audit_classifier(name, cfg, cache, sub, meta, stored, local, cases))
        else:
            res.update(audit_segmenter(name, cfg, cache, sub, meta, stored, local, cases))
        res["seconds"] = round(time.time() - t0, 1)
        (doc / "audit.json").write_text(json.dumps(res, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
        (AUDIT_LOCAL / f"{name}_cases.json").write_text(json.dumps(cases, indent=2))
        sub[["path", "group", "split"]].assign(file=sub.path.map(lambda q: Path(q).name)).drop(columns="path") \
            .to_csv(AUDIT_LOCAL / f"{cfg['dataset']}_split_manifest.csv", index=False)
        rv = res["recomputed_vs_stored"]
        summary[name] = {"metrics_reproduced": all(v["match"] for v in rv.values()),
                         "split_reproduced": res["split_integrity"]["split_reproduced_exactly"],
                         "groups_shared": res["split_integrity"]["groups_shared"],
                         "identical_inputs_shared": res["split_integrity"]["identical_model_inputs_shared"],
                         "torch_vs_onnx": res["torch_vs_onnx_all_test"], "seconds": res["seconds"]}
        print(name, json.dumps(summary[name]), flush=True)
    (MODELS_DOC / "audit_summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:] or list(MODELS))
