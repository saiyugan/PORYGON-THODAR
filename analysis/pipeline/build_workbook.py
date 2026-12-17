"""Build the 9-sheet physiological dataset workbook FROM the processed outputs.

    venv\\Scripts\\python.exe analysis\\pipeline\\build_workbook.py

Reads (never writes) the project registry/manifests/reports and
~/khacks-data/processed/{processing_status.json, summaries/, qc/}, writes
~/khacks-data/processed/K_Hacks_Physiological_Dataset_Features_and_QC.xlsx,
then re-opens it and verifies sheets, headers, numbers, totals and the absence
of identifiers. The verification result is written next to it
(..._verification.json). Aggregate values only: no rows, no ids.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import platform
import re
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT / "data" / "scripts"))
import features_v2 as fx  # noqa: E402
from qc_aggregate import find_violations  # noqa: E402

PROC = Path.home() / "khacks-data" / "processed"
RAW = Path.home() / "khacks-data" / "raw"
OUT = PROC / "K_Hacks_Physiological_Dataset_Features_and_QC.xlsx"

SHEETS = ["READ ME", "ALL 15 DATASETS", "FEATURE AVAILABILITY", "FORMULA CATALOGUE", "QC SUMMARY",
          "CALCULATED FEATURE SUMMARIES", "PROCESSING STATUS", "UNRESOLVED ITEMS", "PROVENANCE"]

# registry id -> processed dataset id (what the pipeline produced for it)
PROCESSED_AS = {"vitaldb": "vitaldb_subset", "bidmc": "bidmc_full", "challenge2019": "challenge2019",
                "mimic_iv_demo": "mimic_iv_demo", "eicu_crd_demo": "eicu_crd_demo", "apnea_ecg": "apnea_ecg_full",
                "mitbih_arrhythmia": "mitbih_arrhythmia_full", "ptbxl": "ptbxl"}
STATUS = {  # availability per the brief's vocabulary, with the reason
    "vitaldb": ("READY", "40-case reproducible subset via the official API (2-s numerics); full set is 95 GB and not needed"),
    "bidmc": ("READY", "All 53 records (numerics + signals) downloaded and SHA-256 verified"),
    "challenge2019": ("LEGAL HOLD", "Licence UNRESOLVED (CC BY 4.0 page vs ODbL LICENSE.txt); 20-file pilot kept, no new exports"),
    "mimic_iv": ("ACCESS REQUIRED", "PhysioNet credentialing + DUA per person; not available to the team"),
    "mimic_iv_demo": ("READY", "Demo tables downloaded (100 patients); open ODbL 1.0"),
    "eicu_crd": ("ACCESS REQUIRED", "PhysioNet credentialing + DUA per person; not available to the team"),
    "eicu_crd_demo": ("READY", "patient, vitalPeriodic, vitalAperiodic tables downloaded; open ODbL 1.0"),
    "barcelona_sicu": ("UNAVAILABLE", "About 80 GB; does not fit the laptop's free space alongside imaging data; no verified per-file subset yet"),
    "uq_vital_signs": ("LEGAL HOLD", "CC BY-NC 3.0: non-commercial terms vs a prize competition need organiser/rights-holder confirmation"),
    "capnobase_tbme": ("LEGAL HOLD", "Licence UNKNOWN (official page could not be verified)"),
    "apnea_ecg": ("READY", "Full labelled learning set (a, b, c records + r records with SpO2) downloaded and verified"),
    "mitbih_arrhythmia": ("READY", "All 48 records with beat annotations downloaded and verified"),
    "ptbxl": ("DOWNLOADED", "Full metadata (21,799 ECGs) + 3 waveform records; full waveforms (≈1.7 GB) not downloaded"),
    "wesad": ("LEGAL HOLD", "Custom scientific non-commercial terms; prize-competition use not confirmed"),
    "ppg_dalia": ("NOT DOWNLOADED", "CC BY 4.0 and practical (2.7 GB) but deferred: laptop storage is shared with the imaging datasets"),
}
SRC_UNITS = {"hr": "bpm", "spo2": "%", "rr": "breaths/min", "temp_c": "°C", "sbp": "mmHg", "dbp": "mmHg",
             "map_measured": "mmHg", "fio2_frac": "fraction"}
FEATURES = ["pulse_pressure", "map_estimated", "map_measured", "shock_index", "msi_measured_map", "msi_estimated_map",
            "rox_index", "news2", "timeseries_summaries", "missingness", "ecg_r_peaks", "hrv_time_domain",
            "apnea_minute_features", "beat_features"]
FORMULAS = [
    ("pulse_pressure", "SBP − DBP", "SBP, DBP (same reading)", "mmHg", "mmHg", "SBP > DBP; both plausible", "Measured inputs; arterial vs NIBP source recorded", "Standard physiology", "derived from measured"),
    ("map_estimated", "DBP + (SBP − DBP)/3", "SBP, DBP", "mmHg", "mmHg", "SBP > DBP", "Approximation; differs from monitor MAP", "Classic one-third rule", "ESTIMATED"),
    ("map_measured", "as recorded by the monitor", "MAP channel", "mmHg", "mmHg", "20–250 mmHg", "Oscillometric or arterial; not mixed with the estimate", "Device value", "MEASURED"),
    ("shock_index", "HR / SBP", "HR, SBP (same time)", "bpm, mmHg", "bpm/mmHg", "HR 20–300, SBP 40–300", "Research use only; no thresholds applied", "Allgöwer & Burri 1967", "derived from measured"),
    ("msi_measured_map", "HR / MAP(measured)", "HR, measured MAP", "bpm, mmHg", "bpm/mmHg", "MAP 20–250", "Never silently replaced by the estimate", "Liu et al. 2012", "derived from measured"),
    ("msi_estimated_map", "HR / (DBP + (SBP − DBP)/3)", "HR, SBP, DBP", "bpm, mmHg", "bpm/mmHg", "as above", "Uses the estimated MAP", "Liu et al. 2012", "ESTIMATED"),
    ("rox_index", "(SpO₂ / FiO₂) / RR", "SpO₂ %, FiO₂ fraction, RR", "%, 0.21–1.0, /min", "ratio", "all three present; FiO₂ last value ≤ 60 min (causal)", "Clinically defined for high-flow nasal oxygen only; values from ventilated/anaesthetised patients are not interpretable as ROX", "Roca et al. 2016", "derived from measured"),
    ("news2", "RCP 2017 Chart 1 bands, 7 parameters", "RR, SpO₂, air/O₂, SBP, HR, ACVPU, temperature", "various", "points 0–20", "ALL seven inputs present", "Not calculable in any processed dataset (no ACVPU and/or air-O₂ flag); a partial score is never called NEWS2", "Royal College of Physicians 2017", "score"),
    ("timeseries_summaries", "first, last, min, max, mean, median, SD, range, delta, % change, OLS slope/min, trend, median interval", "time + value", "as source", "as source", "≥ 3 points for slope", "Per stay/record; dataset-level distributions only in this workbook", "—", "derived"),
    ("missingness", "missing fraction; coverage vs expected interval", "time + value", "—", "fraction", "expected interval known", "Coverage needs a stated sampling interval", "—", "derived"),
    ("ecg_r_peaks", "Pan-Tompkins-style detector (5–15 Hz, derivative, square, 150 ms MWI, adaptive threshold, 200 ms refractory)", "ECG ≥ 100 Hz", "mV", "beat times", "fs ≥ 100 Hz", "Validated against MIT-BIH reference beats (150 ms tolerance)", "Pan & Tompkins 1985", "derived"),
    ("hrv_time_domain", "SDNN, RMSSD, pNN50 from NN intervals", "beat times + labels", "s", "ms, %", "≥ 120 s of clean NN data", "Never from averaged HR; detected beats filtered (0.3–2 s, ≤ 20 % change)", "Task Force 1996", "derived"),
    ("apnea_minute_features", "RR-interval mean, SD, RMSSD, pNN50, P90−P10, min, max per labelled minute (±1/2 min context)", "ECG 100 Hz + minute labels", "s", "s", "≥ 60 RR intervals", "Labels A/N from .apn files", "Penzel et al. 2000", "derived"),
    ("beat_features", "pre/post/local RR + 25-sample MLII morphology per annotated beat", "ECG 360 Hz + beat labels", "s, mV", "vector", "beat not at record edge", "Reference R positions (annotations)", "de Chazal et al. 2004", "derived"),
]


def load(p: Path):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def feature_status(reg_id: str, status: dict, summ: dict) -> dict:
    avail, _ = STATUS[reg_id]
    proc_id = PROCESSED_AS.get(reg_id)
    st = (status or {}).get(proc_id, {}) if proc_id else {}
    if avail == "LEGAL HOLD":
        return {f: "LEGAL HOLD" for f in FEATURES}
    if avail == "ACCESS REQUIRED":
        return {f: "ACCESS REQUIRED" for f in FEATURES}
    if avail in ("UNAVAILABLE", "NOT DOWNLOADED"):
        return {f: "DOWNLOAD REQUIRED" for f in FEATURES}
    calc = st.get("derived_calculated_counts", {}) or {}
    present = set(st.get("variables_present", []) or [])
    out = {}
    for f in FEATURES:
        if f in calc and calc[f] > 0:
            out[f] = "CALCULATED"
        elif f == "map_measured":
            out[f] = "CALCULATED" if "map_measured" in present else "NOT AVAILABLE"
        elif f == "news2":
            out[f] = "NOT AVAILABLE"
        elif f in ("timeseries_summaries", "missingness"):
            out[f] = "CALCULATED" if summ and summ.get("variables") else "NOT AVAILABLE"
        elif f == "ecg_r_peaks":
            out[f] = "CALCULATED" if (reg_id in ("mitbih_arrhythmia", "bidmc", "apnea_ecg", "ptbxl")) and st.get("processing_status", "").startswith("PROCESSED") else "NOT AVAILABLE"
        elif f == "hrv_time_domain":
            out[f] = "CALCULATED" if reg_id in ("mitbih_arrhythmia", "bidmc") and st.get("processing_status") == "PROCESSED" else (
                "NOT AVAILABLE" if reg_id != "ptbxl" else "NOT AVAILABLE")
        elif f == "apnea_minute_features":
            out[f] = "CALCULATED" if reg_id == "apnea_ecg" else "NOT AVAILABLE"
        elif f == "beat_features":
            out[f] = "CALCULATED" if reg_id == "mitbih_arrhythmia" else "NOT AVAILABLE"
        elif f == "rox_index":
            out[f] = "NOT AVAILABLE" if "fio2_frac" not in present else "AVAILABLE BUT NOT CALCULATED"
        else:
            out[f] = "NOT AVAILABLE"
    if reg_id == "vitaldb":
        out["news2"] = "NOT AVAILABLE"
    return out


def style_header(ws, ncols):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E5A")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"


def write_table(ws, headers, rows, widths=None):
    ws.append(headers)
    for r in rows:
        ws.append(r)
    style_header(ws, len(headers))
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(h, min(48, max(12, len(h) + 4)))
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")


def main() -> int:
    reg = load(ROOT / "data" / "dataset_registry.json")["datasets"]
    status = load(PROC / "processing_status.json") or {}
    summaries = {p.stem.replace("_aggregate", ""): load(p) for p in (PROC / "summaries").glob("*_aggregate.json")}
    qcs = {p.stem.replace("_unit_audit", ""): load(p) for p in (PROC / "qc").glob("*_unit_audit.json")}
    manifests = {p.stem: load(p) for p in (ROOT / "data" / "manifests").glob("*.json")}
    reports = {p.stem: load(p) for p in (ROOT / "data" / "reports").glob("*.json")}
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    # 1 READ ME
    ws = wb.create_sheet(SHEETS[0])
    readme = [
        ["K! Hacks 4.0 — physiological dataset features and QC (pre-event preparation)"],
        [f"Generated {now} (laptop clock) by analysis/pipeline/build_workbook.py from the processed outputs; not typed by hand."],
        ["Aggregate values only: no rows, no record or patient identifiers. Detailed per-stay tables live in ~/khacks-data/processed (local only)."],
        ["Availability vocabulary: READY (local and processed) · DOWNLOADED (local, partly processed) · ACCESS REQUIRED · LEGAL HOLD · UNAVAILABLE · NOT DOWNLOADED."],
        ["Feature vocabulary: CALCULATED · DOWNLOAD REQUIRED · AVAILABLE BUT NOT CALCULATED · NOT AVAILABLE · UNIT CONFIRMATION REQUIRED · ACCESS REQUIRED · LEGAL HOLD."],
        ["Units: HR bpm; SpO₂ %; RR breaths/min; temperature °C (Fahrenheit converted only where the source item is declared °F); BP mmHg; FiO₂ as a fraction 0.21–1.0."],
        ["Estimated MAP (DBP + PP/3) is always kept separate from monitor-measured MAP. Implausible values are excluded from derived values and counted, never silently changed."],
        ["Challenge 2019 is on LEGAL HOLD (licence unresolved): no new derived exports. Credentialed MIMIC-IV/eICU are ACCESS REQUIRED."],
        ["Not a medical device. Research and education only. No clinical thresholds or scores are applied."],
        [f"Formula version {fx.FORMULA_VERSION}."],
    ]
    for r in readme:
        ws.append(r)
    ws.column_dimensions["A"].width = 150
    ws["A1"].font = Font(bold=True, size=14)

    # 2 ALL 15 DATASETS
    ws = wb.create_sheet(SHEETS[1])
    rows = []
    for d in reg:
        avail, why = STATUS[d["id"]]
        proc = PROCESSED_AS.get(d["id"])
        st = status.get(proc, {}) if proc else {}
        man = manifests.get(proc if proc and proc.endswith(("_full", "_subset")) else d["id"]) or manifests.get(d["id"])
        local = (man or {}).get("local_folder") or ("~/khacks-data/raw/" + proc if proc and (RAW / proc).exists() else "—")
        rows.append([d["id"], d["name"], avail, why, local, (d.get("official_urls") or [""])[0], d.get("version"),
                     d["licence"]["name"], d.get("access"), d.get("signals", {}).get("numerics", "") if isinstance(d.get("signals"), dict) else "",
                     d.get("size", {}).get("value") if isinstance(d.get("size"), dict) else d.get("size"),
                     st.get("processing_status", "not processed"), st.get("source_rate", "")])
    write_table(ws, ["Dataset id", "Name", "Availability", "Reason", "Local path", "Official source", "Version", "Licence", "Access",
                     "Signals", "Size", "Processing status", "Sampling / measurement frequency"], rows,
                {"Name": 40, "Reason": 50, "Signals": 40, "Official source": 34, "Local path": 30})
    assert len(rows) == 15, len(rows)

    # 3 FEATURE AVAILABILITY
    ws = wb.create_sheet(SHEETS[2])
    rows = []
    fa_counts = {}
    for d in reg:
        fs = feature_status(d["id"], status, summaries.get(PROCESSED_AS.get(d["id"], "")))
        rows.append([d["id"]] + [fs[f] for f in FEATURES])
        for v in fs.values():
            fa_counts[v] = fa_counts.get(v, 0) + 1
    write_table(ws, ["Dataset"] + FEATURES, rows)

    # 4 FORMULA CATALOGUE
    ws = wb.create_sheet(SHEETS[3])
    write_table(ws, ["Parameter", "Formula", "Required variables", "Required units", "Output unit", "Preconditions", "Limitations",
                     "Reference", "Measured vs estimated"], [list(r) for r in FORMULAS],
                {"Formula": 40, "Limitations": 50, "Preconditions": 30, "Required variables": 30})

    # 5 QC SUMMARY
    ws = wb.create_sheet(SHEETS[4])
    rows = []
    for ds, s in sorted(summaries.items()):
        q = qcs.get(ds, {}) or {}
        vars_ = (s or {}).get("variables", {})
        miss = "; ".join(f"{k} {v['missing_fraction']:.1%}" for k, v in vars_.items()) if vars_ else "—"
        unit_issues = json.dumps(q.get("checks", {}), ensure_ascii=False)[:1500]
        integ = manifests.get(ds) or {}
        files = integ.get("files", [])
        ok = [f for f in files if f.get("match") in (True, None)]
        rows.append([ds, s.get("rows_count", s.get("ecgs_in_database_csv", s.get("minutes_labelled", ""))), s.get("groups_count", s.get("records_count", "")),
                     miss, unit_issues, f"{len(ok)}/{len(files)} files hash-verified or recorded" if files else "see data/manifests"])
    for ds in ("challenge2019",):
        r = reports.get("challenge2019_qc") or reports.get("challenge2019")
        rows.append([ds + " (LEGAL HOLD; earlier aggregate QC)", "", "", json.dumps((r or {}).get("qc", {}).get("missing_fraction", ""))[:500] if r else "", "no new processing", "pilot manifest only"])
    write_table(ws, ["Dataset", "Rows / ECGs / minutes", "Stays / records", "Missing fraction per variable", "Unit checks and flags", "Integrity"], rows,
                {"Unit checks and flags": 90, "Missing fraction per variable": 50})

    # 6 CALCULATED FEATURE SUMMARIES
    ws = wb.create_sheet(SHEETS[5])
    rows = []
    for ds, s in sorted(summaries.items()):
        for k, v in (s.get("derived") or {}).items():
            a = v["all_values"]
            if a.get("count"):
                rows.append([ds, k, v["unit"], a["count"], a.get("mean"), a.get("median"), a.get("min"), a.get("max"), a.get("sd"),
                             a.get("p05"), a.get("p25"), a.get("p75"), a.get("p95"), v.get("groups_with_value")])
        for k, v in (s.get("variables") or {}).items():
            a = v["all_observations"]
            if a.get("count"):
                rows.append([ds, k + " (source variable)", SRC_UNITS.get(k, ""), a["count"], a.get("mean"), a.get("median"), a.get("min"), a.get("max"), a.get("sd"),
                             a.get("p05"), a.get("p25"), a.get("p75"), a.get("p95"), s.get("groups_count")])
        if ds.startswith("mitbih"):
            dv = s["detector_validation_pooled"]
            rows.append([ds, "R-peak detector sensitivity (pooled)", "fraction", dv["reference_beats"], dv["sensitivity"], None, None, None, None, None, None, None, None, s["records_count"]])
            rows.append([ds, "R-peak detector positive predictivity (pooled)", "fraction", dv["true_positive"] + dv["false_positive"], dv["positive_predictivity"], None, None, None, None, None, None, None, None, s["records_count"]])
            for k in ("sdnn_ms", "rmssd_ms", "pnn50_pct"):
                a = s["hrv_from_reference_nn"][k]
                if a.get("count"):
                    rows.append([ds, "HRV " + k, "ms" if "ms" in k else "%", a["count"], a["mean"], a["median"], a["min"], a["max"], a["sd"], a["p05"], a["p25"], a["p75"], a["p95"], s["hrv_from_reference_nn"]["records_with_hrv"]])
        if ds.startswith("bidmc") and s.get("ecg_lead_ii"):
            e = s["ecg_lead_ii"]
            for k in ("sdnn_ms", "rmssd_ms", "abs_diff_ecg_hr_vs_monitor_hr_bpm"):
                a = e[k]
                if a.get("count"):
                    rows.append([ds, "ECG lead II " + k, "ms" if "ms" in k else "bpm", a["count"], a["mean"], a["median"], a["min"], a["max"], a.get("sd"), a["p05"], a["p25"], a["p75"], a["p95"], e["records_with_hrv"]])
        if ds.startswith("apnea"):
            for lab, key in (("minutes labelled apnea (A)", "minutes_apnea"), ("minutes labelled normal (N)", "minutes_normal"),
                             ("minutes with RR-interval features", "minutes_with_features")):
                rows.append([ds, lab, "minutes", s[key], None, None, None, None, None, None, None, None, None, s["records_count"]])
    write_table(ws, ["Dataset", "Feature", "Unit", "Count", "Mean", "Median", "Min", "Max", "SD", "P05", "P25", "P75", "P95", "Stays/records with value"], rows,
                {"Feature": 44})
    for row in ws.iter_rows(min_row=2, min_col=5, max_col=13):
        for c in row:
            if isinstance(c.value, float):
                c.number_format = "0.000"

    # 7 PROCESSING STATUS
    ws = wb.create_sheet(SHEETS[6])
    rows = []
    for ds, st in status.items():
        if ds.startswith("_"):
            continue
        rows.append([ds, st.get("processing_status"), st.get("reason", st.get("error", "")), "; ".join(st.get("outputs", []) or []),
                     "yes: python analysis/pipeline/process_physio.py " + ds, st.get("seconds"), st.get("processed_at_utc")])
    for d in reg:
        if d["id"] not in PROCESSED_AS:
            rows.append([d["id"], "SKIPPED", STATUS[d["id"]][1], "", "after access/licence/download is resolved", None, None])
    write_table(ws, ["Dataset", "Status", "Reason / error", "Output files (under ~/khacks-data/processed)", "Re-run", "Seconds", "Processed at (laptop clock, labelled UTC)"], rows,
                {"Output files (under ~/khacks-data/processed)": 80, "Reason / error": 50})

    # 8 UNRESOLVED ITEMS
    ws = wb.create_sheet(SHEETS[7])
    rows = [[d["id"], STATUS[d["id"]][0], STATUS[d["id"]][1]] for d in reg if STATUS[d["id"]][0] != "READY"]
    rows += [
        ["news2 (all datasets)", "NOT CALCULABLE", "No ACVPU consciousness and/or air-vs-oxygen flag in any processed dataset"],
        ["rox_index (vitaldb_subset)", "INTERPRETATION", "Inputs exist, but patients are anaesthetised/ventilated; ROX is defined for high-flow nasal oxygen only"],
        ["eicu_crd_demo temperature", "UNIT CONFIRMATION REQUIRED", "Values above 45 flagged as likely °F and excluded; not converted (per-value unit unknown)"],
        ["mimic_iv_demo temperature °C item", "UNIT CONFIRMATION REQUIRED", "°C item values above 45 flagged (likely °F typed in a °C item) and excluded"],
        ["challenge2019 FiO2", "UNIT CONFIRMATION REQUIRED", "Stored as 0–1 although documentation says %; dataset on LEGAL HOLD so not processed further"],
        ["ptbxl age", "CODED VALUE", "Age 300 is a de-identification code (>89 y); excluded from age statistics"],
        ["apnea_ecg headers", "UNITS NOT DECLARED", "Some headers give no units; SpO2 range consistent with %"],
        ["bidmc signals time column", "ROUNDED", "Time [s] is rounded; row index / 125 Hz used"],
        ["blood pressure in eicu/mimic", "ARTEFACTS", "Negative and >250 mmHg arterial values excluded by plausibility limits (counts in QC SUMMARY)"],
    ]
    write_table(ws, ["Item", "Status", "Detail"], rows, {"Detail": 100})

    # 9 PROVENANCE
    ws = wb.create_sheet(SHEETS[8])
    rows = []
    for name, m in sorted(manifests.items()):
        if not m or "files" not in m:
            continue
        h = hashlib.sha256(json.dumps([f.get("sha256") for f in m["files"]]).encode()).hexdigest()
        rows.append([name, m.get("source"), m.get("version", ""), m.get("licence", ""), m.get("retrieved_at_utc", ""),
                     m.get("file_count", m.get("files_count")), m.get("total_bytes"), m.get("checksum_source", m.get("checksum_basis", "")), h[:16]])
    scripts = ["analysis/features_v2.py", "analysis/ecg.py", "analysis/pipeline/process_physio.py", "analysis/pipeline/build_workbook.py",
               "data/scripts/fetch_pilot.py", "data/scripts/fetch_expansion.py", "data/scripts/fetch_vitaldb.py"]
    for s in scripts:
        p = ROOT / s
        rows.append([s, "project script", "", "", "", None, p.stat().st_size if p.exists() else None, "sha256 of the script file",
                     hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.exists() else "missing"])
    meta = status.get("_meta", {})
    rows.append(["software", f"python {platform.python_version()}; pipeline run with python {meta.get('python')}, pandas {meta.get('pandas')}, numpy {meta.get('numpy')}",
                 meta.get("pipeline_version"), "", now, None, None, meta.get("formula_version"), ""])
    write_table(ws, ["Item", "Source", "Version", "Licence", "Retrieved / generated", "Files", "Bytes", "Checksum basis", "SHA-256 (first 16 hex) of file-hash list / script"], rows,
                {"Source": 60, "Checksum basis": 40})

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    ver = verify(OUT, fa_counts, len(reg))
    (OUT.with_name(OUT.stem + "_verification.json")).write_text(json.dumps(ver, indent=2))
    print(json.dumps(ver, indent=1))
    return 0 if ver["ok"] else 1


ID_PAT = re.compile(r"\b(p\d{6}|\d{8,})\b|subject_id|stay_id|hadm_id|patientunitstayid|uniquepid", re.I)


def verify(path: Path, fa_counts: dict, n_reg: int) -> dict:
    wb = openpyxl.load_workbook(path, read_only=True)
    out = {"file": str(path).replace(str(Path.home()), "~"), "sheets": wb.sheetnames, "checks": {}}
    out["checks"]["nine_sheets_in_order"] = wb.sheetnames == SHEETS
    ws = wb["ALL 15 DATASETS"]
    vals = list(ws.iter_rows(values_only=True))
    out["checks"]["fifteen_dataset_rows"] = len(vals) - 1 == n_reg == 15
    out["checks"]["availability_values_valid"] = all(r[2] in {"READY", "DOWNLOADED", "ACCESS REQUIRED", "LEGAL HOLD", "UNAVAILABLE", "NOT DOWNLOADED"} for r in vals[1:])
    fa = list(wb["FEATURE AVAILABILITY"].iter_rows(values_only=True))
    out["checks"]["feature_header"] = list(fa[0]) == ["Dataset"] + FEATURES
    counted = {}
    for r in fa[1:]:
        for v in r[1:]:
            counted[v] = counted.get(v, 0) + 1
    out["checks"]["feature_counts_match_build"] = counted == fa_counts
    out["feature_status_counts"] = counted
    cs = list(wb["CALCULATED FEATURE SUMMARIES"].iter_rows(values_only=True))
    numeric_ok = all(isinstance(r[3], (int, float)) for r in cs[1:])
    out["checks"]["summary_counts_numeric"] = numeric_ok
    # summary totals equal the aggregate JSON counts
    mism = 0
    for r in cs[1:]:
        ds, feat, n = r[0], r[1], r[3]
        agg = load(PROC / "summaries" / f"{ds}_aggregate.json")
        if agg and feat in (agg.get("derived") or {}):
            mism += int(agg["derived"][feat]["all_values"]["count"] != n)
    out["checks"]["summary_totals_match_outputs"] = mism == 0
    # formulas in the catalogue agree with the code on a reference case
    import pandas as pd
    s, d, hr = pd.Series([120.0]), pd.Series([80.0]), pd.Series([90.0])
    out["checks"]["formulas_match_code"] = (fx.pulse_pressure(s, d)[0] == 40.0 and abs(fx.estimated_map(s, d)[0] - 93.3333) < 1e-3
                                            and fx.shock_index(hr, s)[0] == 0.75 and abs(fx.rox_index(pd.Series([94.0]), pd.Series([0.5]), pd.Series([25.0]))[0] - 7.52) < 1e-9)
    # units present for every derived row
    out["checks"]["units_present_for_derived"] = all(r[2] not in (None, "") for r in cs[1:] if "(source variable)" not in str(r[1]))
    # no identifiers anywhere
    bad = 0
    for name in wb.sheetnames:
        for row in wb[name].iter_rows(values_only=True):
            for v in row:
                if isinstance(v, str) and ID_PAT.search(v) and "pilot" not in v.lower() and not re.fullmatch(r"[0-9a-f]{16}", v):
                    bad += 1
    out["checks"]["no_identifiers"] = bad == 0
    out["identifier_like_cells"] = bad
    agg_ok = all(not find_violations(load(p)) for p in (PROC / "summaries").glob("*_aggregate.json"))
    out["checks"]["aggregate_inputs_pass_guard"] = agg_ok
    out["checks"] = {k: bool(v) for k, v in out["checks"].items()}
    out["ok"] = all(out["checks"].values())
    return out


if __name__ == "__main__":
    sys.exit(main())
