# QC report: bidmc

Generated 2026-12-10T01:00:20+00:00 · schema `khacks-qc-aggregate/2`.
Dataset-level aggregates only: no rows, no record names, no identifiers.

## Integrity

- Version 1.0.0; licence recorded as ODC-By 1.0 (see data/dataset_registry.json).
- 14 files, 8,641,872 bytes; 14/14 match the project manifest.
- Checksum basis: 14 files checked against the publisher's SHA256SUMS.txt; 0 with a locally computed hash only (publisher lists none).

## Key aggregates

- Breaths: 3 files, rate n/a Hz, 1 column layout(s).
- Numerics: 3 files, rate [1.0] Hz, 1 column layout(s).
- Signals: 3 files, rate [125.0] Hz, 3 column layout(s).

## Data-quality flags

- Signals 'Time [s]' column is rounded (repeated timestamps). Use row index / 125 Hz, not the Time column, for waveform timing.
- Signals column order and set differ between records. Select columns by header name, never by position.

Full aggregates: the JSON file next to this one.
