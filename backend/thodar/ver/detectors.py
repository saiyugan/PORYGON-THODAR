"""Vēr deterministic detectors (prototype rules).

Input: a Snapshot of one patient's record. Output: candidate findings, each
with a stable fingerprint, a plain-language explanation and a chronological
evidence chain. The same data + RULE_VERSION + KB_VERSION always gives the
same findings. Nothing here diagnoses, proves causation or recommends a
treatment; every finding asks a clinician to review.

Only links with origin = recorded and verification != entered_in_error are
used. AI suggestions are ignored until a clinician confirms them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import knowledge as kb

RULE_VERSION = "ver-rules-0.1-prototype"
RULES = {  # prototype thresholds, not clinically validated
    "cascade_window_days": 365,         # symptom must follow the first drug within this window
    "false_failure_window_days": 28,    # look back this far before an escalation
    "false_failure_min_missed": 3,      # reported missed doses needed to raise context
    "indication_review_days": 365,      # a reason older than this is "not reviewed recently"
}
ADVERSE_CATEGORIES = {"adverse_effect"}


@dataclass
class Med:
    id: str
    name: str
    status: str
    start: datetime                      # first prescribed event, else created_at
    hospital: str | None
    prescriber: str | None
    source: str
    verification: str
    events: list[dict] = field(default_factory=list)   # {id,type,time,source,verification,by,note}


@dataclass
class Snapshot:
    patient_id: str
    now: datetime
    meds: list[Med]
    reasons: list[dict]       # {id, medication_id, event_id, relation, category, condition_id, observation_id, related_medication_id, text, source, verification, hospital, by, time}
    symptoms: list[dict]      # {id, kind: observation|condition, text, time, source, verification, by, status}


def _ev(time, kind, label, source=None, verification=None, hospital=None, by=None, ref=None) -> dict:
    return {"time": time, "kind": kind, "label": label, "source": source, "verification": verification,
            "hospital": hospital, "recorded_by": by, "ref": ref}


def _prescribed_ev(m: Med) -> dict:
    return _ev(m.start, "medication_started", f"{m.name} prescribed", m.source, m.verification, m.hospital,
               m.prescriber, {"type": "medication", "id": m.id})


def _unverified(chain: list[dict]) -> list[str]:
    return [f"{e['label']} ({e['source'] or 'unknown source'})" for e in chain if e.get("verification") not in ("verified",)]


def _finding(detector, fp, title, explanation, chain, extra=None) -> dict:
    chain = sorted(chain, key=lambda e: e["time"])
    return {"detector": detector, "fingerprint": fp, "title": title, "explanation": explanation,
            "evidence": {"chain": chain, "unverified": _unverified(chain), **(extra or {})}}


# ------------------------------------------------------------------ A. cascade

def cascade(s: Snapshot) -> list[dict]:
    out = []
    window = timedelta(days=RULES["cascade_window_days"])
    for first in s.meds:
        for entry in kb.effects_for(first.name):
            for sym in s.symptoms:
                if entry["effect"] not in kb.matching_effects(sym["text"]):
                    continue
                if not (first.start < sym["time"] <= first.start + window):
                    continue
                for second in s.meds:
                    if second.id == first.id or kb.drug_class(second.name) not in entry["cascade_classes"]:
                        continue
                    if second.start <= sym["time"]:
                        continue
                    effect = kb.EFFECTS[entry["effect"]]["label"]
                    chain = [
                        _prescribed_ev(first),
                        _ev(sym["time"], "symptom", f"{sym['text']} ({'condition' if sym['kind'] == 'condition' else 'symptom'} recorded)",
                            sym["source"], sym["verification"], None, sym["by"], {"type": sym["kind"], "id": sym["id"]}),
                        _prescribed_ev(second),
                    ]
                    out.append(_finding(
                        "cascade", f"cascade:{first.id}:{sym['id']}:{second.id}",
                        f"Possible prescribing cascade: {first.name} → {sym['text']} → {second.name}",
                        f"{effect.capitalize()} is a known possible adverse effect of {kb.drug_class(first.name)}s "
                        f"({kb.ingredient(first.name)}). It was recorded after {first.name} was started, and "
                        f"{second.name} ({kb.drug_class(second.name)}) was prescribed afterwards. This is a temporal "
                        f"pattern for review, not proof that one caused the other.",
                        chain, {"kb_entry": entry["id"], "kb_source": entry["source"], "kb_source_checked": entry["source_checked"],
                                "first_medication_status": first.status}))
    return out


# ------------------------------------------------------------- B. resurrection

def _stops_for_adverse(s: Snapshot, med: Med) -> list[tuple[dict, dict]]:
    """(discontinued event, reason) pairs where the stop was linked to an adverse effect."""
    stops = [e for e in med.events if e["type"] == "discontinued"]
    reasons = [r for r in s.reasons if r["medication_id"] == med.id and r["relation"] == "stopped_because"
               and r["category"] in ADVERSE_CATEGORIES]
    pairs = []
    for r in reasons:
        ev = next((e for e in stops if e["id"] == r["event_id"]), None) or (stops[-1] if stops else None)
        time = ev["time"] if ev else r["time"]
        pairs.append(({"id": ev["id"] if ev else None, "time": time}, r))
    return pairs


def resurrection(s: Snapshot) -> list[dict]:
    out = []
    for old in s.meds:
        ing = kb.ingredient(old.name)
        if not ing:
            continue
        for stop, reason in _stops_for_adverse(s, old):
            for new in s.meds:
                restarts = []
                if new.id != old.id and kb.ingredient(new.name) == ing and new.start > stop["time"]:
                    restarts.append(_prescribed_ev(new))
                if new.id == old.id:
                    restarts += [_ev(e["time"], "medication_restarted", f"{old.name} prescribed again", e["source"],
                                     e["verification"], old.hospital, e["by"], {"type": "medication_event", "id": e["id"]})
                                 for e in old.events if e["type"] == "prescribed" and e["time"] > stop["time"]]
                for again in restarts:
                    why = reason["text"] or (s_label(s, reason) or "an adverse effect")
                    chain = [_prescribed_ev(old),
                             _ev(stop["time"], "medication_stopped", f"{old.name} stopped because of {why}", reason["source"],
                                 reason["verification"], reason["hospital"], reason["by"], {"type": "medication_reason", "id": reason["id"]}),
                             again]
                    out.append(_finding(
                        "resurrection", f"resurrection:{old.id}:{reason['id']}:{again['ref']['id']}",
                        f"Previously stopped medication prescribed again: {ing}",
                        f"{old.name} was stopped ({reason['hospital'] or 'hospital not recorded'}) because of {why}. "
                        f"The same medicine ({ing}) was prescribed again later. Please review the earlier reaction before continuing. "
                        f"Vēr does not block prescriptions.", chain, {"ingredient": ing}))
    return out


def s_label(s: Snapshot, reason: dict) -> str | None:
    for sym in s.symptoms:
        if sym["id"] in (reason["condition_id"], reason["observation_id"]):
            return sym["text"]
    return None


# ------------------------------------------------------------------- C. orphan

def orphan(s: Snapshot) -> list[dict]:
    out = []
    review = timedelta(days=RULES["indication_review_days"])
    cond_status = {x["id"]: x for x in s.symptoms if x["kind"] == "condition"}
    for m in s.meds:
        if m.status != "active":
            continue
        mine = [r for r in s.reasons if r["medication_id"] == m.id]
        treats = [r for r in mine if r["relation"] == "treats"]
        unknown = [r for r in mine if r["relation"] == "reason_unknown"]
        base = [_prescribed_ev(m)]
        if not treats:
            chain = base + [_ev(r["time"], "reason_unknown", "Recorded: purpose not known" + (f" — {r['text']}" if r["text"] else ""),
                                r["source"], r["verification"], r["hospital"], r["by"], {"type": "medication_reason", "id": r["id"]}) for r in unknown]
            out.append(_finding("orphan", f"orphan:unknown_indication:{m.id}", f"No recorded reason for active medication: {m.name}",
                                f"{m.name} is active but no record says what it treats"
                                + (" and someone recorded that its purpose is not known" if unknown else "") +
                                ". An unknown reason does not mean the medicine is unnecessary; it may simply not have been documented.",
                                chain, {"kind": "unknown_indication"}))
            continue
        resolved = [r for r in treats if r["condition_id"] in cond_status and cond_status[r["condition_id"]]["status"] in ("resolved", "historical")]
        for r in resolved:
            c = cond_status[r["condition_id"]]
            chain = base + [_ev(r["time"], "reason", f"Prescribed for {c['text']}", r["source"], r["verification"], r["hospital"], r["by"],
                                {"type": "medication_reason", "id": r["id"]}),
                            _ev(c["time"], "condition", f"{c['text']}: status {c['status']}", c["source"], c["verification"], None, c["by"],
                                {"type": "condition", "id": c["id"]})]
            out.append(_finding("orphan", f"orphan:condition_resolved:{m.id}:{r['id']}", f"Medication linked to a condition marked {c['status']}: {m.name}",
                                f"{m.name} was recorded as treating {c['text']}, which is now marked {c['status']}. "
                                "This does not by itself mean the medicine should stop; please review the indication.",
                                chain, {"kind": "condition_resolved"}))
        if not resolved and all(r["verification"] != "verified" for r in treats):
            chain = base + [_ev(r["time"], "reason", f"Reason recorded: {r['text'] or s_label(s, r) or 'linked record'}", r["source"],
                                r["verification"], r["hospital"], r["by"], {"type": "medication_reason", "id": r["id"]}) for r in treats]
            out.append(_finding("orphan", f"orphan:unverified_indication:{m.id}", f"Reason for {m.name} is unverified",
                                f"The only recorded reasons for {m.name} come from unverified reports. A clinician has not confirmed them.",
                                chain, {"kind": "unverified_indication"}))
        elif not resolved and max(r["time"] for r in treats) < s.now - review:
            latest = max(treats, key=lambda r: r["time"])
            chain = base + [_ev(latest["time"], "reason", f"Reason last recorded: {latest['text'] or s_label(s, latest) or 'linked record'}",
                                latest["source"], latest["verification"], latest["hospital"], latest["by"],
                                {"type": "medication_reason", "id": latest["id"]})]
            out.append(_finding("orphan", f"orphan:not_reviewed:{m.id}", f"Reason for {m.name} not reviewed in over {RULES['indication_review_days']} days",
                                f"The reason for {m.name} was last recorded on {latest['time'].date().isoformat()}. "
                                "It may still be correct; this only notes that it has not been reviewed recently.",
                                chain, {"kind": "not_reviewed"}))
    return out


# ------------------------------------------------------- D. false failure context

def adherence(s: Snapshot, meds: list[Med], end: datetime) -> dict:
    start = end - timedelta(days=RULES["false_failure_window_days"])
    taken = missed = 0
    days_reported: set = set()
    items = []
    for m in meds:
        for e in m.events:
            if start <= e["time"] < end and e["type"] in ("patient_reported_taken", "patient_reported_missed"):
                if e["type"] == "patient_reported_taken":
                    taken += 1
                else:
                    missed += 1
                days_reported.add(e["time"].date())
                items.append(_ev(e["time"], "dose_report", f"{m.name}: reported {'taken' if e['type'].endswith('taken') else 'missed'}",
                                 e["source"], e["verification"], None, e["by"], {"type": "medication_event", "id": e["id"]}))
    first_start = min((m.start for m in meds), default=start)
    window_days = (end - max(start, first_start)).days
    return {"window_days": RULES["false_failure_window_days"], "reported_taken": taken, "reported_missed": missed,
            "days_with_no_report": max(0, window_days - len(days_reported)), "items": items}


def false_failure(s: Snapshot) -> list[dict]:
    out = []
    for m in s.meds:
        for r in s.reasons:
            if r["medication_id"] != m.id or r["relation"] != "changed_because" or r["category"] != "ineffective":
                continue
            ev = next((e for e in m.events if e["id"] == r["event_id"]), None)
            when = ev["time"] if ev else r["time"]
            a = adherence(s, [m], when)
            if a["reported_missed"] < RULES["false_failure_min_missed"]:
                continue
            total = a["reported_taken"] + a["reported_missed"]
            chain = [_prescribed_ev(m)] + a["items"] + [
                _ev(when, "medication_changed", f"{m.name} changed: considered ineffective", r["source"], r["verification"],
                    r["hospital"], r["by"], {"type": "medication_reason", "id": r["id"]})]
            out.append(_finding(
                "false_failure", f"false_failure:{m.id}:{r['id']}", f"Missed doses reported before escalation of {m.name}",
                f"In the {a['window_days']} days before {m.name} was changed as ineffective, the patient reported "
                f"{a['reported_missed']} of {total} recorded doses as missed, and {a['days_with_no_report']} days have no report at all. "
                "Missing reports are not confirmed missed doses, and missed doses are not proven to explain the result.",
                chain, {"adherence": {k: v for k, v in a.items() if k != "items"}}))
    return out


DETECTORS = {"cascade": cascade, "resurrection": resurrection, "orphan": orphan, "false_failure": false_failure}


def run_all(s: Snapshot) -> list[dict]:
    found = []
    for name in sorted(DETECTORS):
        found.extend(DETECTORS[name](s))
    seen, unique = set(), []
    for f in sorted(found, key=lambda f: f["fingerprint"]):
        if f["fingerprint"] not in seen:
            seen.add(f["fingerprint"])
            unique.append(f)
    return unique
