"""Process every local physiological dataset into reusable feature files.

Runs on the team laptop (raw data never leaves it):

    venv\\Scripts\\python.exe analysis\\pipeline\\process_physio.py

Inputs : ~/khacks-data/raw/<dataset>/            (pilots and *_full sets)
Outputs: ~/khacks-data/processed/
           timeseries/<ds>.parquet         aligned wide table (LOCAL ONLY;
                                           grouping key is a salted hash)
           feature_tables/<ds>_derived.parquet  + derived parameters
           feature_tables/<ds>_group_summaries.parquet  per-stay/record stats
           feature_tables/<ds>_ecg_*.parquet    ECG beat/minute tables
           summaries/<ds>_aggregate.json   dataset-level distributions only
           qc/<ds>_unit_audit.json         unit checks, flags, conversions
           processing_status.json          one entry per dataset
           logs/process_physio.log

Rules: source values are kept in ``*_src`` columns; conversions are recorded;
implausible values are flagged and excluded from derived values (never
silently fixed); Challenge 2019 stays on LEGAL HOLD (no new exports).
Not a medical device; research and education only.
"""
from __future__ import annotations

import ast
import hashlib
import json
import logging
import platform
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[1] / "data" / "scripts"))
import features_v2 as fx  # noqa: E402
import ecg  # noqa: E402
from qc_aggregate import find_violations  # noqa: E402

RAW = Path.home() / "khacks-data" / "raw"
OUT = Path.home() / "khacks-data" / "processed"
PIPELINE_VERSION = "khacks-physio-pipeline/1.0 (2026-12-10)"
log = logging.getLogger("physio")


def pid(ds: str, x) -> str:
    """Salted one-way key: lets local files group rows per stay/record without
    carrying the original identifier."""
    return hashlib.sha256(f"khacks-2026:{ds}:{x}".encode()).hexdigest()[:12]


def ensure_dirs():
    for d in ("timeseries", "feature_tables", "summaries", "qc", "logs", "manifests", "models",
              "dataset_inventory"):
        (OUT / d).mkdir(parents=True, exist_ok=True)


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, default=lambda o: None if o is None else str(o)))


def save_parquet(df: pd.DataFrame, path: Path) -> str:
    df.to_parquet(path, index=False)
    return str(path)


def col(df: pd.DataFrame, name: str) -> pd.Series:
    """Numeric column, or an all-NaN column when the source lacks it."""
    if name in df:
        return pd.to_numeric(df[name], errors="coerce").astype(float)
    return pd.Series(np.nan, index=df.index, dtype=float)


