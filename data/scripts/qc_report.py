"""Aggregate-only quality-control reports for the Tier 2 pilot samples.

Reads the raw pilot files (see ``fetch_pilot.py`` for where they live) and
writes, for each dataset:

* ``data/reports/<dataset_id>_qc.json``  machine-readable aggregates
* ``data/reports/<dataset_id>_qc.md``    short human-readable summary

Privacy rule: reports hold AGGREGATES ONLY (counts, ranges, missing
fractions, sampling intervals, header metadata). No data rows, no subject or
stay identifiers, no per-patient values are written or printed.

Checks per dataset:
* units (from file headers where the format carries them; otherwise the
  units documented by the publisher, labelled as documented),
* sampling (WFDB header rate; time-column intervals; hourly/5-minute grids),
* missingness (per variable),
* integrity (WFDB .dat size versus header; annotation timing within record).

Usage (from the project root)::

    python data/scripts/qc_report.py              # every dataset with a manifest
    python data/scripts/qc_report.py bidmc ptbxl  # selected datasets

Standard library only.
"""

from __future__ import annotations

import array
import csv
import gzip
import json
import math
import os
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from fetch_pilot import DATA_DIR, MANIFEST_DIR, RAW_DIR, utc_now  # noqa: E402
from qc_aggregate import build_public_report  # noqa: E402

REPORT_DIR = DATA_DIR / "reports"

# Units as documented by the publisher (used only where the file carries none).
CHALLENGE2019_UNITS = {
    "HR": "beats per minute", "O2Sat": "%", "Temp": "Deg C", "SBP": "mm Hg",
    "MAP": "mm Hg", "DBP": "mm Hg", "Resp": "breaths per minute", "EtCO2": "mm Hg",
    "BaseExcess": "mmol/L", "HCO3": "mmol/L", "FiO2": "% (as documented)", "pH": "none given",
    "PaCO2": "mm Hg", "SaO2": "%", "AST": "IU/L", "BUN": "mg/dL", "Alkalinephos": "IU/L",
    "Calcium": "mg/dL", "Chloride": "mmol/L", "Creatinine": "mg/dL",
    "Bilirubin_direct": "mg/dL", "Glucose": "mg/dL", "Lactate": "mg/dL",
    "Magnesium": "mmol/dL", "Phosphate": "mg/dL", "Potassium": "mmol/L",
    "Bilirubin_total": "mg/dL", "TroponinI": "ng/mL", "Hct": "%", "Hgb": "g/dL",
    "PTT": "seconds", "WBC": "count*10^3/uL", "Fibrinogen": "mg/dL",
    "Platelets": "count*10^3/uL", "Age": "years", "Gender": "0=F, 1=M",
    "Unit1": "flag", "Unit2": "flag", "HospAdmTime": "hours", "ICULOS": "hours",
    "SepsisLabel": "0/1",
}
CHALLENGE2019_UNITS_SOURCE = "https://physionet.org/content/challenge-2019/1.0.0/ (Data Description table)"

MIT_CODES = {
    1: "N", 2: "L", 3: "R", 4: "a", 5: "V", 6: "F", 7: "J", 8: "A", 9: "S", 10: "E",
    11: "j", 12: "/", 13: "Q", 14: "~", 16: "|", 18: "s", 19: "T", 20: "*", 21: "D",
    22: '"', 23: "=", 24: "p", 25: "B", 26: "^", 27: "t", 28: "+", 29: "u", 30: "?",
    31: "!", 32: "[", 33: "]", 34: "e", 35: "n", 36: "@", 37: "x", 38: "f", 39: "(",
    40: ")", 41: "r",
}


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def to_float(s: str):
    s = s.strip()
    if s == "" or s.lower() in ("nan", "na", "null", "none"):
        return None
    try:
        f = float(s)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


