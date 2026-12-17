# Clinical dataset portfolio

Version 1.0 · 10 Dec 2026 · K! Hacks 4.0 team (Saiyugan, Neharikaa, Shreehan)

Machine-readable registry: `data/dataset_registry.json` (validated by
`data/scripts/test_registry.py`).

Pilot evidence: `data/manifests/` (SHA-256) and `data/reports/` (aggregate QC).

> Research and education only. Nothing here is a medical device. No patient
> data is deployed, uploaded, or sent to an online AI tool.

<br>

## 1. Why a portfolio, not one dataset

The problem statement is revealed on 17 Dec. A single dataset (VitalDB) would
fit only some problems. So we keep a **small, pre-checked set**: each entry
has a verified licence, known signals and units, and (for open data) a tiny
local sample we have already opened and quality-checked.

On the day we pick from the matrix in Section 5 instead of starting research
from zero.

<br>

## 2. Tiers

| Tier | What | Rule |
|---|---|---|
| 1 | Registry entry | Facts from official pages; unknowns written as `UNKNOWN` |
| 2 | Pilot sample | Original source only; ≤ 500 MB; SHA-256 manifest; aggregate QC |
| 3 | Larger download | Only after the team approves size, need and plan |
| 4 | Credentialed data | Not used for the hackathon (individual DUA; no sharing) |

Raw files live in `C:\Users\<you>\khacks-data\raw`, **outside OneDrive**,
because the project folder is synced to the cloud.

<br>

## 3. The portfolio (15 datasets)

Legend: ✅ present · ⚠️ partial or derivable · ❌ absent

| ID | Category | People | Access | Licence | Status | HR | SpO₂ | RR | Temp | BP | Waveform |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `vitaldb` | Perioperative monitor | Patients | Open | CC BY 4.0 | LICENSE_VERIFIED | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `bidmc` | ICU waveform / RR | Patients | Open | ODC-By 1.0 | **PREPARED** | ✅ | ✅ | ✅ | ❌ | ❌ | ✅ |
| `challenge2019` | ICU hourly EHR | Patients | Open | **UNRESOLVED** ⚠️ | **PREPARED** | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| `mimic_iv` | Hospital EHR | Patients | Credentialed | PhysioNet Cred. 1.5.0 | RESTRICTED | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| `mimic_iv_demo` | Hospital EHR | Patients | Open | ODbL 1.0 | **PREPARED** | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| `eicu_crd` | ICU EHR | Patients | Credentialed | PhysioNet Cred. 1.5.0 | RESTRICTED | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| `eicu_crd_demo` | ICU EHR | Patients | Open | ODbL 1.0 | **PREPARED** | ✅ | ✅ | ✅ | ⚠️ | ✅ | ❌ |
| `barcelona_sicu` | ICU monitor | Patients | Open | CC BY 4.0 | LICENSE_VERIFIED | ✅ | ✅ | ✅ | ⚠️ rare | ✅ | ✅ |
| `uq_vital_signs` | Perioperative monitor | Patients | Open | CC BY-NC 3.0 | LICENSE_VERIFIED | ✅ | ✅ | ? | ? | ✅ | ✅ |
| `capnobase_tbme` | RR benchmark | Patients | Open | **UNKNOWN** | NEEDS_FURTHER_RESEARCH | ? | ? | ✅ | ❌ | ❌ | ✅ |
| `apnea_ecg` | Sleep | Patients | Open | ODC-By 1.0 | **PREPARED** | ⚠️ | ⚠️ 8 rec. | ⚠️ | ❌ | ❌ | ✅ |
| `mitbih_arrhythmia` | ECG arrhythmia | Patients | Open | ODC-By 1.0 | **PREPARED** | ⚠️ | ❌ | ❌ | ❌ | ❌ | ✅ |
| `ptbxl` | 12-lead ECG | Patients | Open | CC BY 4.0 | **PREPARED** | ⚠️ | ❌ | ❌ | ❌ | ❌ | ✅ |
| `wesad` | Wearable lab | **Healthy volunteers** | Open | Non-commercial terms | LICENSE_VERIFIED | ⚠️ | ❌ | ⚠️ | ⚠️ skin | ❌ | ✅ |
| `ppg_dalia` | Wearable daily life | **Healthy volunteers** | Open | CC BY 4.0 | LICENSE_VERIFIED | ⚠️ | ❌ | ⚠️ | ⚠️ skin | ❌ | ✅ |

⚠️ **Challenge 2019 licence: UNRESOLVED.** The project page states CC BY 4.0,
but the `LICENSE.txt` distributed with the files is the ODbL 1.0 text. Neither
is treated as authoritative until PhysioNet confirms. Until then the pilot is
for local analysis only: no redistribution, and no public release of the data
or of any derived database; follow both licences' conditions.

Checksums: PhysioNet's `SHA256SUMS.txt` for this project lists only three
top-level files (`LICENSE.txt` and two `.svg` diagrams). The 20 `.psv` files
are verified by our own locally computed SHA-256 (project manifest), not by
the publisher. That is a different, weaker guarantee, and it is recorded as
such.

