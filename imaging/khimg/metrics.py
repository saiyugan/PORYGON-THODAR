"""Evaluation metrics (classification and segmentation), with bootstrap CIs."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score, roc_auc_score)


def classification_report(y: np.ndarray, prob: np.ndarray, class_names: list[str], n_boot: int = 1000,
                          seed: int = 2026) -> dict:
    y = np.asarray(y, int)
    prob = np.asarray(prob, float)
    pred = prob.argmax(1)
    k = len(class_names)
    cm = confusion_matrix(y, pred, labels=list(range(k)))
    per = {}
    for i, name in enumerate(class_names):
        tp = cm[i, i]
        fn = cm[i].sum() - tp
        fp = cm[:, i].sum() - tp
        tn = cm.sum() - tp - fn - fp
        yi = (y == i).astype(int)
        per[name] = {
            "support": int(cm[i].sum()),
            "precision": float(tp / (tp + fp)) if tp + fp else None,
            "recall_sensitivity": float(tp / (tp + fn)) if tp + fn else None,
            "specificity": float(tn / (tn + fp)) if tn + fp else None,
            "f1": float(2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else None,
            "auroc_ovr": float(roc_auc_score(yi, prob[:, i])) if 0 < yi.sum() < len(yi) else None,
            "auprc_ovr": float(average_precision_score(yi, prob[:, i])) if yi.sum() else None,
        }
    out = {"n": int(len(y)), "accuracy": float((pred == y).mean()),
           "macro_f1": float(f1_score(y, pred, average="macro", labels=list(range(k)), zero_division=0)),
           "balanced_accuracy": float(np.mean([v["recall_sensitivity"] for v in per.values()
                                               if v["recall_sensitivity"] is not None])),
           "per_class": per, "confusion_matrix": cm.tolist(), "confusion_matrix_labels": class_names}
    if k == 2:
        out["auroc"] = per[class_names[1]]["auroc_ovr"]
        out["auprc"] = per[class_names[1]]["auprc_ovr"]
    else:
        try:
            out["auroc_macro_ovr"] = float(roc_auc_score(y, prob, multi_class="ovr", average="macro",
                                                         labels=list(range(k))))
        except ValueError:
            out["auroc_macro_ovr"] = None
    out["calibration"] = calibration(y, prob)
    # bootstrap (image-level resampling of the held-out test set)
    rng = np.random.default_rng(seed)
    accs, f1s, aucs = [], [], []
    for _ in range(n_boot):
        ix = rng.integers(0, len(y), len(y))
        yb, pb = y[ix], prob[ix]
        accs.append((pb.argmax(1) == yb).mean())
        f1s.append(f1_score(yb, pb.argmax(1), average="macro", labels=list(range(k)), zero_division=0))
        try:
            aucs.append(roc_auc_score(yb, pb[:, 1]) if k == 2 else
                        roc_auc_score(yb, pb, multi_class="ovr", average="macro", labels=list(range(k))))
        except ValueError:
            pass
    ci = lambda a: [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))] if len(a) else None  # noqa: E731
    out["ci95_bootstrap"] = {"accuracy": ci(accs), "macro_f1": ci(f1s), "auroc": ci(aucs), "resamples": n_boot}
    return out


def calibration(y: np.ndarray, prob: np.ndarray, bins: int = 10) -> dict:
    conf = prob.max(1)
    correct = (prob.argmax(1) == y).astype(float)
    edges = np.linspace(0, 1, bins + 1)
    ece, table = 0.0, []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            gap = abs(correct[m].mean() - conf[m].mean())
            ece += m.mean() * gap
            table.append({"bin": [float(lo), float(hi)], "count": int(m.sum()),
                          "mean_confidence": float(conf[m].mean()), "accuracy": float(correct[m].mean())})
    return {"expected_calibration_error": float(ece), "bins": table}


def segmentation_report(pred: np.ndarray, gt: np.ndarray) -> dict:
    """pred, gt: N x H x W boolean."""
    p = pred.reshape(len(pred), -1).astype(bool)
    g = gt.reshape(len(gt), -1).astype(bool)
    tp = (p & g).sum(1)
    fp = (p & ~g).sum(1)
    fn = (~p & g).sum(1)
    tn = (~p & ~g).sum(1)
    dice = np.where(2 * tp + fp + fn > 0, 2 * tp / np.maximum(2 * tp + fp + fn, 1), 1.0)
    iou = np.where(tp + fp + fn > 0, tp / np.maximum(tp + fp + fn, 1), 1.0)
    sens = tp / np.maximum(tp + fn, 1)
    spec = tn / np.maximum(tn + fp, 1)
    T = lambda a: {"mean": float(a.mean()), "median": float(np.median(a)), "p10": float(np.percentile(a, 10))}  # noqa: E731
    return {"n": int(len(p)), "dice": T(dice), "iou": T(iou), "sensitivity": T(sens), "specificity": T(spec),
            "pooled_dice": float(2 * tp.sum() / max(2 * tp.sum() + fp.sum() + fn.sum(), 1))}