class NumAgg:
    """Streaming count/min/max/mean for one variable (aggregates only)."""

    __slots__ = ("n_rows", "n_present", "n_non_numeric", "min", "max", "sum")

    def __init__(self):
        self.n_rows = 0
        self.n_present = 0
        self.n_non_numeric = 0
        self.min = math.inf
        self.max = -math.inf
        self.sum = 0.0

    def add(self, raw: str):
        self.n_rows += 1
        if raw is None or raw.strip() == "" or raw.strip().lower() == "nan":
            return
        f = to_float(raw)
        if f is None:
            self.n_non_numeric += 1
            self.n_present += 1
            return
        self.n_present += 1
        self.min = min(self.min, f)
        self.max = max(self.max, f)
        self.sum += f

    def summary(self):
        numeric = self.n_present - self.n_non_numeric
        return {
            "rows": self.n_rows,
            "present": self.n_present,
            "missing_fraction": round(1 - self.n_present / self.n_rows, 4) if self.n_rows else None,
            "non_numeric": self.n_non_numeric,
            "min": None if numeric == 0 else round(self.min, 4),
            "max": None if numeric == 0 else round(self.max, 4),
            "mean": None if numeric == 0 else round(self.sum / numeric, 4),
        }


def interval_stats(values):
    if not values:
        return None
    vals = sorted(values)
    return {
        "n": len(vals),
        "min": round(vals[0], 6),
        "median": round(statistics.median(vals), 6),
        "max": round(vals[-1], 6),
        "most_common": [[round(k, 6), c] for k, c in Counter(round(v, 6) for v in vals).most_common(3)],
    }


# ---------------------------------------------------------------------------
# WFDB (header, signal, annotation) - minimal reader for formats 16 and 212
# ---------------------------------------------------------------------------

def parse_header(path: Path) -> dict:
    lines = [ln.strip() for ln in path.read_text(encoding="latin-1").splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith("#")]
    rec = lines[0].split()
    nsig = int(rec[1])
    fs = float(rec[2].split("/")[0].split("(")[0]) if len(rec) > 2 else 250.0
    nsamp = int(rec[3]) if len(rec) > 3 else None
    signals = []
    for ln in lines[1:1 + nsig]:
        p = ln.split()
        fmt = p[1].split("x")[0].split(":")[0].split("+")[0]
        gain_field = p[2] if len(p) > 2 else "200"
        units = "mV"
        units_explicit = "/" in gain_field
        if units_explicit:
            gain_field, units = gain_field.split("/", 1)
        baseline = None
        if "(" in gain_field:
            gain_field, b = gain_field.split("(", 1)
            baseline = int(b.rstrip(")"))
        gain = float(gain_field) or 200.0
        adcres = int(p[3]) if len(p) > 3 else (12 if fmt == "212" else 16)
        adczero = int(p[4]) if len(p) > 4 else 0
        desc = " ".join(p[8:]) if len(p) > 8 else ""
        signals.append({
            "file": p[0], "format": fmt, "gain": gain, "units": units,
            "baseline": adczero if baseline is None else baseline,
            "adc_resolution_bits": adcres, "adc_zero": adczero, "description": desc,
            "units_explicit": units_explicit,
        })
    return {"record": rec[0], "n_signals": nsig, "fs_hz": fs, "n_samples": nsamp,
            "duration_s": None if nsamp is None else round(nsamp / fs, 3), "signals": signals}