WESAD and PPG-DaLiA are **healthy volunteers**. They are never presented as
patient data or used for deterioration claims.

<br>

## 4. Specialised needs and where they are covered

| Need | Covered by | Gap |
|---|---|---|
| Blood pressure | Challenge 2019 (SBP/MAP/DBP hourly), eICU demo (arterial 5-min + NIBP), MIMIC-IV demo (NIBP + arterial), VitalDB | A dedicated BP/cuffless dataset: NEEDS_FURTHER_RESEARCH |
| Temperature | Challenge 2019 (°C, 57% missing in pilot), MIMIC-IV demo (°F and °C items), VitalDB (BT, site unknown) | Core-temperature dataset: NEEDS_FURTHER_RESEARCH; eICU demo temp 93% missing |
| Sleep | Apnea-ECG (per-minute apnea labels, overnight SpO₂ in 8 records) | — |
| Wearable PPG | PPG-DaLiA, WESAD (healthy volunteers) | No patient wearable dataset verified |
| ECG | MIT-BIH (beats), PTB-XL (12-lead diagnoses) | — |
| Respiratory rate | BIDMC (manual breath labels), CapnoBase (licence unknown) | — |

<br>

## 5. Problem-to-dataset selection matrix

Use this on 17 Dec once the problem statement is known.

| If the problem is about… | First choice (ready now) | Second choice | Avoid / note |
|---|---|---|---|
| Ward/ICU vital-sign trends, early warning **display** | eICU demo (5-min, BP, 2,375 stays) | Challenge 2019 (hourly) | No clinical scores or alerts; scores are research-only |
| Shock / haemodynamics (PP, MAP, SI) | Challenge 2019 or eICU demo | MIMIC-IV demo | Apply plausibility limits: artefacts found (Section 6) |
| Fever / temperature monitoring | Challenge 2019 (°C) | MIMIC-IV demo (convert °F) | eICU demo temperature 93% missing |
| Perioperative / anaesthesia (e.g. thermal) | VitalDB (needs a per-case pilot first) | UQ (non-commercial) | Never download all of VitalDB |
| Real-time 1 Hz bedside replay | BIDMC numerics (8 min each) | Barcelona SICU (not piloted) | BIDMC has no temperature or BP |
| Respiratory rate from PPG/ECG | BIDMC | CapnoBase (benchmark only, licence unknown) | — |
| Sleep apnoea / overnight SpO₂ | Apnea-ECG | — | Respiration channels are uncalibrated |
| Arrhythmia / ECG waveform | MIT-BIH | PTB-XL | HRV only from beat-annotated waveforms |
| 12-lead ECG classification | PTB-XL | — | Age 300 is a de-identification code |
| Wearables / motion artefacts | PPG-DaLiA | WESAD | Healthy volunteers only |
| Hospital EHR / data engineering | MIMIC-IV demo | eICU demo | ODbL share-alike for derived databases |
| Sepsis prediction | — | — | **Out of scope.** Do not use SepsisLabel in the demo |

<br>

## 6. What the pilot QC found (aggregate only)

All 7 pilot datasets re-hashed against their manifests: **all match**.
Six were verified against PhysioNet's own `SHA256SUMS.txt`. Challenge 2019's
training files are not listed there, so only our own hash is recorded.

| Dataset | Pilot | Key findings |
|---|---|---|
| MIT-BIH | Records 100, 101, 103 (5.9 MB) | 360 Hz, 2 leads, mV, format 212; `.dat` sizes match headers; 0 invalid samples; annotations within record |
| Apnea-ECG | a01, a01r (29.6 MB) | 100 Hz; a01: 489 per-minute labels (470 apnea, 19 normal) for 492.8 min. **Headers give no units**: SpO₂ spans 0–100 (consistent with %); respiration channels uncalibrated |
| BIDMC | Records 01–03 (8.6 MB) | Numerics 1 Hz, 481 rows, 0–3% missing. Signals 125 Hz by row count, **but the `Time [s]` column is rounded** (repeated timestamps): use row index / 125. **Column order differs between records**: select by name |
| Challenge 2019 | 20 files, 993 hourly rows (0.19 MB) | 41 columns, consistent; ICULOS always +1 h. Missing: HR 8%, O₂Sat 11%, Temp 57%, Resp 12%, EtCO₂ 100%. **FiO₂ stored as 0–1, not %** as the page states |
| PTB-XL | Database CSV + 3 records (6.7 MB) | 21,799 ECGs, 18,869 patients, 10 folds. 100 Hz, 12 leads, mV, 10 s. Height 68% and weight 57% missing. **Age 300** is a de-identification code, not a real age |
| MIMIC-IV demo | 6 tables (5.7 MB) | 100 patients, 140 ICU stays, 668,862 chart rows. Item IDs confirmed in `d_items`: 220045 HR (bpm), 220277 SpO₂ (%), 220210 RR (insp/min), 223761 Temp °F, 223762 Temp °C. **Arterial MAP spans −23 to 801 mmHg**; "Temperature Celsius" reaches 99 (°F typed in a °C item) |
| eICU demo | 3 tables (22.2 MB) | 2,520 stays at 186 hospitals; vitalPeriodic 1.63 M rows, 99.7% of steps are 5 min. Missing: HR 0.4%, SpO₂ 12%, RR 16%, **temperature 93%**, arterial BP 86%. **Negative arterial BP values** and temperature values above 45 (artefacts/°F) |

