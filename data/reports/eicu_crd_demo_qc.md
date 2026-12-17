# QC report: eicu_crd_demo

Generated 2026-12-10T01:00:37+00:00 · schema `khacks-qc-aggregate/2`.
Dataset-level aggregates only: no rows, no record names, no identifiers.

## Integrity

- Version 2.0.1; licence recorded as ODbL 1.0 (see data/dataset_registry.json).
- 4 files, 22,173,656 bytes; 4/4 match the project manifest.
- Checksum basis: 4 files checked against the publisher's SHA256SUMS.txt; 0 with a locally computed hash only (publisher lists none).

## Key aggregates

- vitalPeriodic: 1,634,960 rows over 2,375 unit stays (count only).

## Data-quality flags

- vitalPeriodic temperature has values above 45 (likely Fahrenheit entries) and below 25 (artefacts). Convert/clean before use.
- vitalPeriodic systemicsystolic has negative values (arterial-line artefacts). Apply plausibility limits.
- vitalPeriodic systemicdiastolic has negative values (arterial-line artefacts). Apply plausibility limits.
- vitalPeriodic systemicmean has negative values (arterial-line artefacts). Apply plausibility limits.

Full aggregates: the JSON file next to this one.
