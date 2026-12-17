# QC report: apnea_ecg

Generated 2026-12-10T01:00:19+00:00 · schema `khacks-qc-aggregate/2`.
Dataset-level aggregates only: no rows, no record names, no identifiers.

## Integrity

- Version 1.0.0; licence recorded as ODC-By 1.0 (see data/dataset_registry.json).
- 7 files, 29,580,695 bytes; 7/7 match the project manifest.
- Checksum basis: 7 files checked against the publisher's SHA256SUMS.txt; 0 with a locally computed hash only (publisher lists none).

## Key aggregates

- 2 WFDB records; sampling [100.0] Hz; 2/2 signal files match their headers; 5 channels without declared units.
- 978 annotations; labels {'A': 940, 'N': 38}; all within signal length: True.

## Data-quality flags

- One or more records: header gives no units for ECG (WFDB would assume mV).
- One or more records: header gives no units for Resp C, Resp A, Resp N, SpO2 (WFDB would assume mV). SpO2 values span 0-100, consistent with %. Treat respiration channels as uncalibrated amplitude.

Full aggregates: the JSON file next to this one.
