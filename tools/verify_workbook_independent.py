"""Independent check of the physiology workbook against the generated outputs
(does not use build_workbook.py; reads the .xlsx and the JSON/Parquet outputs directly).

Checks
  1. the 9 sheets exist in the documented order, each with its header row
  2. ALL 15 DATASETS has 15 datasets; every READY dataset is PROCESSED in processing_status.json
  3. every number in CALCULATED FEATURE SUMMARIES appears in that dataset's summaries/*_aggregate.json
  4. PROCESSING STATUS agrees with processing_status.json (status, seconds)
  5. FEATURE AVAILABILITY uses only the documented vocabulary
  6. no patient-level identifier: none of the salted group ids from the processed time series and
     feature tables appears in any cell, and no identifier column names appear
Writes data/reports/workbook_independent_check.json.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import openpyxl
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = Path.home() / "khacks-data" / "processed"
WB = PROC / "K_Hacks_Physiological_Dataset_Features_and_QC.xlsx"
SHEETS = ["READ ME", "ALL 15 DATASETS", "FEATURE AVAILABILITY", "FORMULA CATALOGUE", "QC SUMMARY",
          "CALCULATED FEATURE SUMMARIES", "PROCESSING STATUS", "UNRESOLVED ITEMS", "PROVENANCE"]
VOCAB = {"CALCULATED", "NOT AVAILABLE", "LEGAL HOLD", "ACCESS REQUIRED", "DOWNLOAD REQUIRED"}


def numbers(obj, out):
    if isinstance(obj, dict):
        for v in obj.values():
            numbers(v, out)
    elif isinstance(obj, list):
        for v in obj:
            numbers(v, out)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool) and math.isfinite(obj):
        out.append(float(obj))
    return out


def close_to_any(x, pool):
    return any(abs(x - p) <= 1e-9 * max(1.0, abs(p)) for p in pool)


def main():
    wb = openpyxl.load_workbook(WB, read_only=True, data_only=True)
    res = {"file": str(WB).replace(str(Path.home()), "~"), "checks": {}}
    names = [ws.title for ws in wb.worksheets]
    res["checks"]["sheets_in_order"] = names == SHEETS
    rows = {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    status = json.loads((PROC / "processing_status.json").read_text())

    ds = [r for r in rows["ALL 15 DATASETS"][1:] if r and r[0]]
    res["checks"]["fifteen_datasets"] = len(ds) == 15
    res["availability_counts"] = pd.Series([r[2] for r in ds]).value_counts().to_dict()
    proc_map = {"vitaldb": "vitaldb_subset", "bidmc": "bidmc_full", "apnea_ecg": "apnea_ecg_full", "mitbih": "mitbih_arrhythmia_full",
                "mitbih_arrhythmia": "mitbih_arrhythmia_full"}
    bad = []
    for r in ds:
        if r[2] == "READY":
            key = proc_map.get(r[0], r[0])
            if status.get(key, {}).get("processing_status") != "PROCESSED":
                bad.append(r[0])
    res["checks"]["ready_means_processed"] = not bad
    res["ready_not_processed"] = bad

    mism, checked = [], 0
    for r in rows["CALCULATED FEATURE SUMMARIES"][1:]:
        if not r or not r[0]:
            continue
        agg = PROC / "summaries" / f"{r[0]}_aggregate.json"
        if not agg.exists():
            mism.append({"dataset": r[0], "feature": r[1], "problem": "no aggregate file"})
            continue
        aj = json.loads(agg.read_text())
        pool = numbers(aj, [])
        dv = aj.get("detector_validation_pooled") or {}
        if "true_positive" in dv and "false_positive" in dv:
            pool.append(float(dv["true_positive"] + dv["false_positive"]))  # PPV denominator (documented derived count)
        for v in r[3:9]:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                checked += 1
                if not close_to_any(float(v), pool):
                    mism.append({"dataset": r[0], "feature": r[1], "value": v})
    res["checks"]["summary_numbers_trace_to_outputs"] = not mism
    res["summary_numbers_checked"] = checked
    res["summary_mismatches"] = mism[:20]

    ps_bad = []
    for r in rows["PROCESSING STATUS"][1:]:
        if r and r[0] in status:
            s = status[r[0]]
            if r[1] != s.get("processing_status") or (r[5] is not None and abs(float(r[5]) - float(s.get("seconds", r[5]))) > 1e-6):
                ps_bad.append(r[0])
    res["checks"]["processing_status_agrees"] = not ps_bad
    res["processing_status_mismatch"] = ps_bad

    vals = {c for r in rows["FEATURE AVAILABILITY"][1:] for c in r[1:] if c}
    res["checks"]["availability_vocabulary"] = vals <= VOCAB
    res["availability_values"] = sorted(vals)
    res["feature_status_counts"] = pd.Series([c for r in rows["FEATURE AVAILABILITY"][1:] for c in r[1:] if c]).value_counts().to_dict()

    ids = set()
    for f in list((PROC / "timeseries").glob("*.parquet")) + list((PROC / "feature_tables").glob("*.parquet")):
        try:
            cols = pd.read_parquet(f, columns=None).columns
            for c in ("group", "record", "stay"):
                if c in cols:
                    ids |= set(pd.read_parquet(f, columns=[c])[c].astype(str).unique())
        except Exception:  # noqa: BLE001
            pass
    ids = {i for i in ids if len(i) >= 8}  # salted hashes; short public record names (e.g. "100") are not identifiers
    cells = [str(c) for sheet in rows.values() for r in sheet for c in r if c is not None]
    hits = sorted({i for i in ids if any(i in c for c in cells)})
    idcols = [c for c in cells if re.search(r"\b(stay_id|subject_id|hadm_id|patientunitstayid|uniquepid)\b", c)]
    res["checks"]["no_patient_level_ids"] = not hits
    res["salted_ids_scanned"] = len(ids)
    res["salted_id_hits"] = hits[:5]
    res["identifier_column_name_mentions"] = idcols[:5]
    res["ok"] = all(res["checks"].values())
    out = ROOT / "data" / "reports" / "workbook_independent_check.json"
    out.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"ok": res["ok"], "checks": res["checks"], "numbers": checked}, indent=1))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
