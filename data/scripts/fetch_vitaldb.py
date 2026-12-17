"""VitalDB: metadata coverage count + a reproducible numeric-track subset.

VitalDB (Seoul National University Hospital) is open access under CC BY 4.0
(https://vitaldb.net). This script uses the official ``vitaldb`` Python
package / API (api.vitaldb.net). Runs on the team laptop only:

    venv\\Scripts\\python.exe data\\scripts\\fetch_vitaldb.py [n_cases]

1. Track-coverage count across ALL cases (metadata only, aggregate) ->
   data/reports/vitaldb_track_coverage.json   (closes the open TODO item)
2. Picks ``n_cases`` (default 40) cases with seed 2026 among those that have
   HR, SpO2, body temperature, an RR track and NIBP systolic/diastolic/mean,
   downloads only those numeric tracks at a 2-second grid, and stores one
   Parquet per case in ~/khacks-data/raw/vitaldb_subset/ (never in OneDrive).
3. Writes data/manifests/vitaldb_subset.json with SHA-256 per stored file.

Values are stored exactly as returned (NaN where a track has no sample on the
grid point). Nothing is deleted; existing case files are kept and re-hashed.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import vitaldb

ROOT = Path(__file__).resolve().parents[2]
RAW = Path.home() / "khacks-data" / "raw" / "vitaldb_subset"
INTERVAL_S = 2.0
SEED = 2026

GROUPS = {
    "hr": ["Solar8000/HR"],
    "spo2": ["Solar8000/PLETH_SPO2"],
    "temp": ["Solar8000/BT"],
    "rr": ["Solar8000/RR_CO2", "Solar8000/RR", "Primus/RR_CO2", "Solar8000/VENT_RR"],
    "nibp_sbp": ["Solar8000/NIBP_SBP"],
    "nibp_dbp": ["Solar8000/NIBP_DBP"],
    "nibp_mbp": ["Solar8000/NIBP_MBP"],
    "art_sbp": ["Solar8000/ART_SBP"],
    "art_dbp": ["Solar8000/ART_DBP"],
    "art_mbp": ["Solar8000/ART_MBP"],
    "fio2": ["Primus/FIO2", "Solar8000/FIO2"],
}
REQUIRED = ["hr", "spo2", "temp", "rr", "nibp_sbp", "nibp_dbp", "nibp_mbp"]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main(n_cases: int) -> None:
    trks = pd.read_csv("https://api.vitaldb.net/trks")
    cases = pd.read_csv("https://api.vitaldb.net/cases")
    by_case = trks.groupby("caseid")["tname"].apply(set)
    have = {g: by_case.apply(lambda s, names=names: any(n in s for n in names)) for g, names in GROUPS.items()}
    cov = {g: int(v.sum()) for g, v in have.items()}
    all_req = pd.concat([have[g] for g in REQUIRED], axis=1).all(axis=1)
    core4 = pd.concat([have[g] for g in ["hr", "spo2", "temp", "rr"]], axis=1).all(axis=1)
    report = {
        "dataset_id": "vitaldb",
        "source": "https://api.vitaldb.net/trks (official VitalDB API)",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cases_total": int(cases.shape[0]),
        "cases_with_any_track": int(by_case.shape[0]),
        "cases_with_track_group": cov,
        "cases_with_hr_spo2_temp_rr": int(core4.sum()),
        "cases_with_hr_spo2_temp_rr_and_nibp": int(all_req.sum()),
        "cases_with_all_above_and_arterial_line": int((all_req & have["art_sbp"] & have["art_dbp"] & have["art_mbp"]).sum()),
        "cases_with_fio2_track": cov["fio2"],
        "track_names_used": GROUPS,
        "note": "Metadata only (track presence per case). Presence does not guarantee coverage over the whole case.",
    }
    (ROOT / "data" / "reports" / "vitaldb_track_coverage.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({k: report[k] for k in list(report)[3:9]}, indent=1))

    eligible = sorted(all_req[all_req].index.tolist())
    rng = np.random.default_rng(SEED)
    chosen = sorted(rng.choice(eligible, size=min(n_cases, len(eligible)), replace=False).tolist())
    RAW.mkdir(parents=True, exist_ok=True)
    files = []
    for i, cid in enumerate(chosen, 1):
        names = []
        for g, opts in GROUPS.items():
            first = next((n for n in opts if n in by_case[cid]), None)
            if first:
                names.append((g, first))
        dest = RAW / f"case_{cid:04d}.parquet"
        if not dest.exists():
            vals = vitaldb.load_case(int(cid), [n for _, n in names], INTERVAL_S)
            df = pd.DataFrame(vals, columns=[g for g, _ in names])
            df.insert(0, "t_s", np.arange(len(df)) * INTERVAL_S)
            df.attrs["tracks"] = json.dumps(dict(names))
            df.to_parquet(dest, index=False)
        files.append({"path": dest.name, "bytes": dest.stat().st_size, "sha256": sha256(dest),
                      "tracks": dict(names)})
        print(f"  {i}/{len(chosen)} case {cid}", flush=True)
    man = {
        "dataset_id": "vitaldb_subset",
        "source": "https://api.vitaldb.net (official vitaldb package %s)" % getattr(vitaldb, "__version__", "?"),
        "licence": "CC BY 4.0",
        "retrieved_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "selection": f"{len(chosen)} cases, numpy default_rng({SEED}) choice among {len(eligible)} cases with {REQUIRED}",
        "interval_s": INTERVAL_S,
        "local_folder": "~/khacks-data/raw/vitaldb_subset",
        "checksum_basis": "local SHA-256 of stored Parquet (API has no upstream checksum)",
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "files": files,
    }
    (ROOT / "data" / "manifests" / "vitaldb_subset.json").write_text(json.dumps(man, indent=2))
    print(f"saved {len(files)} cases, {man['total_bytes']/1e6:.1f} MB")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 40)