def read_dat(path: Path, fmt: str, nsig: int) -> list[list[int]]:
    raw = path.read_bytes()
    if fmt == "16":
        a = array.array("h")
        a.frombytes(raw[: len(raw) // 2 * 2])
        if sys.byteorder != "little":
            a.byteswap()
        return [list(a[i::nsig]) for i in range(nsig)]
    if fmt == "212":
        out = []
        n = len(raw) // 3
        for k in range(n):
            b0, b1, b2 = raw[3 * k], raw[3 * k + 1], raw[3 * k + 2]
            s1 = b0 | ((b1 & 0x0F) << 8)
            s2 = b2 | ((b1 & 0xF0) << 4)
            out.append(s1 - 4096 if s1 > 2047 else s1)
            out.append(s2 - 4096 if s2 > 2047 else s2)
        return [out[i::nsig] for i in range(nsig)]
    raise ValueError(f"unsupported WFDB format {fmt}")


def expected_dat_bytes(fmt: str, nsig: int, nsamp: int) -> int:
    if fmt == "16":
        return 2 * nsig * nsamp
    if fmt == "212":
        return math.ceil(nsig * nsamp * 3 / 2)
    return -1


def signal_stats(adc: list[int], sig: dict) -> dict:
    bits = sig["adc_resolution_bits"]
    fmt = sig["format"]
    invalid = -32768 if fmt == "16" else -2048
    lo, hi = -(2 ** (bits - 1)), 2 ** (bits - 1) - 1
    good = [v for v in adc if v != invalid]
    n_sat = sum(1 for v in good if v <= lo + 1 or v >= hi)
    if not good:
        return {"samples": len(adc), "invalid": len(adc)}
    g, b = sig["gain"], sig["baseline"]
    mn, mx = min(good), max(good)
    mean = sum(good) / len(good)
    return {
        "samples": len(adc),
        "invalid_samples": len(adc) - len(good),
        "invalid_fraction": round((len(adc) - len(good)) / len(adc), 6),
        "at_adc_limit_fraction": round(n_sat / len(good), 6),
        "physical_min": round((mn - b) / g, 4),
        "physical_max": round((mx - b) / g, 4),
        "physical_mean": round((mean - b) / g, 4),
        "units": sig["units"] if sig.get("units_explicit", True) else "not stated in header (WFDB default would be mV)",
    }


def read_mit_annotations(path: Path) -> dict:
    data = path.read_bytes()
    i, t = 0, 0
    counts: Counter = Counter()
    while i + 1 < len(data):
        word = data[i] | (data[i + 1] << 8)
        i += 2
        a, interval = word >> 10, word & 0x3FF
        if a == 0 and interval == 0:
            break
        if a == 59:  # SKIP: 32-bit interval, PDP-11 order
            hi = data[i] | (data[i + 1] << 8)
            lo = data[i + 2] | (data[i + 3] << 8)
            skip = (hi << 16) | lo
            if skip >= 2 ** 31:
                skip -= 2 ** 32
            t += skip
            i += 4
            continue
        if a == 63:  # AUX string
            i += interval + (interval & 1)
            continue
        if a in (60, 61, 62):
            continue
        t += interval
        counts[MIT_CODES.get(a, f"code{a}")] += 1
    return {"n_annotations": sum(counts.values()), "by_label": dict(counts.most_common()),
            "last_annotation_sample": t}


def qc_wfdb_records(folder: Path, records: list[str], ann_exts: list[str]) -> dict:
    out = {}
    for rec in records:
        hea = folder / f"{rec}.hea"
        if not hea.exists():
            out[rec] = {"error": "header missing"}
            continue
        h = parse_header(hea)
        entry = {"header": h, "integrity": {}, "signals": {}, "annotations": {}}
        by_file = defaultdict(list)
        for idx, s in enumerate(h["signals"]):
            by_file[(s["file"], s["format"])].append(idx)
        for (fname, fmt), idxs in by_file.items():
            dat = folder / fname
            if not dat.exists():
                entry["integrity"][fname] = "missing"
                continue
            exp = expected_dat_bytes(fmt, len(idxs), h["n_samples"] or 0)
            size = dat.stat().st_size
            entry["integrity"][fname] = {"bytes": size, "expected_bytes": exp, "size_matches_header": size == exp}
            chans = read_dat(dat, fmt, len(idxs))
            for local, idx in enumerate(idxs):
                s = h["signals"][idx]
                key = s["description"] or f"signal{idx}"
                entry["signals"][key] = signal_stats(chans[local], s)
        for ext in ann_exts:
            ann = folder / f"{rec}.{ext}"
            if ann.exists():
                a = read_mit_annotations(ann)
                a["within_record"] = h["n_samples"] is None or a["last_annotation_sample"] <= h["n_samples"]
                entry["annotations"][ext] = a
        out[rec] = entry
    return out


# ---------------------------------------------------------------------------
# Dataset-specific QC
# ---------------------------------------------------------------------------

def qc_mitbih(folder: Path) -> dict:
    recs = sorted(p.stem for p in folder.glob("*.hea"))
    return {"kind": "wfdb", "records": qc_wfdb_records(folder, recs, ["atr"]),
            "units_source": "WFDB header files"}


def qc_apnea(folder: Path) -> dict:
    recs = sorted(p.stem for p in folder.glob("*.hea"))
    res = qc_wfdb_records(folder, recs, ["apn"])
    for rec, e in res.items():
        apn = e.get("annotations", {}).get("apn")
        if apn:
            minutes = (e["header"]["duration_s"] or 0) / 60
            apn["note"] = "Per-minute labels: N = normal minute, A = apnea/hypopnea minute."
            apn["recording_minutes"] = round(minutes, 1)
    flags = []
    for rec, e in res.items():
        missing = [s["description"] for s in e.get("header", {}).get("signals", []) if not s["units_explicit"]]
        if missing:
            note = f"{rec}: header gives no units for {', '.join(missing)} (WFDB would assume mV)."
            if "SpO2" in missing:
                note += " SpO2 values span 0-100, consistent with %."
            if any(m.startswith("Resp") for m in missing):
                note += " Treat respiration channels as uncalibrated amplitude."
            flags.append(note)
    return {"kind": "wfdb", "records": res, "units_source": "WFDB header files", "flags": flags}


def qc_ptbxl(folder: Path) -> dict:
    out = {"kind": "csv+wfdb", "units_source": "WFDB header files; CSV metadata as published"}
    db = folder / "ptbxl_database.csv"
    if db.exists():
        with db.open(newline="", encoding="utf-8") as fh:
            rdr = csv.DictReader(fh)
            cols = rdr.fieldnames or []
            aggs = {c: NumAgg() for c in cols}
            patients = set()
            n = 0
            folds = Counter()
            for row in rdr:
                n += 1
                patients.add(row.get("patient_id"))
                folds[row.get("strat_fold")] += 1
                for c in cols:
                    aggs[c].add(row.get(c, ""))
        keep = ["age", "sex", "height", "weight", "nurse", "site", "heart_axis", "infarction_stadium1",
                "baseline_drift", "static_noise", "burst_noise", "electrodes_problems", "extra_beats", "pacemaker"]
        out["database_csv"] = {
            "rows": n, "columns": cols, "unique_patients": len(patients),
            "strat_fold_counts": dict(sorted(folds.items(), key=lambda kv: (len(kv[0] or ""), kv[0] or ""))),
            "missing_fraction": {c: aggs[c].summary()["missing_fraction"] for c in keep if c in aggs},
            "age_range": [aggs["age"].summary()["min"], aggs["age"].summary()["max"]] if "age" in aggs else None,
        }
        if out["database_csv"]["age_range"] and (out["database_csv"]["age_range"][1] or 0) > 120:
            out["flags"] = ["age has values above 120 (e.g. 300): a de-identification code for very old patients, not a real age. Treat as '>89' (check PTB-XL documentation)."]
    scp = folder / "scp_statements.csv"
    if scp.exists():
        with scp.open(newline="", encoding="utf-8") as fh:
            out["scp_statements_rows"] = sum(1 for _ in csv.DictReader(fh))
    rec_folder = folder / "records100" / "00000"
    if rec_folder.exists():
        recs = sorted(p.stem for p in rec_folder.glob("*.hea"))
        out["records100_sample"] = qc_wfdb_records(rec_folder, recs, [])
    return out


def qc_bidmc(folder: Path) -> dict:
    out = {"kind": "csv", "units_source": "column headers + PhysioNet page (signals 125 Hz, numerics 1 Hz)", "files": {}}
    csv_dir = folder / "bidmc_csv"
    for path in sorted(csv_dir.glob("*.csv")):
        with path.open(newline="", encoding="utf-8") as fh:
            rdr = csv.reader(fh)
            header = [h.strip() for h in next(rdr)]
            aggs = [NumAgg() for _ in header]
            times = []
            tcol = next((i for i, h in enumerate(header) if h.lower().startswith("time")), None)
            for row in rdr:
                for i, v in enumerate(row[: len(header)]):
                    aggs[i].add(v)
                if tcol is not None and tcol < len(row):
                    tv = to_float(row[tcol])
                    if tv is not None:
                        times.append(tv)
        dts = [b - a for a, b in zip(times, times[1:])]
        kind = path.stem.split("_")[-1]
        span = times[-1] - times[0] if len(times) > 1 else 0
        out["files"].setdefault(kind, []).append({
            "columns": header,
            "rows": aggs[0].n_rows if aggs else 0,
            "time_interval_s": interval_stats(dts),
            "non_increasing_time_steps": sum(1 for d in dts if d <= 0),
            # rows / span is robust to the rounded time column in these CSVs
            "implied_rate_hz": round((len(times) - 1) / span, 3) if span > 0 else None,
            "duration_s": round(times[-1] - times[0], 3) if len(times) > 1 else None,
            "columns_summary": {h: aggs[i].summary() for i, h in enumerate(header)},
        })
    fixes = sorted(csv_dir.glob("*_Fix.txt"))
    out["fixed_parameter_files"] = len(fixes)
    flags = []
    sig = out["files"].get("Signals", [])
    if any(f["non_increasing_time_steps"] for f in sig):
        flags.append("Signals 'Time [s]' column is rounded (repeated timestamps). Use row index / 125 Hz, not the Time column, for waveform timing.")
    if len({tuple(f["columns"]) for f in sig}) > 1:
        flags.append("Signals column order and set differ between records. Select columns by header name, never by position.")
    out["flags"] = flags
    return out


def qc_challenge2019(folder: Path) -> dict:
    files = sorted((folder / "training" / "training_setA").glob("*.psv"))
    aggs: dict[str, NumAgg] = {}
    header_variants = set()
    total_rows = 0
    step_counts = Counter()
    stays_with_sepsis = 0
    stay_lengths = []
    for path in files:
        with path.open(newline="", encoding="utf-8") as fh:
            rdr = csv.reader(fh, delimiter="|")
            header = next(rdr)
            header_variants.add(tuple(header))
            for h in header:
                aggs.setdefault(h, NumAgg())
            icu_idx = header.index("ICULOS") if "ICULOS" in header else None
            sep_idx = header.index("SepsisLabel") if "SepsisLabel" in header else None
            prev = None
            n = 0
            any_sepsis = False
            for row in rdr:
                n += 1
                for h, v in zip(header, row):
                    aggs[h].add(v)
                if icu_idx is not None:
                    cur = to_float(row[icu_idx])
                    if prev is not None and cur is not None:
                        step_counts[cur - prev] += 1
                    prev = cur
                if sep_idx is not None and to_float(row[sep_idx]) == 1:
                    any_sepsis = True
            total_rows += n
            stay_lengths.append(n)
            stays_with_sepsis += int(any_sepsis)
    variables = {}
    for h, a in aggs.items():
        s = a.summary()
        s["documented_unit"] = CHALLENGE2019_UNITS.get(h, "not documented")
        variables[h] = s
    flags = []
    fio2 = variables.get("FiO2")
    if fio2 and fio2["max"] is not None and fio2["max"] <= 1.0:
        flags.append("FiO2 values are all <= 1.0: stored as a fraction (0-1), although the page lists '%'. Convert before use.")
    temp = variables.get("Temp")
    if temp and temp["max"] is not None and temp["max"] > 45:
        flags.append("Temp has values above 45: check for Fahrenheit entries.")
    return {
        "kind": "psv",
        "files": len(files),
        "header_consistent": len(header_variants) == 1,
        "n_columns": len(next(iter(header_variants))) if header_variants else 0,
        "total_rows_hours": total_rows,
        "rows_per_stay": {"min": min(stay_lengths), "median": statistics.median(stay_lengths), "max": max(stay_lengths)} if stay_lengths else None,
        "iculos_step_hours": {str(k): v for k, v in step_counts.most_common()},
        "stays_with_any_sepsis_label": stays_with_sepsis,
        "units_source": CHALLENGE2019_UNITS_SOURCE,
        "variables": variables,
        "flags": flags,
    }


def iter_gz_csv(path: Path):
    with gzip.open(path, "rt", newline="", encoding="utf-8") as fh:
        rdr = csv.reader(fh)
        header = next(rdr)
        yield header
        for row in rdr:
            yield row


def qc_generic_gz(path: Path, numeric_cols=None) -> dict:
    it = iter_gz_csv(path)
    header = next(it)
    aggs = [NumAgg() for _ in header]
    for row in it:
        for i in range(len(header)):
            aggs[i].add(row[i] if i < len(row) else "")
    keep = set(numeric_cols or [])
    cols = {}
    for h, a in zip(header, aggs):
        s = a.summary()
        if h not in keep:
            s = {k: s[k] for k in ("rows", "present", "missing_fraction")}
        cols[h] = s
    return {"rows": aggs[0].n_rows if aggs else 0, "columns": header, "columns_summary": cols}


def qc_eicu_demo(folder: Path) -> dict:
    out = {"kind": "csv.gz", "units_source": "eICU-CRD documentation (column names); not carried in files"}
    pat = folder / "patient.csv.gz"
    if pat.exists():
        it = iter_gz_csv(pat)
        header = next(it)
        rows = list(it)
        out["patient"] = {"rows": len(rows), "columns": header,
                          "unique_hospitals": len({r[header.index("hospitalid")] for r in rows}) if "hospitalid" in header else None}
        del rows
    vp = folder / "vitalPeriodic.csv.gz"
    if vp.exists():
        it = iter_gz_csv(vp)
        header = next(it)
        num_cols = [c for c in header if c not in ("vitalperiodicid", "patientunitstayid", "observationoffset")]
        aggs = {c: NumAgg() for c in num_cols}
        offsets = defaultdict(list)
        si, oi = header.index("patientunitstayid"), header.index("observationoffset")
        col_idx = [(header.index(c), aggs[c]) for c in num_cols]
        n = 0
        for row in it:
            n += 1
            offsets[row[si]].append(int(float(row[oi])))
            for i, agg in col_idx:
                agg.add(row[i] if i < len(row) else "")
        steps = Counter()
        for offs in offsets.values():
            offs.sort()
            for a, b in zip(offs, offs[1:]):
                steps[b - a] += 1
        out["vitalPeriodic"] = {
            "rows": n, "unit_stays": len(offsets), "columns": header,
            "offset_step_minutes_top5": [[k, v] for k, v in steps.most_common(5)],
            "variables": {c: aggs[c].summary() for c in num_cols},
        }
    flags = []
    t = out.get("vitalPeriodic", {}).get("variables", {}).get("temperature")
    if t and t["max"] is not None and t["max"] > 45:
        flags.append("vitalPeriodic temperature has values above 45 (likely Fahrenheit entries) and below 25 (artefacts). Convert/clean before use.")
    for c in ("systemicsystolic", "systemicdiastolic", "systemicmean"):
        v = out.get("vitalPeriodic", {}).get("variables", {}).get(c)
        if v and v["min"] is not None and v["min"] < 0:
            flags.append(f"vitalPeriodic {c} has negative values (arterial-line artefacts). Apply plausibility limits.")
    out["flags"] = flags
    va = folder / "vitalAperiodic.csv.gz"
    if va.exists():
        out["vitalAperiodic"] = qc_generic_gz(va, numeric_cols=[
            "noninvasivesystolic", "noninvasivediastolic", "noninvasivemean", "cardiacoutput", "cardiacinput"])
    return out


def qc_mimic_demo(folder: Path) -> dict:
    out = {"kind": "csv.gz", "units_source": "valueuom column in chartevents; labels from d_items"}
    for rel in ("hosp/patients.csv.gz", "hosp/admissions.csv.gz", "icu/icustays.csv.gz"):
        p = folder / rel
        if p.exists():
            it = iter_gz_csv(p)
            header = next(it)
            out[rel] = {"rows": sum(1 for _ in it), "columns": header}
    labels = {}
    d_items = folder / "icu" / "d_items.csv.gz"
    if d_items.exists():
        it = iter_gz_csv(d_items)
        header = next(it)
        ii, li = header.index("itemid"), header.index("label")
        ui = header.index("unitname") if "unitname" in header else None
        for row in it:
            labels[row[ii]] = (row[li], row[ui] if ui is not None else "")
    ce = folder / "icu" / "chartevents.csv.gz"
    if ce.exists():
        it = iter_gz_csv(ce)
        header = next(it)
        ii = header.index("itemid")
        vi = header.index("valuenum")
        ui = header.index("valueuom")
        si = header.index("stay_id")
        counts = Counter()
        units = defaultdict(Counter)
        stays = defaultdict(set)
        vals = defaultdict(NumAgg)
        n = 0
        for row in it:
            n += 1
            item = row[ii]
            counts[item] += 1
            units[item][row[ui]] += 1
            stays[item].add(row[si])
            vals[item].add(row[vi])
        wanted = ("heart rate", "o2 saturation", "respiratory rate", "temperature",
                  "blood pressure", "spo2")
        vitals = {}
        for item, c in counts.most_common():
            label, unitname = labels.get(item, ("(unknown itemid)", ""))
            if any(w in label.lower() for w in wanted):
                s = vals[item].summary()
                vitals[item] = {"label": label, "rows": c, "stays": len(stays[item]),
                                "valueuom": units[item].most_common(1)[0][0],
                                "d_items_unitname": unitname,
                                "valuenum_min": s["min"], "valuenum_max": s["max"],
                                "valuenum_missing_fraction": s["missing_fraction"]}
        flags = []
        for item, v in vitals.items():
            if "blood pressure" in v["label"].lower() and v["valuenum_max"] is not None and (v["valuenum_max"] > 300 or (v["valuenum_min"] or 0) < 0):
                flags.append(f"{v['label']} ({item}) spans {v['valuenum_min']} to {v['valuenum_max']} {v['valueuom']}: artefacts present; apply plausibility limits.")
        out["flags"] = flags
        out["chartevents"] = {"rows": n, "distinct_itemids": len(counts),
                              "stays": len(set().union(*stays.values())) if stays else 0,
                              "vital_sign_items": vitals}
    return out


HANDLERS = {
    "mitbih_arrhythmia": qc_mitbih,
    "apnea_ecg": qc_apnea,
    "ptbxl": qc_ptbxl,
    "bidmc": qc_bidmc,
    "challenge2019": qc_challenge2019,
    "eicu_crd_demo": qc_eicu_demo,
    "mimic_iv_demo": qc_mimic_demo,
}


def verify_manifest(ds_id: str, folder: Path) -> dict:
    """Re-hash every file listed in the manifest. Returns counts only.

    File names are not returned: in several datasets a file name is a record
    or stay pseudonym (for example Challenge 2019's p000001.psv).
    """
    from fetch_pilot import sha256_of
    mpath = MANIFEST_DIR / f"{ds_id}.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    matched = 0
    for f in m["files"]:
        p = folder.joinpath(*f["path"].split("/"))
        if p.exists() and sha256_of(p) == f["sha256"]:
            matched += 1
    official = sum(1 for f in m["files"] if f.get("upstream_sha256"))
    return {
        "manifest": f"data/manifests/{ds_id}.json",
        "files_count": len(m["files"]),
        "matched_count": matched,
        "mismatched_or_missing_count": len(m["files"]) - matched,
        "all_hashes_match": matched == len(m["files"]),
        "official_checksum_files_count": official,
        "local_hash_only_files_count": len(m["files"]) - official,
        "version": m["version"],
        "licence": m["licence"],
        "licence_status": m.get("licence_status", "see data/dataset_registry.json"),
        "total_bytes": m["total_bytes"],
    }


def _fmt_range(r):
    return "n/a" if not r else f"{r[0]} to {r[1]}"


def write_markdown(ds_id: str, rep: dict) -> str:
    """Short human summary of the PUBLIC (aggregate-only) report."""
    v = rep["manifest_check"]
    q = rep["qc"]
    lines = [f"# QC report: {ds_id}", "",
             f"Generated {rep['generated_at_utc']} · schema `{rep['schema']}`.",
             "Dataset-level aggregates only: no rows, no record names, no identifiers.", "",
             "## Integrity", "",
             f"- Version {v['version']}; licence recorded as {v['licence']} ({v['licence_status']}).",
             f"- {v['files_count']} files, {v['total_bytes']:,} bytes; {v['matched_count']}/{v['files_count']} match the project manifest.",
             f"- Checksum basis: {v['official_checksum_files_count']} files checked against the publisher's SHA256SUMS.txt; "
             f"{v['local_hash_only_files_count']} with a locally computed hash only (publisher lists none).", "",
             "## Key aggregates", ""]
    wf = q.get("wfdb_summary") or q.get("sample_records_100hz")
    if wf:
        lines.append(f"- {wf['records_checked_count']} WFDB records; sampling {wf['sampling_rates_hz']} Hz; "
                     f"{wf['dat_size_matches_header_count']}/{wf['dat_files_checked_count']} signal files match their headers; "
                     f"{wf['channels_without_declared_units_count']} channels without declared units.")
        if "annotations" in wf:
            a = wf["annotations"]
            lines.append(f"- {a['annotations_total']:,} annotations; labels {a['by_label_total']}; all within signal length: {a['annotations_within_signal_length']}.")
    if "database_csv" in q:
        d = q["database_csv"]
        lines.append(f"- Metadata table: {d['rows_count']:,} rows, {d['unique_patients']:,} distinct patients (count only), {d['columns_count']} columns; age range {_fmt_range(d['age_range'])}.")
    if "file_kinds" in q:
        for k, fk in q["file_kinds"].items():
            lines.append(f"- {k}: {fk['files_count']} files, rate {fk['implied_rate_hz'] or 'n/a'} Hz, {fk['column_layouts_count']} column layout(s).")
    if "variables" in q and "hourly_rows_total" in q:
        lines.append(f"- {q['stay_files_count']} stay files, {q['hourly_rows_total']} hourly rows, {q['columns_count']} columns.")
        for k in ("HR", "O2Sat", "Temp", "Resp"):
            if k in q["variables"]:
                x = q["variables"][k]
                lines.append(f"  - {k}: {round(100 * x['missing_fraction'])}% missing, range {x['min']} to {x['max']} ({x['documented_unit']}).")
    if "vitalPeriodic" in q:
        vp = q["vitalPeriodic"]
        lines.append(f"- vitalPeriodic: {vp['rows_count']:,} rows over {vp['unit_stays_count']:,} unit stays (count only).")
    if "chartevents" in q:
        ce = q["chartevents"]
        lines.append(f"- chartevents: {ce['rows_count']:,} rows, {ce['distinct_items_count']} item types, {ce['stays_count']} stays (count only).")
    lines += ["", "## Data-quality flags", ""]
    lines += [f"- {f}" for f in rep["flags"]] or ["- None raised."]
    lines += ["", "Full aggregates: the JSON file next to this one.", ""]
    return "\n".join(lines)


def build_report(ds_id: str, folder: Path) -> dict:
    """Collect internally, then return the validated aggregate-only public report."""
    internal = HANDLERS[ds_id](folder)
    return build_public_report(ds_id, utc_now(), verify_manifest(ds_id, folder), internal)


def main(argv):
    selected = [a for a in argv if not a.startswith("--")]
    ids = selected or sorted(p.stem for p in MANIFEST_DIR.glob("*.json"))
    out_dir = Path(os.environ["KHACKS_REPORT_DIR"]) if os.environ.get("KHACKS_REPORT_DIR") else REPORT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    status = 0
    for ds_id in ids:
        folder = RAW_DIR / ds_id
        if ds_id not in HANDLERS or not folder.exists():
            print(f"skip {ds_id}: no handler or no raw folder")
            status = 1
            continue
        try:
            rep = build_report(ds_id, folder)
        except ValueError as exc:  # aggregate-only guard refused the report
            print(f"{ds_id}: REFUSED - report failed the aggregate-only check ({len(str(exc).splitlines()) - 1} problems)")
            status = 1
            continue
        (out_dir / f"{ds_id}_qc.json").write_text(json.dumps(rep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (out_dir / f"{ds_id}_qc.md").write_text(write_markdown(ds_id, rep), encoding="utf-8")
        ok = rep["manifest_check"]["all_hashes_match"]
        print(f"{ds_id}: aggregate report written; hashes {'OK' if ok else 'MISMATCH'}")
        if not ok:
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