These findings are why `analysis/derived_features.py` rejects implausible
inputs instead of computing with them.

**QC report format (corrected 10 Dec 2026).** The committed reports in
`data/reports/` now use schema `khacks-qc-aggregate/2`:

- dataset-level counts, distributions and pooled ranges only;
- no per-file or per-record entries, no record names, no patient, stay or admission IDs (including eICU `patientunitstayid`).

`data/scripts/qc_aggregate.py` refuses to write a report that contains any of these.
`data/scripts/test_qc_aggregate.py` checks that, re-checks all seven committed reports, and regenerates them when the raw pilots are present (39/39 tests on Windows, 10 Dec).
The pilot record names in the table above describe *which public sample files* were downloaded; they are not in the reports.

<br>

## 7. Standard internal representation (design)

Every dataset is converted, **offline and locally**, into one long-format
table. Nothing here changes the Engine or telemetry schema 0.1.

| Column | Meaning | Example |
|---|---|---|
| `dataset_id` | Registry ID | `eicu_crd_demo` |
| `record_id` | The dataset's own pseudonymous record/stay ID (kept local) | — |
| `t_rel_s` | Seconds since the record's own start | `3600.0` |
| `variable` | Canonical name | `hr`, `spo2`, `resp_rate`, `temperature`, `sbp`, `dbp`, `map` |
| `value` | Number in the canonical unit | `82.0` |
| `unit` | Canonical unit | `bpm`, `%`, `breaths/min`, `degC`, `mmHg` |
| `method` | How it was measured | `monitor_1hz`, `median_5min`, `charted`, `nibp`, `arterial` |
| `source_variable` / `source_unit` | Exactly as in the original file | `223761` / `°F` |
| `quality` | Cleaning result | `ok`, `out_of_range`, `converted_unit` |
| `provenance` | File + SHA-256 from the manifest | — |

**Mapping examples (verified in the pilots):**

| Canonical | Challenge 2019 | eICU demo | MIMIC-IV demo | BIDMC |
|---|---|---|---|---|
| `hr` | `HR` | `heartrate` | 220045 | `HR` |
| `spo2` | `O2Sat` | `sao2` | 220277 | `SpO2` |
| `resp_rate` | `Resp` | `respiration` | 220210 | `RESP` |
| `temperature` (°C) | `Temp` | `temperature` (clean °F) | 223762; 223761 → (°F − 32) × 5/9 | — |
| `sbp` / `dbp` / `map` | `SBP` / `DBP` / `MAP` | `systemic*` or `noninvasive*` | 220050/51/52 or 220179/80/81 | — |

Unit rules: Fahrenheit → Celsius; FiO₂ → fraction 0–1; never mix NIBP and
arterial values in one `method`.

<br>

## 8. Temporal alignment (design)

Native grids differ: 2 s (VitalDB), 1 s (BIDMC numerics), 5 min (eICU),
1 h (Challenge 2019), irregular charting (MIMIC).

1. **Keep native timestamps.** Never resample in the stored table.
2. **Align causally.** For a time *t*, use the latest value at or before *t*
   (no look-ahead).
3. **Maximum age per variable.** A carried-forward value expires:
   - 10 s for 1 Hz data;
   - 15 min for 5-min data;
   - 2 h for hourly data.

   After that it is missing, never invented.
4. **Pair BP components from the same measurement time** (needed for pulse
   pressure and MAP estimates).
5. **Gaps are reported**, using `missingness_summary`. Never interpolate
   across a gap longer than the maximum age.
6. **Replay speed is always labelled.** Hourly data shown at 10 Hz is time
   compressed, so the label states the factor (for example, "1 h of data
   per 1 s, ×3600").

<br>

## 9. Replay design (Milestone D, not implemented)

- An offline converter writes the canonical table to `~/khacks-data/processed`.
- A **separate** replay process (not the Engine) would stream it.
- The dashboard would label it "RECORDED REPLAY — not live" with the dataset,
  record and speed.
- This needs a schema 0.2 decision first (a new `source` value and replay
  fields), so it is design only. Schema 0.1 and the Engine stay unchanged.

<br>

## 10. Rules

- Download only from original publishers, and record SHA-256 for every file.
- Raw and processed data stay on the laptop, outside OneDrive. They are never
  sent to Vercel, GitHub, chat or online AI tools.
- QC outputs are aggregates only: no rows, no IDs.
- Credentialed datasets are not used.
- No sepsis labels and no clinical scores in the demo.
- Healthy-volunteer data is never presented as patient data.
