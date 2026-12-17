# Vēr (வேர், "root"): medication reasons and medication-journey review

**SYNTHETIC DATA — NOT CLINICALLY VALIDATED.** Vēr is a prototype. Its findings are rule-based prompts for clinician review. They do not diagnose, prove causation, recommend treatment, or block or change a prescription.

Vēr records *why* each medicine was started, changed or stopped, across hospitals, and runs four deterministic checks over that history.

## Data (additive; nothing existing changed)

| Table | Purpose |
|---|---|
| `medication_reasons` | Typed link from a medication (optionally one medication event) to its reason. Relations: `treats`, `triggered_by`, `stopped_because`, `changed_because`, `restarted_after`, `reason_unknown`. An optional category (`adverse_effect`, `ineffective`, `condition_resolved`, …) and a link to a condition, symptom observation or other medication. Each row has source, verification, hospital, author and time. `origin` is `recorded` or `ai_suggested`. |
| `ver_findings` | One row per finding, identified by a deterministic fingerprint. Holds the detector, explanation, evidence chain (JSON), rule and knowledge versions, `active`, and review status (`open` / `acknowledged` / `dismissed` with reviewer, time and note). Re-evaluation updates the same row. Findings no longer produced become inactive and are never deleted. |
| Knowledge base | `backend/thodar/ver/knowledge.py` (`KB_VERSION`): ingredient → class, brand → ingredient, 4 effect entries, each with a source description. **Citations not yet checked against current labels** (`source_checked: False`), and the UI says so. |

Medications, medication events (prescribed, dispensed, administered, reported taken/missed, changed, discontinued), conditions, symptoms, access grants and the audit log are the existing THODAR tables.

## Detectors (`backend/thodar/ver/detectors.py`, `RULE_VERSION`, thresholds in `RULES`)

| Detector | Fires when | Does not fire / caveat |
|---|---|---|
| **Cascade** | Drug A, then a symptom or condition that is a listed possible effect of A's class (within 365 days), then drug B of a class used to treat that effect | Wrong order; unrelated symptom; outside window. Says "possible", never proof. |
| **Resurrection** | A medicine stopped with an `adverse_effect` reason is prescribed again: same ingredient, matched by generic or brand name, at any hospital | Stops for other reasons; a different ingredient (the draft review mentions same-class stops for context only). Never blocks. |
| **Orphan** | Active medicine with: no `treats` reason (kind `unknown_indication`); a linked condition marked resolved or historical; only unverified reasons; or reason older than 365 days | Each kind is reported separately. The text says an unknown reason does not mean the medicine is unnecessary. |
| **False failure** | A `changed_because` + `ineffective` reason where ≥ 3 doses were reported missed in the 28 days before | Days without a report are counted separately and never treated as missed. Missed doses are not claimed to explain the result. |

Only reasons with `origin = recorded` and not `entered_in_error` are used. **AI suggestions are ignored until a clinician confirms them.**

## API (all use the existing access grants; every call is audited)

- `GET /patients/{id}/ver`: medications with reasons, plus evaluated findings (active and inactive), rule and knowledge versions, disclaimer.
- `POST /patients/{id}/medications/{mid}/reasons`:
  - **Clinicians** may record any relation; it is stored verified.
  - **Patients and caregivers** may record only `reason_unknown`, `triggered_by` or `stopped_because`; these are stored unverified.
- `POST /patients/{id}/ver/findings/{fid}/acknowledge` and `/dismiss` (a note is required to dismiss). Clinicians only.
- `POST /patients/{id}/ver/review-draft`: context for a medicine about to be prescribed. Shows earlier adverse stops, a possible cascade, and reported intake for dose increases or add-ons. **Saves nothing.** Clinicians only.
- `POST /patients/{id}/ver/suggest`: optional Nemotron mapping of a symptom text to one term from a fixed vocabulary. If the term is a listed effect of one of the patient's medicines, an `ai_suggested`, unverified link is stored.
  - Returns 503 when the model is not running. Vēr works without it.
  - Confirm with `/ver/reasons/{rid}/confirm`, or reject with `/ver/reasons/{rid}/reject` (clinicians only).

## Interfaces

- **Hospital dashboard** (Patients → record → **Vēr / Roots**):
  - synthetic-data banner;
  - findings with a chronological evidence chain (hospital, source, verification, who recorded it), the unverified items listed, the knowledge source, and rule and knowledge versions;
  - acknowledge and dismiss;
  - each medication with its reasons and a form to record a reason;
  - draft prescription review.
- **Patient app** (My record): each medicine shows what it is for, who recorded that and whether it is verified, plus an "I'm not sure what this is for" button. A "Medication review (Vēr, automated)" section shows the findings, with advice not to change medicines without a doctor.
- **QR page:** reasons under each medication, and a "Vēr medication review (automated)" section clearly separated from clinician-recorded information. AI suggestions are never shown. Clinician-only notes remain excluded.
- **Hourly reports:** unchanged. Medication events already appear in the hour they occurred, with source and verification. There is no separate Vēr scheduler.

## Synthetic demonstration

`python -m thodar.seed_ver_demo` (development only; run with the server stopped; runs once). It adds Lakeside Demo Medical College (synthetic), `dr.chitra`, and nine patients `patient.<name>`, all shared with all three hospitals.

| Patient | Expected | Shows |
|---|---|---|
| Kavya | cascade | Amlodipine (Riverside) → "ankles swollen" → furosemide (Hilltop) |
| Gopal | cascade | Metoclopramide → tremor → levodopa |
| Arjun | resurrection | Simvastatin stopped for muscle pain → Zocor at Lakeside (brand match) |
| Lakshmi | false failure | Metformin escalated after 9 of 28 reported doses missed |
| Farhan | orphan | Telmisartan, no reason; patient unsure |
| Deepa | orphan | Lisinopril for gestational hypertension, now resolved |
| Suresh | nothing (control) | Ankle swelling on amlodipine but no diuretic |
| Priya | nothing (control) | Statin stopped for preference, another statin later |
| Mohan | nothing (control) | Escalation with every reported dose taken |

The script prints the actual detector results next to the expected ones. On 17 Dec 2026 all nine matched.

**Suggested judge walk-through:**
1. Dr Vikram opens Kavya → Vēr / Roots. Show the chain across two hospitals and acknowledge the finding.
2. Open Arjun and run a draft review for "Simvastatin". It shows the earlier muscle-pain stop, and nothing is prescribed.
3. Open Mohan: no findings (negative control).
4. Open the patient app as Farhan and show the "not sure what this is for" report.
5. Show the QR page section, labelled automated.
