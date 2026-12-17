# QC report: ptbxl

Generated 2026-12-10T01:00:42+00:00 · schema `khacks-qc-aggregate/2`.
Dataset-level aggregates only: no rows, no record names, no identifiers.

## Integrity

- Version 1.0.3; licence recorded as CC BY 4.0 (see data/dataset_registry.json).
- 9 files, 6,693,237 bytes; 9/9 match the project manifest.
- Checksum basis: 9 files checked against the publisher's SHA256SUMS.txt; 0 with a locally computed hash only (publisher lists none).

## Key aggregates

- 3 WFDB records; sampling [100.0] Hz; 3/3 signal files match their headers; 0 channels without declared units.
- Metadata table: 21,799 rows, 18,869 distinct patients (count only), 28 columns; age range 2.0 to 300.0.

## Data-quality flags

- age has values above 120 (e.g. 300): a de-identification code for very old patients, not a real age. Treat as '>89' (check PTB-XL documentation).

Full aggregates: the JSON file next to this one.