def derive(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    if {"sbp", "dbp"} <= set(d):
        d["pulse_pressure"] = fx.pulse_pressure(d.sbp, d.dbp).values
        d["map_estimated"] = fx.estimated_map(d.sbp, d.dbp).values
        if "hr" in d:
            d["msi_estimated_map"] = fx.msi_estimated(d.hr, d.sbp, d.dbp).values
    if {"hr", "sbp"} <= set(d):
        d["shock_index"] = fx.shock_index(d.hr, d.sbp).values
    if {"hr", "map_measured"} <= set(d):
        d["msi_measured_map"] = fx.msi_measured(d.hr, d.map_measured).values
    if {"spo2", "fio2_frac", "rr"} <= set(d):
        d["rox_index"] = fx.rox_index(d.spo2, d.fio2_frac, d.rr).values
    return d


VARS = ["hr", "spo2", "rr", "temp_c", "sbp", "dbp", "map_measured", "fio2_frac"]
DERIVED = ["pulse_pressure", "map_estimated", "shock_index", "msi_measured_map", "msi_estimated_map", "rox_index"]


def group_summaries(d: pd.DataFrame, ds: str, expected: dict) -> pd.DataFrame:
    rows = []
    for g, sub in d.groupby("group"):
        for v in [c for c in VARS + DERIVED if c in sub]:
            s = fx.summarise(sub.t_s.values, sub[v].values, expected.get(v))
            if s.n:
                rows.append({"dataset": ds, "group": g, "variable": v, **fx.summary_dict(s),
                             "formula_version": fx.FORMULA_VERSION})
    return pd.DataFrame(rows)


def aggregate(d: pd.DataFrame, gs: pd.DataFrame, ds: str, extra: dict | None = None) -> dict:
    agg = {"dataset_id": ds, "pipeline_version": PIPELINE_VERSION, "formula_version": fx.FORMULA_VERSION,
           "groups_count": int(d.group.nunique()), "rows_count": int(len(d)), "variables": {}, "derived": {}}
    for v in VARS:
        if v in d:
            agg["variables"][v] = {"all_observations": fx.aggregate_distribution(d[v]),
                                   "missing_fraction": float(d[v].isna().mean())}
    for v in DERIVED:
        if v in d:
            per_group = gs[gs.variable == v]["mean"] if len(gs) else pd.Series(dtype=float)
            agg["derived"][v] = {"unit": fx.UNITS[v], "all_values": fx.aggregate_distribution(d[v]),
                                 "per_group_mean": fx.aggregate_distribution(per_group),
                                 "groups_with_value": int(d.loc[d[v].notna(), "group"].nunique())}
    if len(gs):
        tr = gs[gs.variable.isin(VARS)].groupby(["variable", "trend"]).size()
        agg["group_trend_counts"] = {f"{k[0]}__{k[1].replace(' ', '_')}": int(n) for k, n in tr.items()}
    if extra:
        agg.update(extra)
    viol = find_violations(agg)
    if viol:
        raise RuntimeError(f"{ds}: aggregate guard failed: {viol[:3]}")
    return agg


def finish(ds: str, d: pd.DataFrame, expected: dict, audit: dict, status: dict, extra=None) -> dict:
    d = derive(d)
    save_parquet(d, OUT / "timeseries" / f"{ds}.parquet")
    save_parquet(d, OUT / "feature_tables" / f"{ds}_derived.parquet")
    gs = group_summaries(d, ds, expected)
    save_parquet(gs, OUT / "feature_tables" / f"{ds}_group_summaries.parquet")
    agg = aggregate(d, gs, ds, extra)
    write_json(OUT / "summaries" / f"{ds}_aggregate.json", agg)
    write_json(OUT / "qc" / f"{ds}_unit_audit.json", audit)
    calc = {v: int(d[v].notna().sum()) for v in DERIVED if v in d}
    status.update({
        "processing_status": "PROCESSED",
        "rows": int(len(d)), "groups": int(d.group.nunique()),
        "variables_present": [v for v in VARS if v in d and d[v].notna().any()],
        "derived_calculated_counts": calc,
        "news2": fx.news2_input_audit([v for v in VARS if v in d and d[v].notna().any()]
                                      + (["on_oxygen"] if "on_oxygen" in d else [])
                                      + (["acvpu"] if "acvpu" in d else [])
                                      + (["sbp"] if "sbp" in d else [])),
        "outputs": [f"timeseries/{ds}.parquet", f"feature_tables/{ds}_derived.parquet",
                    f"feature_tables/{ds}_group_summaries.parquet", f"summaries/{ds}_aggregate.json",
                    f"qc/{ds}_unit_audit.json"]})
    return status


# --------------------------------------------------------------------------
# Dataset adapters
# --------------------------------------------------------------------------

def bidmc(folder: str) -> dict:
    ds = folder
    base = RAW / folder / "bidmc_csv"
    nums = sorted(base.glob("bidmc_*_Numerics.csv"))
    frames, ecg_rows, audit = [], [], {"dataset_id": ds, "checks": {}}
    dup_time = 0
    for f in nums:
        rec = f.name.split("_")[1]
        n = pd.read_csv(f)
        n.columns = [c.strip() for c in n.columns]
        frames.append(pd.DataFrame({
            "group": pid(ds, rec), "t_s": n["Time [s]"].astype(float),
            "hr": fx.clean(n["HR"], "hr"), "hr_src": n["HR"], "pulse_src": n.get("PULSE"),
            "spo2": fx.clean(n["SpO2"], "spo2"), "rr": fx.clean(n["RESP"], "rr")}))
        sig = base / f"bidmc_{rec}_Signals.csv"
        if sig.exists():
            s = pd.read_csv(sig)
            s.columns = [c.strip() for c in s.columns]
            dup_time += int(s["Time [s]"].duplicated().sum())
            fs = 125.0  # documented rate; Time column is rounded, so row index / fs is used
            if "II" in s:
                peaks = ecg.detect_r_peaks(s["II"].values, fs)
                nn = ecg.nn_intervals_from_peaks(peaks, fs)
                h = ecg.hrv_time_domain(nn)
                mon = pd.to_numeric(n["HR"], errors="coerce").median()
                ecg_rows.append({"group": pid(ds, rec), "lead": "II", "fs_hz": fs,
                                 "duration_s": len(s) / fs, "beats_detected": int(len(peaks)),
                                 "monitor_hr_median": mon, **ecg.as_dict(h)})
    d = pd.concat(frames, ignore_index=True)
    audit["checks"] = {
        "numerics_rate": "1 Hz (Time [s] column)",
        "signals_time_column_duplicated_values": dup_time,
        "signals_time_handling": "Time [s] is rounded in the CSV; sample time = row index / 125 Hz",
        "units": {"hr": "bpm", "spo2": "%", "rr": "breaths/min (monitor RESP)"},
        "hr_out_of_plausible_range": int((pd.to_numeric(d.hr_src, errors="coerce").notna() & d.hr.isna()).sum()),
    }
    e = pd.DataFrame(ecg_rows)
    extra = {}
    if len(e):
        save_parquet(e, OUT / "feature_tables" / f"{ds}_ecg_hrv.parquet")
        ok = e[e.sdnn_ms.notna()]
        diff = (ok.mean_hr_bpm - ok.monitor_hr_median).abs()
        extra["ecg_lead_ii"] = {
            "records_with_ecg": int(len(e)), "records_with_hrv": int(len(ok)),
            "sdnn_ms": fx.aggregate_distribution(ok.sdnn_ms), "rmssd_ms": fx.aggregate_distribution(ok.rmssd_ms),
            "abs_diff_ecg_hr_vs_monitor_hr_bpm": fx.aggregate_distribution(diff),
            "note": "Detector not validated against BIDMC beat annotations (none provided); compared with monitor HR instead."}
    st = {"dataset_id": ds, "source_rate": "1 Hz numerics; 125 Hz signals"}
    st = finish(ds, d.drop(columns=["hr_src", "pulse_src"]), {"hr": 1, "spo2": 1, "rr": 1}, audit, st, extra)
    if len(e):
        st["outputs"].append(f"feature_tables/{ds}_ecg_hrv.parquet")
        st["hrv_records"] = int(e.sdnn_ms.notna().sum())
    return st


def mimic_demo() -> dict:
    ds = "mimic_iv_demo"
    base = RAW / ds
    items = {220045: "hr", 220277: "spo2", 220210: "rr", 223761: "temp_f_src", 223762: "temp_c_src",
             220179: "nbp_sbp", 220180: "nbp_dbp", 220181: "nbp_map", 220050: "art_sbp",
             220051: "art_dbp", 220052: "art_map", 223835: "fio2_src"}
    ce = pd.read_csv(base / "icu" / "chartevents.csv.gz",
                     usecols=["stay_id", "charttime", "itemid", "valuenum", "valueuom"])
    ce = ce[ce.itemid.isin(items)]
    uoms = ce.groupby("itemid").valueuom.agg(lambda s: sorted(set(map(str, s.dropna())))).to_dict()
    ce["var"] = ce.itemid.map(items)
    ce["t"] = pd.to_datetime(ce.charttime)
    w = ce.pivot_table(index=["stay_id", "t"], columns="var", values="valuenum", aggfunc="mean").reset_index()
    w = w.sort_values(["stay_id", "t"]).reset_index(drop=True)
    w["t_s"] = (w.t - w.groupby("stay_id").t.transform("min")).dt.total_seconds()
    audit = {"dataset_id": ds, "declared_units_by_item": {str(k): v for k, v in uoms.items()}, "checks": {}}
    # temperature: F item converted with (F-32)*5/9; C item kept; C values > 45 flagged (likely F typed in C item)
    tc, tf = col(w, "temp_c_src"), col(w, "temp_f_src")
    c_suspect = tc > 45
    conv = (tf - 32) * 5 / 9
    temp = tc.where(~c_suspect).fillna(conv)
    audit["checks"]["temperature"] = {
        "celsius_item_values": int(tc.notna().sum()), "celsius_item_values_above_45_flagged": int(c_suspect.sum()),
        "fahrenheit_item_values_converted": int(tf.notna().sum()), "conversion": "(F - 32) x 5/9",
        "flagged_values_excluded_from_temp_c": int(c_suspect.sum())}
    # blood pressure: arterial preferred when complete at the same charttime, else NIBP; source recorded
    use_art = col(w, "art_sbp").notna() & col(w, "art_dbp").notna()
    sbp = col(w, "art_sbp").where(use_art, col(w, "nbp_sbp"))
    dbp = col(w, "art_dbp").where(use_art, col(w, "nbp_dbp"))
    mapm = col(w, "art_map").where(use_art, col(w, "nbp_map"))
    bp_src = pd.Series(np.where(use_art, "arterial", np.where(col(w, "nbp_sbp").notna(), "nibp", None)), index=w.index)
    art = col(w, "art_map")
    audit["checks"]["blood_pressure"] = {
        "arterial_map_values": int(art.notna().sum()),
        "arterial_map_outside_20_250_mmHg": int(((art < 20) | (art > 250)).sum()),
        "rule": "SBP/DBP/MAP from one source per charttime (arterial if complete, else NIBP); implausible values excluded"}
    # FiO2: item 223835 declared '%'
    frac, fa = fx.fio2_to_fraction(col(w, "fio2_src"), "percent")
    audit["checks"]["fio2"] = fa
    d = pd.DataFrame({"group": w.stay_id.map(lambda x: pid(ds, x)), "t_s": w.t_s,
                      "hr": fx.clean(col(w, "hr"), "hr"), "spo2": fx.clean(col(w, "spo2"), "spo2"),
                      "rr": fx.clean(col(w, "rr"), "rr"), "temp_c": fx.clean(temp, "temp_c"),
                      "sbp": sbp, "dbp": dbp, "map_measured": fx.clean(mapm, "map"), "bp_source": bp_src})
    # FiO2 aligned causally: last charted value within the previous 60 min of the same stay
    f = pd.DataFrame({"group": d.group, "t_s": d.t_s, "fio2_frac": frac.values}).dropna()
    d = d.sort_values("t_s").reset_index(drop=True)
    f = f.sort_values("t_s")
    d = pd.merge_asof(d, f, on="t_s", by="group", direction="backward", tolerance=3600.0)
    d = d.sort_values(["group", "t_s"]).reset_index(drop=True)
    audit["checks"]["alignment"] = "Same-charttime rows for HR/SpO2/RR/BP/temp; FiO2 = last value in the previous 60 min (causal)."
    st = {"dataset_id": ds, "source_rate": "charted (irregular, typically hourly)"}
    return finish(ds, d, {}, audit, st)


def eicu_demo() -> dict:
    ds = "eicu_crd_demo"
    base = RAW / ds
    vp = pd.read_csv(base / "vitalPeriodic.csv.gz",
                     usecols=["patientunitstayid", "observationoffset", "temperature", "sao2", "heartrate",
                              "respiration", "systemicsystolic", "systemicdiastolic", "systemicmean"])
    va = pd.read_csv(base / "vitalAperiodic.csv.gz",
                     usecols=["patientunitstayid", "observationoffset", "noninvasivesystolic",
                              "noninvasivediastolic", "noninvasivemean"])
    t = pd.to_numeric(vp.temperature, errors="coerce")
    above45 = t > 45
    audit = {"dataset_id": ds, "checks": {
        "temperature": {"values": int(t.notna().sum()), "above_45_flagged_likely_fahrenheit": int(above45.sum()),
                        "handling": "flagged values excluded from temp_c (not converted: unit per value unknown)"},
        "arterial_bp": {"systemicsystolic_negative": int((vp.systemicsystolic < 0).sum()),
                        "systemicmean_negative": int((vp.systemicmean < 0).sum()),
                        "handling": "implausible values excluded by plausibility limits"},
        "intervals": "vitalPeriodic 5-minute medians; vitalAperiodic NIBP irregular; offset in minutes from unit admission",
        "alignment": "arterial BP from vitalPeriodic; NIBP from vitalAperiodic at its own offsets (exact offset join)"}}
    a = pd.DataFrame({"group": vp.patientunitstayid.map(lambda x: pid(ds, x)), "t_s": vp.observationoffset * 60.0,
                      "hr": fx.clean(vp.heartrate, "hr"), "spo2": fx.clean(vp.sao2, "spo2"),
                      "rr": fx.clean(vp.respiration, "rr"), "temp_c": fx.clean(t.where(~above45), "temp_c"),
                      "sbp": vp.systemicsystolic, "dbp": vp.systemicdiastolic,
                      "map_measured": fx.clean(vp.systemicmean, "map"), "bp_source": "arterial"})
    a.loc[a.sbp.isna() & a.dbp.isna(), "bp_source"] = None
    n = pd.DataFrame({"group": va.patientunitstayid.map(lambda x: pid(ds, x)), "t_s": va.observationoffset * 60.0,
                      "nibp_sbp": va.noninvasivesystolic, "nibp_dbp": va.noninvasivediastolic,
                      "nibp_map": va.noninvasivemean})
    d = a.merge(n, on=["group", "t_s"], how="outer").sort_values(["group", "t_s"]).reset_index(drop=True)
    use_nibp = d.sbp.isna() & d.nibp_sbp.notna()
    d.loc[use_nibp, "sbp"] = d.loc[use_nibp, "nibp_sbp"]
    d.loc[use_nibp, "dbp"] = d.loc[use_nibp, "nibp_dbp"]
    d.loc[use_nibp, "map_measured"] = fx.clean(d.loc[use_nibp, "nibp_map"], "map")
    d.loc[use_nibp, "bp_source"] = "nibp"
    d = d.drop(columns=["nibp_sbp", "nibp_dbp", "nibp_map"])
    audit["checks"]["rows_using_nibp_because_no_arterial"] = int(use_nibp.sum())
    st = {"dataset_id": ds, "source_rate": "5-minute periodic + irregular NIBP"}
    return finish(ds, d, {"hr": 300, "spo2": 300, "rr": 300}, audit, st)


def vitaldb_subset() -> dict:
    ds = "vitaldb_subset"
    files = sorted((RAW / ds).glob("case_*.parquet"))
    if not files:
        return {"dataset_id": ds, "processing_status": "SKIPPED", "reason": "no local VitalDB subset"}
    frames = []
    for f in files:
        c = pd.read_parquet(f)
        g = pid(ds, f.stem)
        use_art = col(c, "art_sbp").notna()
        nibp = col(c, "nibp_sbp").notna()
        frames.append(pd.DataFrame({
            "group": g, "t_s": c.t_s, "hr": fx.clean(col(c, "hr"), "hr"), "spo2": fx.clean(col(c, "spo2"), "spo2"),
            "rr": fx.clean(col(c, "rr"), "rr"), "temp_c": fx.clean(col(c, "temp"), "temp_c"),
            "sbp": col(c, "art_sbp").where(use_art, col(c, "nibp_sbp")),
            "dbp": col(c, "art_dbp").where(use_art, col(c, "nibp_dbp")),
            "map_measured": fx.clean(col(c, "art_mbp").where(use_art, col(c, "nibp_mbp")), "map"),
            "bp_source": np.where(use_art, "arterial", np.where(nibp, "nibp", None)),
            "fio2_src": col(c, "fio2")}))
    d = pd.concat(frames, ignore_index=True)
    frac, fa = fx.fio2_to_fraction(d.fio2_src, "percent")
    d["fio2_frac"] = frac.values
    d = d.drop(columns=["fio2_src"])
    # keep only grid points where something was measured (2-s grid is mostly empty for NIBP)
    d = d[d[["hr", "spo2", "rr", "temp_c", "sbp", "map_measured"]].notna().any(axis=1)].reset_index(drop=True)
    audit = {"dataset_id": ds, "checks": {
        "grid": "2-second grid from the official vitaldb.load_case; NaN where no sample",
        "units_documented_by_vitaldb": {"Solar8000/HR": "bpm", "Solar8000/PLETH_SPO2": "%", "Solar8000/BT": "degC",
                                        "NIBP/ART": "mmHg", "RR tracks": "/min", "Primus/FIO2": "%"},
        "fio2": fa, "bp_rule": "arterial when the ART track has a value at that grid point, else NIBP"}}
    st = {"dataset_id": ds, "source_rate": "2-second grid (monitor numerics)"}
    return finish(ds, d, {"hr": 2, "spo2": 2}, audit, st)


def ptbxl() -> dict:
    ds = "ptbxl"
    base = RAW / ds
    db = pd.read_csv(base / "ptbxl_database.csv")
    scp = pd.read_csv(base / "scp_statements.csv", index_col=0)
    diag = scp[scp.diagnostic == 1].diagnostic_class.to_dict()
    supers = db.scp_codes.map(lambda s: sorted({diag[k] for k in ast.literal_eval(s) if k in diag}))
    sc = supers.explode().value_counts(dropna=False)
    age = pd.to_numeric(db.age, errors="coerce")
    ecg_rows = []
    import wfdb
    for hea in sorted((base / "records100").rglob("*_lr.hea")):
        r = wfdb.rdrecord(str(hea.with_suffix("")))
        lead = r.sig_name.index("II") if "II" in r.sig_name else 0
        pk = ecg.detect_r_peaks(r.p_signal[:, lead], r.fs)
        rr = np.diff(pk) / r.fs
        ecg_rows.append({"group": pid(ds, hea.stem), "fs_hz": r.fs, "duration_s": r.sig_len / r.fs,
                         "beats_detected": int(len(pk)),
                         "hr_from_rr_bpm": float(60 / np.median(rr)) if len(rr) else None,
                         "hrv": "NOT SUPPORTED: 10 s recording (< 120 s minimum)"})
    e = pd.DataFrame(ecg_rows)
    save_parquet(e, OUT / "feature_tables" / f"{ds}_ecg_records.parquet")
    agg = {"dataset_id": ds, "pipeline_version": PIPELINE_VERSION, "ecgs_in_database_csv": int(len(db)),
           "patients_in_database_csv": int(db.patient_id.nunique()),
           "age_code_300_count": int((age == 300).sum()),
           "age_excluding_code_300": fx.aggregate_distribution(age[age != 300]),
           "diagnostic_superclass_counts": {str(k): int(v) for k, v in sc.items()},
           "records_with_waveforms_locally": int(len(e)),
           "hr_from_local_waveforms_bpm": fx.aggregate_distribution(e.hr_from_rr_bpm) if len(e) else {"count": 0}}
    assert not find_violations(agg)
    write_json(OUT / "summaries" / f"{ds}_aggregate.json", agg)
    write_json(OUT / "qc" / f"{ds}_unit_audit.json", {"dataset_id": ds, "checks": {
        "age_300": "de-identification code for age > 89; excluded from age statistics and flagged",
        "sampling": "records100 = 100 Hz, 10 s, 12 leads, mV"}})
    return {"dataset_id": ds, "processing_status": "PROCESSED (metadata + local waveform pilot)",
            "rows": int(len(db)), "groups": int(db.patient_id.nunique()),
            "variables_present": ["ecg_12_lead (pilot records)", "diagnostic labels"],
            "derived_calculated_counts": {"ecg_hr_from_rr": int(e.hr_from_rr_bpm.notna().sum())},
            "news2": fx.news2_input_audit([]),
            "outputs": [f"feature_tables/{ds}_ecg_records.parquet", f"summaries/{ds}_aggregate.json",
                        f"qc/{ds}_unit_audit.json"]}


def mitbih(folder: str) -> dict:
    import wfdb
    ds = folder
    base = RAW / folder
    beat_syms = set("NLRBAaJSVrFejnE/fQ?")
    recs = sorted({p.stem for p in base.glob("*.hea")})
    det_rows, hrv_rows, beats = [], [], []
    for r in recs:
        rec = wfdb.rdrecord(str(base / r))
        ann = wfdb.rdann(str(base / r), "atr")
        ch = rec.sig_name.index("MLII") if "MLII" in rec.sig_name else 0
        x = rec.p_signal[:, ch]
        fs = rec.fs
        is_beat = np.array([s in beat_syms for s in ann.symbol])
        ref = ann.sample[is_beat]
        sym = np.array(ann.symbol)[is_beat]
        det = ecg.detect_r_peaks(x, fs)
        m = ecg.match_peaks(det, ref, fs)
        det_rows.append({"group": pid(ds, r), "record_paced": bool(r in ("102", "104", "107", "217")),
                         **ecg.as_dict(m)})
        nn = ecg.nn_intervals_from_peaks(ref, fs, labels=list(sym))
        h = ecg.hrv_time_domain(nn)
        hrv_rows.append({"group": pid(ds, r), "source": "reference annotations (N-N only)", **ecg.as_dict(h)})
        # beat table for the arrhythmia baseline (local only)
        rr = np.diff(ref) / fs
        pre = np.concatenate([[np.nan], rr])
        post = np.concatenate([rr, [np.nan]])
        loc = pd.Series(pre).rolling(10, min_periods=3).mean().values
        half = int(0.25 * fs)
        for i, (s, lab) in enumerate(zip(ref, sym)):
            if s - half < 0 or s + half >= len(x):
                continue
            seg = x[s - half:s + half]
            seg = seg - np.median(seg)
            morph = seg[:: max(1, int(fs / 50))][:25]  # ~50 Hz, 25 samples (500 ms)
            beats.append([r, lab, pre[i], post[i], loc[i], *morph])
    cols = ["record", "symbol", "pre_rr_s", "post_rr_s", "local_rr_s"] + [f"m{i:02d}" for i in range(25)]
    bt = pd.DataFrame(beats, columns=cols[:len(beats[0])])
    save_parquet(bt, OUT / "feature_tables" / f"{ds}_beats.parquet")
    dt = pd.DataFrame(det_rows)
    hv = pd.DataFrame(hrv_rows)
    save_parquet(dt, OUT / "feature_tables" / f"{ds}_detector_validation.parquet")
    save_parquet(hv, OUT / "feature_tables" / f"{ds}_ecg_hrv.parquet")
    tot = dt[["reference_beats", "true_positive", "false_positive", "false_negative"]].sum()
    agg = {"dataset_id": ds, "pipeline_version": PIPELINE_VERSION, "records_count": int(len(recs)),
           "detector_validation_pooled": {
               "reference_beats": int(tot.reference_beats), "true_positive": int(tot.true_positive),
               "false_positive": int(tot.false_positive), "false_negative": int(tot.false_negative),
               "sensitivity": float(tot.true_positive / tot.reference_beats),
               "positive_predictivity": float(tot.true_positive / (tot.true_positive + tot.false_positive)),
               "tolerance_s": 0.150},
           "per_record_sensitivity": fx.aggregate_distribution(dt.sensitivity),
           "per_record_positive_predictivity": fx.aggregate_distribution(dt.positive_predictivity),
           "hrv_from_reference_nn": {"records_with_hrv": int(hv.sdnn_ms.notna().sum()),
                                     "sdnn_ms": fx.aggregate_distribution(hv.sdnn_ms),
                                     "rmssd_ms": fx.aggregate_distribution(hv.rmssd_ms),
                                     "pnn50_pct": fx.aggregate_distribution(hv.pnn50_pct)},
           "beat_label_counts": {str(k): int(v) for k, v in bt.symbol.value_counts().items()}}
    assert not find_violations(agg), find_violations(agg)
    write_json(OUT / "summaries" / f"{ds}_aggregate.json", agg)
    write_json(OUT / "qc" / f"{ds}_unit_audit.json", {"dataset_id": ds, "checks": {
        "sampling_rate_hz": sorted({int(wfdb.rdheader(str(base / r)).fs) for r in recs}),
        "lead_used": "MLII where present (else channel 0)", "units": "mV (header)",
        "beat_symbols_used": "".join(sorted(beat_syms))}})
    return {"dataset_id": ds, "processing_status": "PROCESSED", "rows": int(len(bt)), "groups": len(recs),
            "variables_present": ["ecg_mlii", "beat_annotations"],
            "derived_calculated_counts": {"r_peak_detection_validated_records": len(dt),
                                          "hrv_records": int(hv.sdnn_ms.notna().sum()), "beat_feature_rows": int(len(bt))},
            "news2": fx.news2_input_audit([]),
            "outputs": [f"feature_tables/{ds}_beats.parquet", f"feature_tables/{ds}_detector_validation.parquet",
                        f"feature_tables/{ds}_ecg_hrv.parquet", f"summaries/{ds}_aggregate.json",
                        f"qc/{ds}_unit_audit.json"]}


def rr_spectrum(t, rr, start, end, fs_i=4.0):
    """Band powers of the RR tachogram (evenly resampled at 4 Hz) over a 5-minute
    window: 0.01-0.05 Hz (cyclic variation of heart rate seen with apnoea),
    LF 0.05-0.15 Hz, HF 0.15-0.40 Hz. NaN when coverage is poor."""
    from scipy.signal import welch
    m = (t >= start) & (t < end)
    if m.sum() < 150 or (t[m].max() - t[m].min()) < 0.8 * (end - start):
        return [np.nan] * 5
    grid = np.arange(t[m].min(), t[m].max(), 1 / fs_i)
    x = np.interp(grid, t[m], rr[m])
    x = x - x.mean()
    f, p = welch(x, fs=fs_i, nperseg=min(len(x), 1024))
    band = lambda a, b: float(np.trapezoid(p[(f >= a) & (f < b)], f[(f >= a) & (f < b)])) if ((f >= a) & (f < b)).sum() > 1 else 0.0  # noqa: E731
    cv, lf, hf = band(0.01, 0.05), band(0.05, 0.15), band(0.15, 0.40)
    tot = cv + lf + hf
    return [cv, lf, hf, cv / tot if tot else np.nan, lf / hf if hf else np.nan]


def apnea(folder: str) -> dict:
    import wfdb
    ds = folder
    base = RAW / folder
    recs = sorted({p.stem for p in base.glob("*.apn") if not p.stem.endswith("r")})
    rows, spo2_rows, units = [], [], {}
    for r in recs:
        rec = wfdb.rdrecord(str(base / r))
        ann = wfdb.rdann(str(base / r), "apn")
        fs = rec.fs
        x = rec.p_signal[:, 0]
        units[r] = rec.units
        pk = ecg.detect_r_peaks(x, fs)
        t_pk = pk / fs
        rr = np.diff(t_pk)
        t_rr = t_pk[1:]
        valid = (rr >= 0.3) & (rr <= 2.0)
        for s, lab in zip(ann.sample, ann.symbol):
            t0 = s / fs
            sel = valid & (t_rr >= t0 - 60) & (t_rr < t0 + 120)  # minute +- context (3 min)
            v = rr[sel]
            if v.size < 60:
                feats = [np.nan] * 8
            else:
                d = np.diff(v)
                feats = [v.mean(), v.std(ddof=1), np.sqrt(np.mean(d ** 2)), np.mean(np.abs(d) > 0.05),
                         np.percentile(v, 90) - np.percentile(v, 10), v.min(), v.max(), v.size]
            rows.append([r, lab, t0, *feats, *rr_spectrum(t_rr[valid], rr[valid], t0 - 120, t0 + 180)])
        rfile = base / f"{r}r.hea"
        if rfile.exists():
            rr_rec = wfdb.rdrecord(str(base / f"{r}r"))
            if "SpO2" in rr_rec.sig_name:
                sp = rr_rec.p_signal[:, rr_rec.sig_name.index("SpO2")]
                spo2_rows.append({"group": pid(ds, r), **fx.aggregate_distribution(pd.Series(sp)),
                                  "unit_in_header": rr_rec.units[rr_rec.sig_name.index("SpO2")]})
    cols = ["record", "label", "t_min_start_s", "rr_mean_s", "rr_sd_s", "rr_rmssd_s", "pnn50", "rr_p90_p10_s",
            "rr_min_s", "rr_max_s", "beats", "p_cvhr", "p_lf", "p_hf", "cvhr_frac", "lf_hf"]
    t = pd.DataFrame(rows, columns=cols)
    save_parquet(t, OUT / "feature_tables" / f"{ds}_minutes.parquet")
    agg = {"dataset_id": ds, "pipeline_version": PIPELINE_VERSION, "records_count": len(recs),
           "minutes_labelled": int(len(t)), "minutes_apnea": int((t.label == "A").sum()),
           "minutes_normal": int((t.label == "N").sum()),
           "minutes_with_features": int(t.rr_mean_s.notna().sum()),
           "spo2_record_count": len(spo2_rows),
           "spo2_all_records_mean_distribution": fx.aggregate_distribution(pd.Series([s.get("mean") for s in spo2_rows]))}
    assert not find_violations(agg)
    write_json(OUT / "summaries" / f"{ds}_aggregate.json", agg)
    write_json(OUT / "qc" / f"{ds}_unit_audit.json", {"dataset_id": ds, "checks": {
        "ecg_units_in_headers": sorted({u for v in units.values() for u in v}),
        "spo2_unit_in_r_headers": sorted({s["unit_in_header"] for s in spo2_rows}),
        "labels": "per-minute A (apnea) / N (normal) from .apn files",
        "feature_window": "RR intervals from detected R-peaks, minute +- (1 min before, 2 min after) context"}})
    return {"dataset_id": ds, "processing_status": "PROCESSED", "rows": int(len(t)), "groups": len(recs),
            "variables_present": ["ecg", "apnea_minute_labels"] + (["spo2 (r records)"] if spo2_rows else []),
            "derived_calculated_counts": {"minute_rr_feature_rows": int(t.rr_mean_s.notna().sum())},
            "news2": fx.news2_input_audit([]),
            "outputs": [f"feature_tables/{ds}_minutes.parquet", f"summaries/{ds}_aggregate.json",
                        f"qc/{ds}_unit_audit.json"]}


def challenge2019() -> dict:
    return {"dataset_id": "challenge2019", "processing_status": "LEGAL HOLD",
            "reason": "Licence UNRESOLVED (CC BY 4.0 project page vs ODbL LICENSE.txt). No new derived exports or "
                      "training until clarified. Earlier aggregate QC report remains in data/reports/.",
            "outputs": []}


JOBS = [
    ("bidmc_full", lambda: bidmc("bidmc_full") if (RAW / "bidmc_full").exists() else bidmc("bidmc")),
    ("mitbih_arrhythmia_full", lambda: mitbih("mitbih_arrhythmia_full") if (RAW / "mitbih_arrhythmia_full").exists() else mitbih("mitbih_arrhythmia")),
    ("apnea_ecg_full", lambda: apnea("apnea_ecg_full") if (RAW / "apnea_ecg_full").exists() else apnea("apnea_ecg")),
    ("mimic_iv_demo", mimic_demo),
    ("eicu_crd_demo", eicu_demo),
    ("vitaldb_subset", vitaldb_subset),
    ("ptbxl", ptbxl),
    ("challenge2019", challenge2019),
]


def main(selected: list[str]) -> int:
    ensure_dirs()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        handlers=[logging.FileHandler(OUT / "logs" / "process_physio.log"), logging.StreamHandler()])
    status_path = OUT / "processing_status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {}
    failures = 0
    for name, fn in JOBS:
        if selected and name not in selected:
            continue
        t0 = time.time()
        log.info("== %s", name)
        try:
            st = fn()
        except Exception as exc:  # record and continue with the other datasets
            failures += 1
            st = {"dataset_id": name, "processing_status": "FAILED", "error": f"{type(exc).__name__}: {exc}"}
            log.error(traceback.format_exc())
        st["seconds"] = round(time.time() - t0, 1)
        st["processed_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        status[name] = st
        log.info("   %s %s", st.get("processing_status"), st.get("derived_calculated_counts", ""))
    status["_meta"] = {"pipeline_version": PIPELINE_VERSION, "formula_version": fx.FORMULA_VERSION,
                       "python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__}
    write_json(status_path, status)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
