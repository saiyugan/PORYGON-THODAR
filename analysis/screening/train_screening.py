"""Practice screening baselines on processed ECG features (laptop only).

    venv\\Scripts\\python.exe analysis\\screening\\train_screening.py

1. Arrhythmia (MIT-BIH, 48 records): beat classes grouped into the AAMI EC57
   classes N, S, V, F, Q. INTER-PATIENT split of de Chazal et al. (2004):
   DS1 (22 records) for training, DS2 (22 different records) for testing;
   the four paced records are excluded, as in that protocol. No beat from a
   test record is ever seen in training. Features: pre-RR, post-RR, local
   mean RR, their ratios, 25-sample QRS morphology (from reference R peaks).
2. Sleep apnea (Apnea-ECG, labelled a/b/c records): per-minute A/N labels.
   Record-level split (GroupKFold by record, 5 folds) - every minute of a
   record is either all-train or all-test. Features: RR-interval statistics
   from DETECTED R peaks around each minute.

Outputs: analysis/screening/results/{arrhythmia,apnea}_metrics.json (aggregate,
no ids) and ~/khacks-data/processed/models/screening_*.joblib (local).
Not a medical device; practice baselines only.
"""
from __future__ import annotations

import json
import platform
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score, roc_auc_score)
from sklearn.model_selection import GroupKFold

PROC = Path.home() / "khacks-data" / "processed"
OUT = Path(__file__).resolve().parent / "results"
AAMI = {**{s: "N" for s in "NLRej"}, **{s: "S" for s in "AaJS"}, **{s: "V" for s in "VE"}, "F": "F", **{s: "Q" for s in "/fQ"}}
DS1 = ["101", "106", "108", "109", "112", "114", "115", "116", "118", "119", "122", "124", "201", "203", "205", "207",
       "208", "209", "215", "220", "223", "230"]
DS2 = ["100", "103", "105", "111", "113", "117", "121", "123", "200", "202", "210", "212", "213", "214", "219", "221",
       "222", "228", "231", "232", "233", "234"]


SAME_RECORDING = {"c06": "c05"}  # Apnea-ECG: c05 and c06 are the same original recording


def per_class(y, pred, classes):
    cm = confusion_matrix(y, pred, labels=classes)
    out = {}
    for i, c in enumerate(classes):
        tp = cm[i, i]; fn = cm[i].sum() - tp; fp = cm[:, i].sum() - tp; tn = cm.sum() - tp - fn - fp
        out[c] = {"support": int(cm[i].sum()), "sensitivity": float(tp / (tp + fn)) if tp + fn else None,
                  "positive_predictivity": float(tp / (tp + fp)) if tp + fp else None,
                  "specificity": float(tn / (tn + fp)) if tn + fp else None,
                  "f1": float(2 * tp / (2 * tp + fp + fn)) if 2 * tp + fp + fn else None}
    return cm, out


def arrhythmia() -> dict:
    bt = pd.read_parquet(PROC / "feature_tables" / "mitbih_arrhythmia_full_beats.parquet")
    bt = bt[bt.symbol.isin(AAMI)].copy()
    bt["cls"] = bt.symbol.map(AAMI)
    bt = bt.dropna(subset=["pre_rr_s", "post_rr_s", "local_rr_s"])
    bt["pre_ratio"] = bt.pre_rr_s / bt.local_rr_s
    bt["post_ratio"] = bt.post_rr_s / bt.local_rr_s
    bt["pre_post"] = bt.pre_rr_s / bt.post_rr_s
    feats = ["pre_rr_s", "post_rr_s", "local_rr_s", "pre_ratio", "post_ratio", "pre_post"] + [c for c in bt if c.startswith("m")]
    tr, te = bt[bt.record.isin(DS1)], bt[bt.record.isin(DS2)]
    classes = ["N", "S", "V", "F", "Q"]
    counts = tr.cls.value_counts()
    w = tr.cls.map(lambda c: len(tr) / (len(counts) * counts[c]))
    clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, random_state=2026)
    t0 = time.time()
    clf.fit(tr[feats], tr.cls, sample_weight=w)
    pred = clf.predict(te[feats])
    prob = clf.predict_proba(te[feats])
    cm, pc = per_class(te.cls.values, pred, classes)
    aurocs = {}
    for i, c in enumerate(clf.classes_):
        yi = (te.cls.values == c).astype(int)
        if 0 < yi.sum() < len(yi):
            aurocs[c] = float(roc_auc_score(yi, prob[:, i]))
    joblib.dump({"model": clf, "features": feats}, PROC / "models" / "screening_arrhythmia_hgb.joblib")
    return {
        "task": "MIT-BIH beat classification into AAMI classes (N, S, V, F, Q)",
        "split": "inter-patient de Chazal DS1 (train, 22 records) / DS2 (test, 22 records); paced records 102, 104, 107, 217 excluded",
        "train_beats": int(len(tr)), "test_beats": int(len(te)),
        "train_class_counts": {k: int(v) for k, v in counts.items()},
        "test_class_counts": {k: int(v) for k, v in te.cls.value_counts().items()},
        "accuracy": float((pred == te.cls.values).mean()),
        "macro_f1": float(f1_score(te.cls, pred, labels=classes, average="macro", zero_division=0)),
        "per_class": pc, "auroc_one_vs_rest": aurocs,
        "confusion_matrix": cm.tolist(), "confusion_matrix_labels": classes,
        "model": "sklearn HistGradientBoostingClassifier (300 iterations, lr 0.08), class-balanced sample weights",
        "features": "pre/post/local RR and ratios + 25-sample QRS morphology from reference R peaks (MLII)",
        "fit_seconds": round(time.time() - t0, 1),
        "limitations": "Reference R-peak positions are used (detector-derived positions would lower performance); "
                       "S-class detection across patients is known to be hard; single public database; not validated for clinical use.",
    }


