# `data/` — clinical dataset portfolio (local only)

This folder holds the **catalogue, manifests, QC reports and scripts** for
the team's multi-dataset portfolio.

It does **not** hold patient-level data in the project folder. See "Where the
raw files live" below.

> Research and education only. Nothing in this folder is deployed. The
> dashboard on Vercel is built from `dashboard/` only.

<br>

## Layout

| Path | What it holds | Shared? |
|---|---|---|
| `dataset_registry.json` | One entry per dataset: version, licence, status, size, signals, unknowns | Yes (metadata only) |
| `derived_parameter_registry.json` | Derived-parameter definitions (see `docs/derived_parameter_catalog.md`) | Yes |
| `manifests/<id>.json` | Pilot download record: source URL, version, licence, file sizes, SHA-256, upstream check | Yes (no data) |
| `reports/<id>_qc.json` and `.md` | Aggregate-only QC: units, sampling, missingness, integrity | Yes (no rows, no IDs) |
| `scripts/` | `fetch_pilot.py`, `qc_report.py`, `pilot_plan.json`, tests | Yes |
| `raw/` | Kept empty here on purpose (see below) | **Never** |
| `processed/` | Kept empty here on purpose (see below) | **Never** |

<br>

## Where the raw files live

The project folder is on the Windows Desktop, which **OneDrive syncs to the
cloud**. Patient-level files must not be uploaded to any cloud or AI service,
so the scripts put raw files **outside** OneDrive:

```
C:\Users\<you>\khacks-data\raw\<dataset_id>\
```

Rules the scripts follow:

- If the project path contains OneDrive, Dropbox, Google Drive or iCloud,
  raw files go to `~/khacks-data/raw`.
- To choose another place, set `KHACKS_RAW_DIR` before running.
- Never copy raw files into this project folder, a chat, Vercel, GitHub or an
  online AI tool.

<br>

## Status vocabulary (registry)

| Status | Meaning |
|---|---|
| `RESEARCHED` | Described from secondary information only |
| `SOURCE_VERIFIED` | Official page read; facts checked |
| `LICENSE_VERIFIED` | Licence read on an official or publisher-managed page |
| `PILOT_READY` | Licence verified; small sample planned |
| `PREPARED` | Pilot downloaded, SHA-256 manifest and QC report written |
| `RESTRICTED` | Credentialed / DUA access; not for the hackathon |
| `NOT_SUITABLE` | Checked and rejected |
| `NEEDS_FURTHER_RESEARCH` | A key fact (often the licence) is still unknown |

A licence name appears only when it was read on an official page. Otherwise
it is `UNKNOWN`. Unknown facts are listed under `unknowns`.

<br>

## Commands (Windows CMD, from the project root)

Download the pilot samples (small, original PhysioNet URLs only, checksums
verified):

```
python data\scripts\fetch_pilot.py
```

Write the aggregate-only QC reports:

```
python data\scripts\qc_report.py
```

Run the checks:

```
python -m unittest data\scripts\test_registry.py data\scripts\test_qc_report.py -v
```

All scripts use the Python standard library only. Downloads use `curl.exe`
with normal certificate checks.

<br>

## Hard limits

- Pilot caps: 200 MB per file, 500 MB per dataset, 500 MB for the whole
  pilot. Anything bigger needs the team's approval first.
- **Never** download all of VitalDB, MIMIC-IV or eICU.
- Credentialed datasets (MIMIC-IV, eICU full) are not used: each person would
  need their own credentialing, CITI course and DUA, and sharing is not
  allowed.
- Healthy-volunteer datasets (WESAD, PPG-DaLiA) are never presented as
  patient data.
- No sepsis labels or clinical scores in the demo.
