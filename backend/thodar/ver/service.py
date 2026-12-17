"""Vēr service: load a patient snapshot, evaluate findings, review drafts,
and (optionally) ask Nemotron for unconfirmed text-to-structure suggestions."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import utcnow
from ..models import (Hospital, MedicalCondition, Medication, MedicationReason, Observation, ReasonOrigin, User,
                      Verification, VerFinding)
from . import detectors as D
from . import knowledge as kb

def _v(x):
    """Enum value or plain string (rows created in the same session keep str)."""
    return getattr(x, "value", x)


DISCLAIMER = ("SYNTHETIC DATA — NOT CLINICALLY VALIDATED. Vēr findings are automated, rule-based prompts for clinician "
              "review. They do not diagnose, prove causation or recommend treatment.")


def snapshot(db: Session, patient_id: str, now: datetime | None = None) -> D.Snapshot:
    hospitals = dict(db.execute(select(Hospital.id, Hospital.name)).all())
    names = dict(db.execute(select(User.id, User.display_name)).all())
    meds = []
    for m in db.scalars(select(Medication).where(Medication.patient_id == patient_id)
                        .options(selectinload(Medication.events)).order_by(Medication.created_at)):
        evs = sorted(m.events, key=lambda e: e.occurred_at)
        prescribed = [e.occurred_at for e in evs if e.event_type == "prescribed"]
        meds.append(D.Med(
            id=m.id, name=m.name, status=_v(m.status), start=prescribed[0] if prescribed else m.created_at,
            hospital=hospitals.get(m.hospital_id), prescriber=names.get(m.prescriber_user_id) or m.prescriber_name_text,
            source=_v(m.source), verification=_v(m.verification),
            events=[{"id": e.id, "type": _v(e.event_type), "time": e.occurred_at, "source": _v(e.source),
                     "verification": _v(e.verification), "by": names.get(e.recorded_by_user_id), "note": e.note} for e in evs]))
    reasons = [{
        "id": r.id, "medication_id": r.medication_id, "event_id": r.medication_event_id, "relation": _v(r.relation),
        "category": _v(r.category) if r.category else None, "condition_id": r.condition_id, "observation_id": r.observation_id,
        "related_medication_id": r.related_medication_id, "text": r.reason_text, "source": _v(r.source),
        "verification": _v(r.verification), "hospital": hospitals.get(r.hospital_id), "by": names.get(r.recorded_by_user_id),
        "time": r.recorded_at,
    } for r in db.scalars(select(MedicationReason).where(
        MedicationReason.patient_id == patient_id, MedicationReason.origin == ReasonOrigin.RECORDED,
        MedicationReason.verification != Verification.ENTERED_IN_ERROR).order_by(MedicationReason.recorded_at))]
    symptoms = [{"id": o.id, "kind": "observation", "text": o.value_text, "time": o.observed_at, "source": _v(o.source),
                 "verification": _v(o.verification), "by": names.get(o.recorded_by_user_id), "status": None}
                for o in db.scalars(select(Observation).where(Observation.patient_id == patient_id,
                                                              Observation.code.in_(("symptom", "clinical_observation")),
                                                              Observation.verification != Verification.ENTERED_IN_ERROR))]
    symptoms += [{"id": c.id, "kind": "condition", "text": c.name, "time": c.recorded_at, "source": _v(c.source),
                  "verification": _v(c.verification), "by": names.get(c.recorded_by_user_id), "status": _v(c.status)}
                 for c in db.scalars(select(MedicalCondition).where(MedicalCondition.patient_id == patient_id,
                                                                    MedicalCondition.verification != Verification.ENTERED_IN_ERROR))]
    symptoms.sort(key=lambda x: (x["time"], x["id"]))
    return D.Snapshot(patient_id=patient_id, now=now or utcnow(), meds=meds, reasons=reasons, symptoms=symptoms)


def _json_default(o):
    if isinstance(o, datetime):
        return o.isoformat().replace("+00:00", "Z")
    raise TypeError(type(o))


def evaluate(db: Session, patient_id: str, now: datetime | None = None) -> list[VerFinding]:
    """Run all detectors and upsert findings (same fingerprint = same row).
    Review status survives re-evaluation; findings no longer produced are
    marked inactive, never deleted."""
    now = now or utcnow()
    found = D.run_all(snapshot(db, patient_id, now))
    existing = {f.fingerprint: f for f in db.scalars(select(VerFinding).where(VerFinding.patient_id == patient_id))}
    seen = set()
    for f in found:
        seen.add(f["fingerprint"])
        evidence = json.dumps(f["evidence"], default=_json_default, sort_keys=True)
        row = existing.get(f["fingerprint"])
        if row is None:
            db.add(VerFinding(patient_id=patient_id, detector=f["detector"], fingerprint=f["fingerprint"], title=f["title"],
                              explanation=f["explanation"], evidence_json=evidence, rule_version=D.RULE_VERSION,
                              kb_version=kb.KB_VERSION, first_generated_at=now, last_evaluated_at=now))
        else:
            row.title, row.explanation, row.evidence_json = f["title"], f["explanation"], evidence
            row.rule_version, row.kb_version, row.last_evaluated_at, row.active = D.RULE_VERSION, kb.KB_VERSION, now, True
    for fp, row in existing.items():
        if fp not in seen and row.active:
            row.active, row.last_evaluated_at = False, now
    db.commit()
    return list(db.scalars(select(VerFinding).where(VerFinding.patient_id == patient_id).order_by(VerFinding.first_generated_at, VerFinding.fingerprint)))


def finding_view(f: VerFinding, names: dict | None = None) -> dict:
    return {"id": f.id, "detector": f.detector, "title": f.title, "explanation": f.explanation,
            "evidence": json.loads(f.evidence_json), "rule_version": f.rule_version, "kb_version": f.kb_version,
            "first_generated_at": f.first_generated_at, "last_evaluated_at": f.last_evaluated_at, "active": f.active,
            "status": _v(f.status), "reviewed_by": (names or {}).get(f.reviewed_by_user_id) if f.reviewed_by_user_id else None,
            "reviewed_at": f.reviewed_at, "review_note": f.review_note, "automated": True}


# ------------------------------------------------------------------ draft review

def review_draft(db: Session, patient_id: str, name: str, intent: str, for_medication_id: str | None,
                 now: datetime | None = None) -> dict:
    """Context for a medication a clinician is about to prescribe. Nothing is
    saved or blocked; the result lists records worth reviewing first."""
    s = snapshot(db, patient_id, now)
    ing, cls = kb.ingredient(name), kb.drug_class(name)
    notes = []
    for old in s.meds:
        for stop, reason in D._stops_for_adverse(s, old):
            why = reason["text"] or D.s_label(s, reason) or "an adverse effect"
            if ing and kb.ingredient(old.name) == ing:
                notes.append({"detector": "resurrection", "title": f"{ing} was stopped before because of {why}",
                              "detail": f"Stopped on {stop['time'].date().isoformat()} ({reason['hospital'] or 'hospital not recorded'}); "
                                        f"reason {reason['verification']}, recorded by {reason['by'] or 'unknown'}."})
            elif cls and kb.drug_class(old.name) == cls:
                notes.append({"detector": "resurrection", "title": f"Another {cls} ({old.name}) was stopped because of {why}",
                              "detail": "Same drug class, different medicine. Shown for context only."})
    for first in s.meds:
        for entry in kb.effects_for(first.name):
            if cls not in entry["cascade_classes"]:
                continue
            syms = [x for x in s.symptoms if entry["effect"] in kb.matching_effects(x["text"]) and x["time"] > first.start]
            if syms:
                notes.append({"detector": "cascade", "title": f"Possible cascade: {name} may be treating an effect of {first.name}",
                              "detail": f"{kb.EFFECTS[entry['effect']]['label'].capitalize()} ('{syms[0]['text']}', {syms[0]['time'].date().isoformat()}) "
                                        f"was recorded after {first.name} started. {entry['source']}",
                              "kb_source_checked": entry["source_checked"]})
    if intent in ("increase_dose", "add_on"):
        target = [m for m in s.meds if m.id == for_medication_id] if for_medication_id else [m for m in s.meds if m.status == "active"]
        a = D.adherence(s, target, s.now)
        total = a["reported_taken"] + a["reported_missed"]
        notes.append({"detector": "false_failure", "title": f"Reported intake in the last {a['window_days']} days: "
                                                            f"{a['reported_missed']} of {total} reported doses missed",
                      "detail": f"{a['days_with_no_report']} days have no intake report. Missing reports are not confirmed missed doses.",
                      "adherence": {k: v for k, v in a.items() if k != "items"}})
    return {"medication": name, "ingredient": ing, "drug_class": cls, "intent": intent, "notes": notes,
            "recognised": ing is not None, "rule_version": D.RULE_VERSION, "kb_version": kb.KB_VERSION, "disclaimer": DISCLAIMER}


# ------------------------------------------------------------------ Nemotron (optional)

SYSTEM_PROMPT = (
    "You map a patient's own words to ONE structured symptom term from a fixed list, or to none. "
    "Reply with JSON only: {\"term\": \"<one of the allowed ids or none>\"}. Never diagnose, never mention "
    "medicines, never explain. Allowed ids: ")


def suggest_term(nemotron_url: str | None, text: str, timeout: float = 60.0) -> str | None:
    """Ask the local model for a structured term. Returns an allowed term id,
    'none', or raises ConnectionError when the model is not available. Any
    reply outside the allowed vocabulary is discarded (returns 'none')."""
    if not nemotron_url:
        raise ConnectionError("Nemotron is not configured.")
    vocab = kb.symptom_vocabulary()
    body = json.dumps({"messages": [{"role": "system", "content": SYSTEM_PROMPT + ", ".join(f"{k} ({v})" for k, v in vocab.items())},
                                    {"role": "user", "content": text[:500]}],
                       "temperature": 0, "max_tokens": 40}).encode()
    req = urllib.request.Request(nemotron_url.rstrip("/") + "/v1/chat/completions", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            reply = json.loads(r.read())["choices"][0]["message"]["content"]
    except (urllib.error.URLError, OSError, KeyError, ValueError) as e:
        raise ConnectionError(f"Nemotron not available ({type(e).__name__}).") from None
    try:
        start, end = reply.index("{"), reply.rindex("}") + 1
        term = json.loads(reply[start:end]).get("term")
    except (ValueError, AttributeError):
        return "none"
    return term if term in vocab else "none"