def apnea() -> dict:
    t = pd.read_parquet(PROC / "feature_tables" / "apnea_ecg_full_minutes.parquet")
    t = t.dropna(subset=["rr_mean_s"])  # spectral features may be NaN at record edges (handled natively by the model)
    feats = ["rr_mean_s", "rr_sd_s", "rr_rmssd_s", "pnn50", "rr_p90_p10_s", "rr_min_s", "rr_max_s", "beats",
             "p_cvhr", "p_lf", "p_hf", "cvhr_frac", "lf_hf"]
    y = (t.label == "A").astype(int).values
    # c05 and c06 come from the same original recording (PhysioNet Apnea-ECG notes, 2013):
    # they must be in the same fold, otherwise the same night is in training and test
    groups = t.record.replace(SAME_RECORDING).values
    gkf = GroupKFold(n_splits=5)
    probs = np.zeros(len(t))
    folds = []
    for k, (tr, te) in enumerate(gkf.split(t, y, groups)):
        clf = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, random_state=2026)
        clf.fit(t.iloc[tr][feats], y[tr])
        probs[te] = clf.predict_proba(t.iloc[te][feats])[:, 1]
        folds.append({"fold": k + 1, "test_records": int(len(set(groups[te]))), "test_minutes": int(len(te)),
                      "auroc": float(roc_auc_score(y[te], probs[te])) if 0 < y[te].sum() < len(te) else None})
    pred = (probs >= 0.5).astype(int)
    tp = int(((pred == 1) & (y == 1)).sum()); tn = int(((pred == 0) & (y == 0)).sum())
    fp = int(((pred == 1) & (y == 0)).sum()); fn = int(((pred == 0) & (y == 1)).sum())
    final = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, random_state=2026).fit(t[feats], y)
    joblib.dump({"model": final, "features": feats}, PROC / "models" / "screening_apnea_hgb.joblib")
    return {
        "task": "Apnea-ECG per-minute apnea (A) vs normal (N) from ECG RR intervals",
        "split": "5-fold GroupKFold by recording (out-of-fold predictions; no recording in both train and test; c05/c06, "
                 "which are the same original recording, are kept in one group)",
        "records": int(t.record.nunique()), "independent_recordings": int(len(set(groups))), "minutes": int(len(t)), "apnea_minutes": int(y.sum()),
        "sensitivity": tp / (tp + fn), "specificity": tn / (tn + fp), "accuracy": (tp + tn) / len(y),
        "f1": 2 * tp / (2 * tp + fp + fn), "auroc": float(roc_auc_score(y, probs)), "auprc": float(average_precision_score(y, probs)),
        "confusion_matrix": [[tn, fp], [fn, tp]], "confusion_matrix_labels": ["N", "A"], "threshold": 0.5, "folds": folds,
        "model": "sklearn HistGradientBoostingClassifier (200 iterations, lr 0.06)",
        "features": "RR mean, SD, RMSSD, pNN50, P90-P10, min, max, beat count (3-minute context) + RR-tachogram band powers "
                    "0.01-0.05 Hz (cyclic variation of heart rate), 0.05-0.15 Hz, 0.15-0.40 Hz and ratios (5-minute window), detected R peaks",
        "limitations": "Per-minute labels only; minutes of the same record are correlated; no SpO2 used; single public database (35 records); "
                       "not validated for clinical use. AHI-level (per-record) screening is not evaluated here.",
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (PROC / "models").mkdir(parents=True, exist_ok=True)
    meta = {"generated": time.strftime("%Y-%m-%d %H:%M"), "python": platform.python_version(), "sklearn": sklearn.__version__, "seed": 2026}
    for name, fn in (("arrhythmia", arrhythmia), ("apnea", apnea)):
        r = fn()
        r.update(meta)
        (OUT / f"{name}_metrics.json").write_text(json.dumps(r, indent=2))
        print(name, json.dumps({k: r[k] for k in r if k in ("accuracy", "macro_f1", "auroc", "sensitivity", "specificity", "f1")}))


if __name__ == "__main__":
    main()
