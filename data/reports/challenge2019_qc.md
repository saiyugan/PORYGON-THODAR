# QC report: challenge2019

Generated 2026-12-10T01:00:20+00:00 · schema `khacks-qc-aggregate/2`.
Dataset-level aggregates only: no rows, no record names, no identifiers.

## Integrity

- Version 1.0.0; licence recorded as UNRESOLVED: CC BY 4.0 (project page) vs ODbL 1.0 (distributed LICENSE.txt) (UNRESOLVED (not verified)).
- 21 files, 189,441 bytes; 21/21 match the project manifest.
- Checksum basis: 1 files checked against the publisher's SHA256SUMS.txt; 20 with a locally computed hash only (publisher lists none).

## Key aggregates

- 20 stay files, 993 hourly rows, 41 columns.
  - HR: 8% missing, range 54.0 to 155.5 (beats per minute).
  - O2Sat: 11% missing, range 79.0 to 100.0 (%).
  - Temp: 57% missing, range 35.33 to 40.11 (Deg C).
  - Resp: 12% missing, range 4.0 to 55.5 (breaths per minute).

## Data-quality flags

- FiO2 values are all <= 1.0: stored as a fraction (0-1), although the page lists '%'. Convert before use.

Full aggregates: the JSON file next to this one.
