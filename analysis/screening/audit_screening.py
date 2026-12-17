"""Independent audit of the two physiological screening baselines (no new modelling choices).

Arrhythmia (MIT-BIH, AAMI classes, de Chazal DS1/DS2):
  - DS1/DS2 lists compared with the published inter-patient split; record overlap;
    subject overlap (MIT-BIH records 201 and 202 come from the same subject)
  - feature list checked for label-derived columns
  - SAVED model re-run on DS2 -> metrics recomputed and compared with the stored file
  - per-class sensitivity / PPV with Wilson CIs, per-record sensitivity for S and V
Apnea (Apnea-ECG, per-minute A/N, 5-fold GroupKFold by record):
  - label mapping and counts, fold-level record disjointness
  - the out-of-fold run is repeated (deterministic) and compared with the stored file
  - false negatives by record, per-record apnea-burden agreement
  - ablation: same pipeline without the spectral features (the earlier 0.738 baseline)
Output: analysis/screening/results/{arrhythmia,apnea}_audit.json (aggregate; record numbers
are public MIT-BIH / Apnea-ECG record names, no patient identifiers).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, roc_auc_score
from sklearn.model_selection import GroupKFold

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import train_screening as TS  # noqa: E402

RES = HERE / "results"
PROC = TS.PROC
PUBLISHED_DS1 = {"101", "106", "108", "109", "112", "114", "115", "116", "118", "119", "122", "124", "201", "203", "205",
                 "207", "208", "209", "215", "220", "223", "230"}
PUBLISHED_DS2 = {"100", "103", "105", "111", "113", "117", "121", "123", "200", "202", "210", "212", "213", "214", "219",
                 "221", "222", "228", "231", "232", "233", "234"}
SAME_SUBJECT = [("201", "202")]  # MIT-BIH directory: records 201 and 202 are from the same male subject


def wilson(k, n, z=1.96):
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(float(c - h), 4), round(float(c + h), 4)]


def arrhythmia_audit():
    stored = json.loads((RES / "arrhythmia_metrics.json").read_text())
    bt = pd.read_parquet(PROC / "feature_tables" / "mitbih_arrhythmia_full_beats.parquet")
    cols = list(bt.columns)
    bt = bt[bt.symbol.isin(TS.AAMI)].copy()
    bt["cls"] = bt.symbol.map(TS.AAMI)
    bt = bt.dropna(subset=["pre_rr_s", "post_rr_s", "local_rr_s"])
    bt["pre_ratio"] = bt.pre_rr_s / bt.local_rr_s
    bt["post_ratio"] = bt.post_rr_s / bt.local_rr_s
    bt["pre_post"] = bt.pre_rr_s / bt.post_rr_s
    saved = joblib.load(PROC / "models" / "screening_arrhythmia_hgb.joblib")
    feats = saved["features"]
    suspicious = [f for f in feats if any(s in f.lower() for s in ("symbol", "cls", "label", "aami", "record", "sample"))]
    te = bt[bt.record.isin(TS.DS2)]
    tr = bt[bt.record.isin(TS.DS1)]
    pred = saved["model"].predict(te[feats])
    classes = ["N", "S", "V", "F", "Q"]
    cm = confusion_matrix(te.cls, pred, labels=classes)
    per = {}
    for i, c in enumerate(classes):
        tp = int(cm[i, i]); n = int(cm[i].sum()); pp = int(cm[:, i].sum())
        per[c] = {"support": n, "sensitivity": round(tp / n, 4) if n else None, "sensitivity_wilson95": wilson(tp, n),
                  "ppv": round(tp / pp, 4) if pp else None, "ppv_wilson95": wilson(tp, pp)}
    per_record = {}
    for r, g in te.groupby("record"):
        p = saved["model"].predict(g[feats])
        per_record[r] = {c: {"n": int((g.cls == c).sum()), "detected": int(((g.cls == c) & (p == c)).sum())}
                         for c in ("S", "V") if (g.cls == c).sum()}
    out = {
        "ds1_matches_published": set(TS.DS1) == PUBLISHED_DS1, "ds2_matches_published": set(TS.DS2) == PUBLISHED_DS2,
        "record_overlap": sorted(set(TS.DS1) & set(TS.DS2)),
        "subject_overlap_note": "records 201 (DS1) and 202 (DS2) are from the same subject (MIT-BIH directory); "
                                "a known property of the standard de Chazal split, kept for comparability",
        "excluded_paced_records_absent": not bool(set(bt.record) & {"102", "104", "107", "217"}),
        "feature_columns": feats, "feature_names_suspicious_for_label_leak": suspicious,
        "beat_table_columns": cols,
        "aami_mapping": TS.AAMI,
        "evaluation_unit": "beat (all annotated beats of the 22 DS2 records); no record-level aggregation",
        "model_selection": "fixed hyper-parameters; sklearn HistGradientBoosting internal early stopping uses a random 10 % of DS1 "
                           "training beats ('auto' when > 10,000 samples); DS2 is used only for the final evaluation",
        "recomputed_accuracy": round(float((pred == te.cls.values).mean()), 6), "stored_accuracy": stored["accuracy"],
        "recomputed_macro_f1": round(float(f1_score(te.cls, pred, labels=classes, average="macro", zero_division=0)), 6),
        "stored_macro_f1": stored["macro_f1"],
        "confusion_matrix_matches_stored": cm.tolist() == stored["confusion_matrix"],
        "confusion_matrix_rows_true_cols_pred": {"labels": classes, "matrix": cm.tolist()},
        "per_class": per, "per_record_S_V_detection": per_record,
        "train_beats": int(len(tr)), "test_beats": int(len(te)),
        "class_imbalance_test": {c: int((te.cls == c).sum()) for c in classes},
    }
    m = te.record != "202"
    p2 = saved["model"].predict(te[m][feats])
    out["sensitivity_analysis_without_record_202"] = {
        "reason": "202 shares its subject with DS1 record 201",
        "accuracy": round(float((p2 == te[m].cls.values).mean()), 4),
        "macro_f1": round(float(f1_score(te[m].cls, p2, labels=classes, average="macro", zero_division=0)), 4)}
    out["metrics_reproduced"] = (abs(out["recomputed_accuracy"] - stored["accuracy"]) < 1e-6 and
                                 abs(out["recomputed_macro_f1"] - stored["macro_f1"]) < 1e-6 and out["confusion_matrix_matches_stored"])
    return out


def apnea_cv(t, feats, y, groups):
    probs = np.zeros(len(t))
    fold_rec = []
    for tr, te in GroupKFold(n_splits=5).split(t, y, groups):
        fold_rec.append((set(groups[tr]), set(groups[te])))
        clf = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, random_state=2026)
        clf.fit(t.iloc[tr][feats], y[tr])
        probs[te] = clf.predict_proba(t.iloc[te][feats])[:, 1]
    return probs, fold_rec


def apnea_cv_folds_raw(t, y):
    """Folds of the ORIGINAL run (grouping by record name only) - to show whether c05/c06 were split."""
    g = t.record.values
    return [(set(g[tr]), set(g[te])) for tr, te in GroupKFold(n_splits=5).split(t, y, g)]


def apnea_audit():
    stored = json.loads((RES / "apnea_metrics.json").read_text())
    t = pd.read_parquet(PROC / "feature_tables" / "apnea_ecg_full_minutes.parquet")
    raw_labels = t.label.value_counts().to_dict()
    t = t.dropna(subset=["rr_mean_s"])
    feats = ["rr_mean_s", "rr_sd_s", "rr_rmssd_s", "pnn50", "rr_p90_p10_s", "rr_min_s", "rr_max_s", "beats",
             "p_cvhr", "p_lf", "p_hf", "cvhr_frac", "lf_hf"]
    y = (t.label == "A").astype(int).values
    groups = t.record.replace(TS.SAME_RECORDING).values
    leak_old = [i for i, (a, b) in enumerate(apnea_cv_folds_raw(t, y)) if ("c05" in a and "c06" in b) or ("c06" in a and "c05" in b)]
    probs, fold_rec = apnea_cv(t, feats, y, groups)
    pred = (probs >= 0.5).astype(int)
    tp = int(((pred == 1) & (y == 1)).sum()); tn = int(((pred == 0) & (y == 0)).sum())
    fp = int(((pred == 1) & (y == 0)).sum()); fn = int(((pred == 0) & (y == 1)).sum())
    auroc = float(roc_auc_score(y, probs))
    # operating points (descriptive only; the reported threshold stays 0.5, fixed before evaluation)
    ops = []
    for th in (0.3, 0.4, 0.5, 0.6):
        p = probs >= th
        ops.append({"threshold": th, "sensitivity": round(float((p & (y == 1)).sum() / y.sum()), 4),
                    "specificity": round(float((~p & (y == 0)).sum() / (y == 0).sum()), 4)})
    rec = pd.DataFrame({"record": groups, "y": y, "p": probs, "pred": pred})
    by = rec.groupby("record").agg(minutes=("y", "size"), true_apnea_frac=("y", "mean"), pred_apnea_frac=("pred", "mean"),
                                   fn=("y", lambda s: int(((s == 1) & (rec.loc[s.index, "pred"] == 0)).sum())))
    top_fn = by.sort_values("fn", ascending=False).head(6)
    # ablation without spectral features (the earlier baseline)
    base_feats = feats[:8]
    pb, _ = apnea_cv(t, base_feats, y, groups)
    out = {
        "label_mapping": "A = apnea minute (1), N = normal minute (0); labels from the .apn annotation files",
        "raw_label_counts": {str(k): int(v) for k, v in raw_labels.items()},
        "minutes_used": int(len(t)), "records": int(len(set(groups))),
        "folds_record_disjoint": all(not (a & b) for a, b in fold_rec),
        "test_records_per_fold": [len(b) for _, b in fold_rec],
        "windowing": "one row per labelled minute; RR statistics over a 3-minute context and band powers over a 5-minute window "
                     "centred on the minute, both inside the same record",
        "recomputed": {"auroc": round(auroc, 6), "sensitivity": round(tp / (tp + fn), 6), "specificity": round(tn / (tn + fp), 6),
                       "f1": round(2 * tp / (2 * tp + fp + fn), 6), "auprc": round(float(average_precision_score(y, probs)), 6),
                       "confusion_matrix_[[tn,fp],[fn,tp]]": [[tn, fp], [fn, tp]]},
        "stored": {k: stored[k] for k in ("auroc", "sensitivity", "specificity", "f1", "auprc")},
        "threshold_policy": "0.5 fixed in advance; not tuned on any held-out fold",
        "operating_points_descriptive": ops,
        "false_negatives": {"total": fn, "share_of_apnea_minutes_missed": round(fn / (tp + fn), 4),
                            "records_with_most_missed_minutes": {r: {"missed": int(v.fn), "minutes": int(v.minutes),
                                                                     "true_apnea_frac": round(float(v.true_apnea_frac), 3)}
                                                                 for r, v in top_fn.iterrows()}},
        "record_level_apnea_burden_correlation": round(float(np.corrcoef(by.true_apnea_frac, by.pred_apnea_frac)[0, 1]), 4),
        "ablation_without_spectral_features_auroc": round(float(roc_auc_score(y, pb)), 4),
        "same_recording_defect": {"records": ["c05", "c06"], "source": "PhysioNet Apnea-ECG page: c05 and c06 come from the same original recording",
                                  "split_across_train_test_in_original_run_folds": leak_old,
                                  "fix": "grouped as one recording (train_screening.SAME_RECORDING); metrics re-run"},
    }
    out["metrics_reproduced"] = all(abs(out["recomputed"][k] - stored[k]) < 1e-6 for k in ("auroc", "sensitivity", "specificity", "f1"))
    return out


if __name__ == "__main__":
    a = arrhythmia_audit()
    (RES / "arrhythmia_audit.json").write_text(json.dumps(a, indent=2))
    print("arrhythmia", json.dumps({k: a[k] for k in ("metrics_reproduced", "ds1_matches_published", "ds2_matches_published",
                                                       "record_overlap", "feature_names_suspicious_for_label_leak")}))
    b = apnea_audit()
    (RES / "apnea_audit.json").write_text(json.dumps(b, indent=2))
    print("apnea", json.dumps({k: b[k] for k in ("metrics_reproduced", "folds_record_disjoint", "ablation_without_spectral_features_auroc",
                                                  "record_level_apnea_burden_correlation")}))
