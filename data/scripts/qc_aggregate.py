"""Dataset-level aggregation and the aggregate-only guard for QC reports.

``qc_report.py`` first collects detailed statistics per record or per file
(needed to compute things such as "do all .dat files match their headers").
Those internal structures are NEVER written to disk. This module turns them
into a public, dataset-level report and then checks that report with
:func:`find_violations` before anything is saved.

What a public report may contain
--------------------------------
Counts, totals, pooled ranges/means, missing fractions, sampling-rate sets,
unit and encoding warnings, dataset-level metadata, column counts.

What it may never contain (checked recursively by ``find_violations``)
---------------------------------------------------------------------
* identifier-like keys (``subject_id``, ``patientunitstayid``, ``record``...)
  unless the value is a plain count (``unique_patients: 18869``);
* per-record or per-file collections: any list containing objects, any list
  longer than ``MAX_LIST_LEN``, any purely numeric dict key (record names
  such as ``"100"`` or item codes must be prefixed, e.g. ``itemid_220045``);
* strings that look like record or file identifiers (``p000001``,
  ``00001_lr``, ``a01r``, ``bidmc_01``, ``something.psv``/``.dat``/``.hea``);
* WFDB ``header`` blocks.

Standard library only.
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict

SCHEMA = "khacks-qc-aggregate/2"
MAX_LIST_LEN = 60

# Key names that denote identifiers or record-level structures.
_ID_KEY = re.compile(
    r"(^|_)(subject|hadm|stay|patient|patientunitstay|patienthealthsystemstay|uniquepid|"
    r"visit|record|records|filename|file_name|path|paths|header|headers|rows_data|row)"
    r"(_?ids?|_?names?)?$|^(id|ids)$|_id$",
    re.IGNORECASE,
)
# Count-style keys are allowed even if they mention an identifier concept.
_COUNT_KEY = re.compile(r"^(unique_|n_|count_|total_)|(_count|_counts|_total)$", re.IGNORECASE)

# Strings that look like individual record or file identifiers.
_ID_VALUE = [
    re.compile(r"^p\d{6}(\.psv)?$", re.IGNORECASE),            # Challenge 2019 stay files
    re.compile(r"^\d{5}_(lr|hr)$", re.IGNORECASE),              # PTB-XL record names
    re.compile(r"^[abcx]\d{2}r?$", re.IGNORECASE),              # Apnea-ECG record names
    re.compile(r"^bidmc_\d{2}", re.IGNORECASE),                 # BIDMC record names
    re.compile(r"\.(psv|dat|hea|atr|apn|qrs|mat)$", re.IGNORECASE),  # record-level files
    re.compile(r"^\d{3,}$"),                                    # bare numeric names/IDs
]

ALLOWED_TOP_KEYS = {"schema", "dataset_id", "generated_at_utc", "manifest_check", "qc", "flags"}
# Dataset-level metadata keys that are not identifiers of people or records.
SAFE_KEYS = {"dataset_id"}
# Any key naming a person/record concept may only hold a number or an object of
# aggregates - never a string or a list (which is how ID values would leak).
_CONCEPT = re.compile(r"patient|subject|stay|hadm|visit|record|uniquepid|ecg_id", re.IGNORECASE)


# ---------------------------------------------------------------------------
# The guard
# ---------------------------------------------------------------------------

def find_violations(obj, path: str = "$") -> list[str]:
    """Return a list of human-readable violations (empty list = aggregate-only).

    Messages name the JSON path and the rule, never the offending value, so
    running the check cannot itself leak an identifier.
    """
    out: list[str] = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            kpath = f"{path}.{key}"
            if not isinstance(key, str):
                out.append(f"{kpath}: non-string key")
                continue
            if re.fullmatch(r"-?\d+(\.\d+)?", key):
                out.append(f"{path}: purely numeric key (looks like a record or item identifier)")
            if _looks_like_id_value(key):
                out.append(f"{path}: key looks like a record/file identifier")
            if key in SAFE_KEYS:
                pass
            elif _ID_KEY.search(key):
                if not (_COUNT_KEY.search(key) and isinstance(value, int) and not isinstance(value, bool)):
                    out.append(f"{kpath}: identifier-like key")
            elif _CONCEPT.search(key) and isinstance(value, (str, list, bool)):
                out.append(f"{kpath}: key names a person/record concept but holds a {type(value).__name__}")
            out.extend(find_violations(value, kpath))
    elif isinstance(obj, list):
        if len(obj) > MAX_LIST_LEN:
            out.append(f"{path}: list longer than {MAX_LIST_LEN} (looks like row or record data)")
        for i, item in enumerate(obj):
            if isinstance(item, dict):
                out.append(f"{path}[{i}]: object inside a list (per-record/per-file collection)")
            else:
                out.extend(find_violations(item, f"{path}[{i}]"))
    elif isinstance(obj, str):
        if _looks_like_id_value(obj):
            out.append(f"{path}: string looks like a record/file identifier")
    return out


def _looks_like_id_value(s: str) -> bool:
    if any(rx.search(s) for rx in _ID_VALUE):
        return True
    # Free text (flags, notes): check each token against the record-name
    # patterns too, so "a01r: ..." cannot slip through inside a sentence.
    # Bare numbers are allowed inside text (ranges such as "-23 to 801").
    for token in re.findall(r"[A-Za-z0-9_.]+", s):
        token = token.rstrip(".")
        if token != s and any(rx.search(token) for rx in _ID_VALUE[:5]):
            return True
    return False


def assert_aggregate_only(report: dict) -> None:
    extra = set(report) - ALLOWED_TOP_KEYS
    problems = [f"$: unexpected top-level key(s) {sorted(extra)}"] if extra else []
    problems += find_violations(report)
    if problems:
        raise ValueError("Report is not aggregate-only:\n  " + "\n  ".join(problems[:20]))


# ---------------------------------------------------------------------------
# Small pooling helpers
# ---------------------------------------------------------------------------

def _rng(values):
    vals = [v for v in values if v is not None]
    return [min(vals), max(vals)] if vals else None


def _dist(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    return {"min": vals[0], "median": statistics.median(vals), "max": vals[-1]}


def _pool_numagg(summaries: list[dict]) -> dict:
    """Pool NumAgg.summary() dicts from several files into one."""
    rows = sum(s["rows"] for s in summaries)
    present = sum(s["present"] for s in summaries)
    numeric = [s for s in summaries if s.get("mean") is not None]
    n_num = sum(s["present"] - s.get("non_numeric", 0) for s in numeric)
    mean = (sum(s["mean"] * (s["present"] - s.get("non_numeric", 0)) for s in numeric) / n_num) if n_num else None
    return {
        "rows_total": rows,
        "missing_fraction": round(1 - present / rows, 4) if rows else None,
        "min": min((s["min"] for s in numeric), default=None),
        "max": max((s["max"] for s in numeric), default=None),
        "mean": round(mean, 4) if mean is not None else None,
    }


def _pairs(counter: dict) -> list[list]:
    """Turn {value: count} into [[value, count], ...] (no numeric dict keys)."""
    out = []
    for k, v in counter.items():
        try:
            k2 = float(k)
            k2 = int(k2) if k2.is_integer() else k2
        except (TypeError, ValueError):
            k2 = k
        out.append([k2, v])
    return out


# ---------------------------------------------------------------------------
# WFDB pooling (MIT-BIH, Apnea-ECG, PTB-XL sample records)
# ---------------------------------------------------------------------------

def aggregate_wfdb(records: dict, ann_ext: str | None) -> dict:
    """Pool per-record WFDB results into dataset-level figures."""
    recs = [r for r in records.values() if "header" in r]
    headers = [r["header"] for r in recs]
    integrity = [i for r in recs for i in r["integrity"].values() if isinstance(i, dict)]
    by_signal: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        for name, s in r["signals"].items():
            by_signal[name].append(s)
    units = Counter()
    units_missing = 0
    formats = Counter()
    for h in headers:
        for s in h["signals"]:
            formats[s["format"]] += 1
            if s.get("units_explicit", True):
                units[s["units"]] += 1
            else:
                units_missing += 1
    signals = {}
    for name, stats in sorted(by_signal.items()):
        samples = sum(s.get("samples", 0) for s in stats)
        invalid = sum(s.get("invalid_samples", s.get("invalid", 0)) for s in stats)
        signals[name] = {
            "channels": len(stats),
            "samples_total": samples,
            "invalid_fraction": round(invalid / samples, 6) if samples else None,
            "physical_range": _rng([s.get("physical_min") for s in stats] + [s.get("physical_max") for s in stats]),
            "units": sorted({s.get("units", "n/a") for s in stats}),
        }
    out = {
        "records_checked_count": len(recs),
        "sampling_rates_hz": sorted({h["fs_hz"] for h in headers}),
        "signal_count_distribution": _dist([h["n_signals"] for h in headers]),
        "duration_s": _dist([h["duration_s"] for h in headers]),
        "storage_formats": {f"format_{k}": v for k, v in formats.items()},
        "declared_units": dict(units),
        "channels_without_declared_units_count": units_missing,
        "dat_size_matches_header_count": sum(1 for i in integrity if i["size_matches_header"]),
        "dat_files_checked_count": len(integrity),
        "signal_types": signals,
    }
    if ann_ext:
        anns = [r["annotations"][ann_ext] for r in recs if ann_ext in r.get("annotations", {})]
        labels = Counter()
        for a in anns:
            labels.update(a["by_label"])
        out["annotations"] = {
            "annotation_files_count": len(anns),
            "annotations_total": sum(a["n_annotations"] for a in anns),
            "by_label_total": dict(labels.most_common()),
            "annotations_within_signal_length": all(a["within_record"] for a in anns),
        }
    return out


# ---------------------------------------------------------------------------
# Per-dataset public builders. Input: the internal dict from qc_report.
# ---------------------------------------------------------------------------

def public_mitbih(q: dict) -> dict:
    return {"kind": "wfdb", "units_source": q["units_source"],
            "wfdb_summary": aggregate_wfdb(q["records"], "atr"), "flags": q.get("flags", [])}


def public_apnea(q: dict) -> dict:
    agg = aggregate_wfdb(q["records"], "apn")
    minutes = [r["annotations"]["apn"].get("recording_minutes") for r in q["records"].values()
               if "apn" in r.get("annotations", {})]
    if "annotations" in agg:
        agg["annotations"]["note"] = "Per-minute labels: N = normal minute, A = apnoea/hypopnoea minute."
        agg["annotations"]["recording_minutes"] = _dist(minutes)
    return {"kind": "wfdb", "units_source": q["units_source"], "wfdb_summary": agg,
            "flags": q.get("flags", [])}


def public_ptbxl(q: dict) -> dict:
    out = {"kind": "csv+wfdb", "units_source": q["units_source"], "flags": q.get("flags", [])}
    db = q.get("database_csv")
    if db:
        id_cols = [c for c in db["columns"] if _ID_KEY.search(c) or c.endswith("_id")]
        out["database_csv"] = {
            "rows_count": db["rows"],
            "unique_patients": db["unique_patients"],
            "columns_count": len(db["columns"]),
            "identifier_columns_count": len(id_cols),
            "strat_folds": _pairs(db["strat_fold_counts"]),
            "missing_fraction": db["missing_fraction"],
            "age_range": db["age_range"],
        }
    if "scp_statements_rows" in q:
        out["scp_statements_count"] = q["scp_statements_rows"]
    if "records100_sample" in q:
        out["sample_records_100hz"] = aggregate_wfdb(q["records100_sample"], None)
    return out


def public_bidmc(q: dict) -> dict:
    kinds = {}
    for kind, files in q["files"].items():
        col_sets = [tuple(f["columns"]) for f in files]
        all_cols = sorted({c for cs in col_sets for c in cs})
        pooled = {}
        for c in all_cols:
            sums = [f["columns_summary"][c] for f in files if c in f["columns_summary"]]
            p = _pool_numagg(sums)
            p["present_in_files_count"] = len(sums)
            pooled[c] = p
        kinds[kind] = {
            "files_count": len(files),
            "rows_per_file": _dist([f["rows"] for f in files]),
            "implied_rate_hz": sorted({f["implied_rate_hz"] for f in files if f["implied_rate_hz"]}),
            "duration_s": _dist([f["duration_s"] for f in files]),
            "column_layouts_count": len(set(col_sets)),
            "non_increasing_time_steps_total": sum(f.get("non_increasing_time_steps", 0) for f in files),
            "columns": pooled,
        }
    return {"kind": "csv", "units_source": q["units_source"], "file_kinds": kinds,
            "fixed_parameter_files_count": q.get("fixed_parameter_files", 0), "flags": q.get("flags", [])}


def public_challenge(q: dict) -> dict:
    return {
        "kind": "psv",
        "units_source": q["units_source"],
        "stay_files_count": q["files"],
        "header_consistent": q["header_consistent"],
        "columns_count": q["n_columns"],
        "hourly_rows_total": q["total_rows_hours"],
        "stay_length_hours": q["rows_per_stay"],
        "iculos_step_hours": _pairs(q["iculos_step_hours"]),
        "stays_with_any_sepsis_label_count": q["stays_with_any_sepsis_label"],
        "variables": q["variables"],
        "flags": q.get("flags", []),
    }


def _strip_ids_from_columns(summary: dict) -> tuple[dict, int]:
    kept = {k: v for k, v in summary.items() if not (_ID_KEY.search(k) or k.endswith("id"))}
    return kept, len(summary) - len(kept)


def public_eicu(q: dict) -> dict:
    out = {"kind": "csv.gz", "units_source": q["units_source"], "flags": q.get("flags", [])}
    if "patient" in q:
        out["patient_table"] = {"rows_count": q["patient"]["rows"],
                                "columns_count": len(q["patient"]["columns"]),
                                "hospitals_count": q["patient"]["unique_hospitals"]}
    if "vitalPeriodic" in q:
        vp = q["vitalPeriodic"]
        out["vitalPeriodic"] = {
            "rows_count": vp["rows"],
            "unit_stays_count": vp["unit_stays"],
            "columns_count": len(vp["columns"]),
            "offset_step_minutes_top5": vp["offset_step_minutes_top5"],
            "variables": vp["variables"],
        }
    if "vitalAperiodic" in q:
        va = q["vitalAperiodic"]
        cols, dropped = _strip_ids_from_columns(va["columns_summary"])
        out["vitalAperiodic"] = {"rows_count": va["rows"], "columns_count": len(va["columns"]),
                                 "identifier_columns_omitted_count": dropped, "variables": cols}
    return out


def public_mimic(q: dict) -> dict:
    out = {"kind": "csv.gz", "units_source": q["units_source"], "flags": q.get("flags", []), "tables": {}}
    for rel in ("hosp/patients.csv.gz", "hosp/admissions.csv.gz", "icu/icustays.csv.gz"):
        if rel in q:
            name = rel.split("/")[-1].replace(".csv.gz", "")
            out["tables"][name] = {"rows_count": q[rel]["rows"], "columns_count": len(q[rel]["columns"])}
    ce = q.get("chartevents")
    if ce:
        out["chartevents"] = {
            "rows_count": ce["rows"],
            "distinct_items_count": ce["distinct_itemids"],
            "stays_count": ce["stays"],
            "vital_sign_items": {f"itemid_{k}": v for k, v in ce["vital_sign_items"].items()},
        }
    return out


PUBLIC = {
    "mitbih_arrhythmia": public_mitbih,
    "apnea_ecg": public_apnea,
    "ptbxl": public_ptbxl,
    "bidmc": public_bidmc,
    "challenge2019": public_challenge,
    "eicu_crd_demo": public_eicu,
    "mimic_iv_demo": public_mimic,
}


def _strip_record_names(flag: str) -> str:
    """Flags were written per record ("a01r: ..."); keep the finding, drop the name."""
    m = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", flag)
    if m and any(rx.search(m.group(1)) for rx in _ID_VALUE):
        return "One or more records: " + m.group(2)
    return flag


def build_public_report(ds_id: str, generated_at: str, manifest_check: dict, internal_qc: dict) -> dict:
    qc = PUBLIC[ds_id](internal_qc)
    flags = [_strip_record_names(f) for f in qc.pop("flags", [])]
    # Deduplicate flags after record names were removed.
    seen, uniq = set(), []
    for f in flags:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    report = {"schema": SCHEMA, "dataset_id": ds_id, "generated_at_utc": generated_at,
              "manifest_check": manifest_check, "qc": qc, "flags": uniq}
    assert_aggregate_only(report)
    return report
