"""QR link to the patient's complete record.

Management (patient only, signed in): create/regenerate, show, revoke.
Public page /r/{token}: no login, opens in any phone browser and shows the
complete record, hourly reports and documents. Possession of an active link
is the access mechanism (approved product decision). Each visit is written to
the patient's access history; revoked or unknown tokens show a generic page.
"""
from __future__ import annotations

import io
import secrets
from datetime import date, datetime, timedelta, timezone
from html import escape

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, full_record
from ..db import utcnow
from ..deps import current_user, get_db
from ..models import Document, HourlyReport, Patient, QrAccess, QrStatus, User
from ..permissions import Access, require_access
from ..reports import report_view
from ..schemas import QrOut
from .record_extra import document_path, document_response

router = APIRouter(tags=["QR full-record link"])
SELF_ONLY = (Access.SELF,)
PAGE_HEADERS = {
    "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
}


def _url(request: Request, token: str) -> str:
    return f"{request.app.state.settings.public_base_url}/r/{token}"


def _qr_out(request: Request, q: QrAccess) -> QrOut:
    url = _url(request, q.token)
    buf = io.BytesIO()  # standalone SVG with namespace, so it also works as an <img> data URI
    segno.make(url, error="m").save(buf, kind="svg", scale=6, border=2, dark="#111", light="#fff",
                                    xmldecl=False, svgns=True, nl=False)
    svg = buf.getvalue().decode("utf-8")
    return QrOut(status=q.status, url=url, svg=svg, created_at=q.created_at, last_used_at=q.last_used_at)


def _active(db: Session, patient_id: str) -> QrAccess | None:
    return db.scalar(select(QrAccess).where(QrAccess.patient_id == patient_id, QrAccess.status == QrStatus.ACTIVE))


@router.post("/patients/{patient_id}/qr", response_model=QrOut, status_code=201)
def create_qr(patient_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create the QR link, or regenerate it (the previous link stops working)."""
    require_access(db, user, patient_id, "qr.create", SELF_ONLY)
    old = _active(db, patient_id)
    if old is not None:
        old.status, old.revoked_at = QrStatus.REVOKED, utcnow()
        audit.record(db, user, "qr.revoke", patient_id=patient_id, target_type="qr", target_id=old.id)
        db.flush()
    q = QrAccess(patient_id=patient_id, token=secrets.token_urlsafe(32), created_by_user_id=user.id)
    db.add(q)
    db.flush()
    audit.record(db, user, "qr.create", patient_id=patient_id, target_type="qr", target_id=q.id)
    db.commit()
    return _qr_out(request, q)


@router.get("/patients/{patient_id}/qr", response_model=QrOut)
def get_qr(patient_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "qr.view", SELF_ONLY)
    q = _active(db, patient_id)
    if q is None:
        raise HTTPException(404, "No active QR link. Create one first.")
    return _qr_out(request, q)


@router.post("/patients/{patient_id}/qr/revoke", status_code=204)
def revoke_qr(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "qr.revoke", SELF_ONLY)
    q = _active(db, patient_id)
    if q is not None:
        q.status, q.revoked_at = QrStatus.REVOKED, utcnow()
        audit.record(db, user, "qr.revoke", patient_id=patient_id, target_type="qr", target_id=q.id)
        db.commit()


# ============================================================== public pages

def _resolve(db: Session, token: str) -> tuple[QrAccess, Patient] | None:
    if not (20 <= len(token) <= 64):
        return None
    q = db.scalar(select(QrAccess).where(QrAccess.token == token))
    if q is None or q.status != QrStatus.ACTIVE:
        return None
    return q, db.get(Patient, q.patient_id)


def _log_visit(db: Session, q: QrAccess, action: str, target_type: str, target_id: str | None) -> None:
    q.last_used_at = utcnow()
    audit.record(db, None, action, patient_id=q.patient_id, target_type=target_type, target_id=target_id,
                 actor_role="qr_link")
    db.commit()


NOT_AVAILABLE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>THODAR</title><style>body{font:16px/1.5 system-ui,sans-serif;margin:0;padding:32px 20px;color:#1b1f24;background:#f4f6f8}
main{max-width:520px;margin:auto;background:#fff;border-radius:12px;padding:24px;border:1px solid #dde2e7}</style></head>
<body><main><h1>Record not available</h1><p>This THODAR link is not active. It may have been replaced or revoked by its owner.</p>
<p>In an emergency, call <b>112</b>.</p></main></body></html>"""


def _not_available() -> HTMLResponse:
    return HTMLResponse(NOT_AVAILABLE, status_code=404, headers=PAGE_HEADERS)


class Fmt:
    """Formatting in the patient's display time zone (stored times are UTC)."""

    def __init__(self, offset_minutes: int):
        self.tz = timezone(timedelta(minutes=offset_minutes))
        sign = "+" if offset_minutes >= 0 else "-"
        self.label = f"UTC{sign}{abs(offset_minutes) // 60:02d}:{abs(offset_minutes) % 60:02d}"

    def dt(self, v) -> str:
        if not isinstance(v, datetime):
            return "—"
        return v.astimezone(self.tz).strftime("%d %b %Y, %H:%M")

    def time(self, v) -> str:
        if isinstance(v, str):
            v = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v.astimezone(self.tz).strftime("%H:%M") if isinstance(v, datetime) else "—"

    @staticmethod
    def d(v) -> str:
        return v.strftime("%d %b %Y") if isinstance(v, date) else "—"


def e(v) -> str:
    return escape("—" if v is None or v == "" else str(v))


LABEL = {
    "heart_rate": "Heart rate", "spo2": "SpO₂", "temperature": "Temperature", "resp_rate": "Respiratory rate",
    "bp_systolic": "Blood pressure (systolic)", "bp_diastolic": "Blood pressure (diastolic)",
    "blood_glucose": "Blood glucose", "body_weight": "Body weight", "symptom": "Symptom",
    "clinical_observation": "Clinical observation",
}
EVENT = {
    "prescribed": "Prescribed (not proof of intake)", "dispensed": "Dispensed (not proof of intake)",
    "administered": "Administered by staff", "patient_reported_taken": "Reported taken (unverified)",
    "patient_reported_missed": "Reported missed", "discontinued": "Discontinued", "changed": "Changed",
    "status_unknown": "Status unknown",
}
SOURCE = {"clinician_entered": "clinician", "patient_reported": "patient report", "caregiver_reported": "caregiver report",
          "device_measured": "wearable", "simulated": "SIMULATED", "recorded_replay": "recorded replay",
          "imported_document": "from a document"}

CSS = """*{box-sizing:border-box}body{font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;color:#1b1f24;background:#f4f6f8}
header{background:#0f3d3a;color:#fff;padding:16px 18px}header h1{margin:0;font-size:22px}header p{margin:2px 0 0;opacity:.85;font-size:13px}
.emerg{background:#b42318;color:#fff;padding:10px 18px;font-weight:600;font-size:14px}
nav{position:sticky;top:0;z-index:2;background:#fff;border-bottom:1px solid #dde2e7;padding:8px 10px;overflow-x:auto;white-space:nowrap}
nav a{display:inline-block;padding:6px 10px;margin-right:4px;border-radius:999px;background:#eef2f5;color:#0f3d3a;text-decoration:none;font-size:13px;font-weight:600}
main{max-width:860px;margin:auto;padding:12px}section{background:#fff;border:1px solid #dde2e7;border-radius:12px;padding:14px 16px;margin:12px 0}
h2{font-size:17px;margin:0 0 10px}h3{font-size:15px;margin:12px 0 6px}.muted{color:#5b6670;font-size:13px}
.item{border-top:1px solid #edf0f3;padding:9px 0}.item:first-of-type{border-top:0}
.b{display:inline-block;font-size:11px;font-weight:700;padding:1px 7px;border-radius:999px;border:1px solid #c5ccd3;color:#3d4852;margin-left:4px;vertical-align:1px}
.b.warn{border-color:#d9a400;color:#8a6800}.b.err{border-color:#b42318;color:#b42318}.b.ok{border-color:#1a7f5a;color:#1a7f5a}.b.sim{border-color:#7a4cc2;color:#7a4cc2}
.allergy{background:#fff4f2;border-color:#f3c1b9}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:5px 6px;border-bottom:1px solid #edf0f3;vertical-align:top}
th{color:#5b6670;font-weight:600}.num{text-align:right;font-variant-numeric:tabular-nums}a{color:#0f5f59}.empty{color:#5b6670;font-style:italic}
footer{max-width:860px;margin:auto;padding:8px 14px 40px;color:#5b6670;font-size:12px}"""


def _page(title: str, body: str) -> HTMLResponse:
    html = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="robots" content="noindex,nofollow"><meta name="referrer" content="no-referrer"><title>{escape(title)}</title>'
            f"<style>{CSS}</style></head><body>{body}</body></html>")
    return HTMLResponse(html, headers=PAGE_HEADERS)


def _badge(text: str, tone: str = "") -> str:
    return f'<span class="b {tone}">{escape(text)}</span>'


def _src(source: str, verification: str | None = None) -> str:
    out = _badge(SOURCE.get(source, source), "sim" if source in ("simulated", "recorded_replay") else "")
    if verification:
        out += _badge(verification, "ok" if verification == "verified" else "warn")
    return out


def _value(code, num, text, unit) -> str:
    if num is not None:
        u = {"degC": "°C"}.get(unit, unit or "")
        return f"{num:g} {u}".strip()
    return text or "Unavailable"


@router.get("/r/{token}", response_class=HTMLResponse, include_in_schema=False)
def public_record(token: str, db: Session = Depends(get_db)):
    found = _resolve(db, token)
    if not found:
        return _not_available()
    q, patient = found
    rec = full_record.build(db, patient)
    _log_visit(db, q, "qr.view", "patient", patient.id)
    f = Fmt(patient.utc_offset_minutes)
    p = rec["patient"]
    name = " ".join(x for x in (p["given_name"], p["family_name"]) if x)
    age = None
    if p["date_of_birth"]:
        t = date.today()
        dob = p["date_of_birth"]
        age = t.year - dob.year - ((t.month, t.day) < (dob.month, dob.day))
    base = f"/r/{token}"
    sec = []

    allergies = "".join(
        f'<div class="item"><b>{e(a["substance"])}</b>{_badge(a["severity"], "err" if a["severity"] == "severe" else "warn")}'
        f'<div>Reaction: {e(a["reaction"])}</div><div class="muted">{e(a["notes"])} · recorded {f.dt(a["recorded_at"])} {_src(a["source"], a["verification"])}</div></div>'
        for a in rec["allergies"]) or '<p class="empty">No allergies recorded. This does not mean the patient has none.</p>'
    sec.append(f'<section id="allergies" class="allergy"><h2>Allergies</h2>{allergies}</section>')

    active_meds = [m for m in rec["medications"] if m["status"] == "active"]
    meds = "".join(_med(m, f) for m in active_meds) or '<p class="empty">No active medications recorded.</p>'
    past = [m for m in rec["medications"] if m["status"] != "active"]
    meds += ('<h3>Previous medications</h3>' + "".join(_med(m, f) for m in past)) if past else ""
    sec.append(f'<section id="medications"><h2>Medications</h2><p class="muted">A prescription is not proof the medicine was taken; '
               f'patient reports are unverified.</p>{meds}</section>')

    vf = "".join(
        f'<div class="item"><b>{e(x["title"])}</b>{_badge("automated review", "sim")}{_badge(x["status"], "ok" if x["status"] != "open" else "warn")}'
        f'<div>{e(x["explanation"])}</div><ol class="muted">'
        + "".join(f'<li>{f.dt(_t(c["time"]))} · {e(c["label"])}{" · " + e(c["hospital"]) if c.get("hospital") else ""} '
                  f'{_src(c["source"], c["verification"]) if c.get("source") else ""}</li>' for c in x["chain"])
        + f'</ol>{"<div class=muted>Clinician note: " + e(x["review_note"]) + "</div>" if x["review_note"] else ""}</div>'
        for x in rec["ver_findings"]) or '<p class="empty">No automated medication-review findings.</p>'
    sec.append(f'<section id="ver"><h2>Vēr medication review (automated)</h2><p class="muted">SYNTHETIC DATA — NOT CLINICALLY VALIDATED. '
               f'Rule-based prompts for clinician review, not diagnoses or proof of cause. Separate from what clinicians recorded.</p>{vf}</section>')

    conds = "".join(
        f'<div class="item"><b>{e(c["name"])}</b>{_badge(c["status"])}<div class="muted">Onset {f.d(c["onset_date"])} · '
        f'recorded {f.dt(c["recorded_at"])} by {e(c["recorded_by"])} {_src(c["source"], c["verification"])}</div>'
        f'{"<div>" + e(c["notes"]) + "</div>" if c["notes"] else ""}</div>'
        for c in rec["conditions"]) or '<p class="empty">No conditions or diagnoses recorded.</p>'
    sec.append(f'<section id="history"><h2>Medical history and diagnoses</h2>{conds}</section>')

    fus = "".join(
        f'<div class="item"><b>{e(x["description"])}</b>{_badge(x["status"], "warn" if x["status"] in ("requested", "scheduled") else "ok")}'
        f'{_badge("overdue", "err") if x["status"] in ("requested", "scheduled") and x["due_date"] and x["due_date"] < date.today() else ""}'
        f'<div class="muted">Due {f.d(x["due_date"])} · requested by {e(x["requested_by_hospital"])} · {f.dt(x["created_at"])}</div>'
        f'{"<div>Outcome: " + e(x["resolution_note"]) + " (" + f.dt(x["resolved_at"]) + ")</div>" if x["resolution_note"] else ""}</div>'
        for x in rec["follow_ups"]) or '<p class="empty">No follow-ups recorded.</p>'
    sec.append(f'<section id="followups"><h2>Follow-ups</h2>{fus}</section>')

    refs = "".join(
        f'<div class="item"><b>{e(x["from"])} → {e(x["to"])}</b>{_badge(x["status"], "ok" if x["status"] in ("seen", "closed") else "warn")}'
        f'<div>Reason recorded: {e(x["reason"])}</div><div class="muted">Sent {f.dt(x["created_at"])} by {e(x["created_by"])} · updated {f.dt(x["updated_at"])}</div>'
        f'{"<div>Outcome: " + e(x["outcome_note"]) + "</div>" if x["outcome_note"] else ""}</div>'
        for x in rec["referrals"]) or '<p class="empty">No referrals recorded.</p>'
    sec.append(f'<section id="referrals"><h2>Referrals</h2>{refs}</section>')

    encs = "".join(
        f'<div class="item"><b>{e(x["hospital"])}</b>{_badge(x["encounter_type"])}{_badge(x["status"])}'
        f'<div>{e(x["reason"])}</div><div class="muted">{f.dt(x["started_at"])} – {f.dt(x["ended_at"])} · {e(x["responsible_clinician"])}'
        f'{" · clinician-only notes exist (not shown)" if x["has_clinician_only_notes"] else ""}</div></div>'
        for x in rec["encounters"]) or '<p class="empty">No hospital visits recorded.</p>'
    sec.append(f'<section id="visits"><h2>Hospital visits</h2>{encs}</section>')

    docs = "".join(
        f'<div class="item"><a href="{base}/documents/{escape(d["id"])}">{e(d["title"])}</a>{_badge(d["category"].replace("_", " "))}'
        f'<div class="muted">{f.d(d["document_date"])} · {d["size_bytes"] // 1024 or 1} KB · {e(d["content_type"])} {_src(d["source"], d["verification"])}</div></div>'
        for d in rec["documents"]) or '<p class="empty">No documents uploaded.</p>'
    sec.append(f'<section id="documents"><h2>Reports and documents</h2>{docs}</section>')

    rows = "".join(
        f'<tr><td>{f.dt(o["observed_at"])}</td><td>{e(LABEL.get(o["code"], o["code"]))}</td>'
        f'<td>{e(_value(o["code"], o["value_number"], o["value_text"], o["unit"]))}</td><td>{_src(o["source"], o["verification"])}</td></tr>'
        for o in rec["observations"])
    sec.append(f'<section id="observations"><h2>Recorded observations and symptoms</h2>'
               f'{"<table><tr><th>When</th><th>What</th><th>Value</th><th>Source</th></tr>" + rows + "</table>" if rows else "<p class=empty>None recorded.</p>"}</section>')

    devs = "".join(
        f'<div class="item"><b>{e(d["label"] or "THODAR wearable")}</b> <span class="muted">serial {e(d["serial"])}</span>'
        f'{_badge(d["status"])}{_badge("simulator", "sim") if d["kind"] == "simulator" else ""}'
        f'<div class="muted">Registered {f.dt(d["registered_at"])} · last data {f.dt(d["last_seen_at"])} · last status {e(d["last_status"])}</div></div>'
        for d in rec["devices"]) or '<p class="empty">No wearable registered.</p>'
    latest = {}
    for r in rec["wearable_readings"]:
        latest.setdefault(r["code"], r)
    lrows = "".join(f'<tr><td>{e(LABEL.get(c, c))}</td><td class="num">{e(_value(c, r["value"], None, r["unit"]))}</td>'
                    f'<td>{f.dt(r["observed_at"])}</td><td>{_src(r["source"])}</td></tr>' for c, r in latest.items())
    sec.append(f'<section id="wearable"><h2>Wearable</h2>{devs}<h3>Latest readings</h3>'
               f'{"<table><tr><th>Measurement</th><th>Value</th><th>Time</th><th>Source</th></tr>" + lrows + "</table>" if lrows else "<p class=empty>No readings received.</p>"}'
               f'<p class="muted">{rec["wearable_readings_total"]} readings stored. Every reading is listed in the hourly report for its hour.</p></section>')

    reps = "".join(
        f'<tr><td><a href="{base}/reports/{escape(r["id"])}">{f.dt(r["window_start"])} – {f.time(r["window_end"])}</a></td>'
        f'<td>{_badge(r["status"].replace("_", " "), {"complete": "ok", "partial": "warn", "no_data": "err"}[r["status"]])}</td>'
        f'<td class="num">{r["measurement_count"]}</td></tr>' for r in rec["hourly_reports"])
    sec.append(f'<section id="reports"><h2>Hourly health reports</h2>'
               f'{"<table><tr><th>Hour</th><th>Status</th><th class=num>Readings</th></tr>" + reps + "</table>" if reps else "<p class=empty>No hourly reports yet. Reports start after a wearable is registered.</p>"}</section>')

    synthetic = _badge("SYNTHETIC DEMO RECORD", "sim") if p["is_synthetic"] else ""
    body = (f'<div class="emerg">Emergency? Call 112. This page is information for responders, not medical advice.</div>'
            f'<header><h1>{e(name)} {synthetic}</h1><p>{"Age " + str(age) if age is not None else "Age unavailable"} · '
            f'born {f.d(p["date_of_birth"])} · {e(p["sex"])} · THODAR ID {escape(p["id"][:8])}</p>'
            f'<p>Record last updated {f.dt(rec["last_updated"])} ({f.label})</p></header>'
            '<nav><a href="#allergies">Allergies</a><a href="#medications">Medications</a><a href="#ver">Vēr review</a><a href="#history">History</a>'
            '<a href="#followups">Follow-ups</a><a href="#referrals">Referrals</a><a href="#visits">Visits</a><a href="#documents">Documents</a>'
            '<a href="#observations">Observations</a><a href="#wearable">Wearable</a><a href="#reports">Hourly reports</a></nav>'
            f'<main>{"".join(sec)}</main><footer>Shown through the patient\'s THODAR QR link. Clinician-only notes are not included. '
            f'Times in {f.label}. THODAR is a prototype, not a certified medical device.</footer>')
    return _page(f"THODAR record: {name}", body)


def _t(v):
    return datetime.fromisoformat(v.replace("Z", "+00:00")) if isinstance(v, str) else v


RELATION = {"treats": "For", "triggered_by": "Possibly linked symptom", "stopped_because": "Stopped because",
            "changed_because": "Changed because", "restarted_after": "Restarted after", "reason_unknown": "Purpose not known"}


def _med(m: dict, f: Fmt) -> str:
    why = "".join(f'<li><b>{e(RELATION.get(r["relation"], r["relation"]))}:</b> {e(r["about"] or r["category"])} '
                  f'{_src(r["source"], r["verification"])} <span class="muted">{e(r["hospital"] or r["recorded_by"])} · {f.dt(r["recorded_at"])}</span></li>'
                  for r in m.get("reasons", []))
    reasons = f'<ul>{why}</ul>' if why else '<div class="empty">No reason recorded for this medication.</div>'
    evs = "".join(f'<li>{e(EVENT.get(x["event_type"], x["event_type"]))} · {f.dt(x["occurred_at"])} {_src(x["source"], x["verification"])}'
                  f'{" · " + e(x["note"]) if x["note"] else ""}</li>' for x in m["events"])
    return (f'<div class="item"><b>{e(m["name"])}</b>{_badge(m["status"])} {_src(m["source"], m["verification"])}'
            f'<div>{e(m["dose"])} · {e(m["frequency"])} · {e(m["route"])}</div>'
            f'<div class="muted">Prescriber {e(m["prescriber"])} · {e(m["hospital"])} · from {f.d(m["start_date"])} to {f.d(m["end_date"])}</div>'
            f'{reasons}'
            f'{"<ul class=muted>" + evs + "</ul>" if evs else "<div class=empty>No medication events recorded.</div>"}</div>')


@router.get("/r/{token}/reports/{report_id}", response_class=HTMLResponse, include_in_schema=False)
def public_report(token: str, report_id: str, db: Session = Depends(get_db)):
    found = _resolve(db, token)
    if not found:
        return _not_available()
    q, patient = found
    rep = db.get(HourlyReport, report_id)
    if rep is None or rep.patient_id != patient.id:
        return _not_available()
    data = report_view(rep, db, with_readings=True)
    _log_visit(db, q, "qr.report_view", "hourly_report", rep.id)
    f = Fmt(patient.utc_offset_minutes)
    s = data["summary"]
    dq = s["data_quality"]
    meas = "".join(
        f'<tr><td>{e(LABEL.get(c, c))}</td><td class="num">{m["readings"]}</td>'
        + (f'<td class="num">{m["summary"]["min"]:g}</td><td class="num">{m["summary"]["mean"]:g}</td><td class="num">{m["summary"]["max"]:g}</td>'
           f'<td>{e(m["summary"]["trend"])} ({m["summary"]["change"]:+g})</td>' if m["summary"] else '<td colspan="4">—</td>')
        + f'<td>{e(m["unit"])}</td></tr>' for c, m in s["measurements"].items())
    gaps = "".join(f'<li>{f.time(g["from"])}–{f.time(g["to"])} ({g["minutes"]:g} min without any reading)</li>' for g in dq["gaps_without_any_reading"])
    devev = "".join(f'<li>{f.time(x["time"])} {e(x["event"])} {e(x["detail"]) if x["detail"] else ""}</li>' for x in dq["device_events"])
    meds = "".join(f'<li>{f.time(x["time"])} {e(x["medication"])} {e(x["dose"])}: {e(EVENT.get(x["event_type"], x["event_type"]))} {_src(x["source"], x["verification"])}</li>'
                   for x in s["medication_events"])
    pr = "".join(f'<li>{f.time(x["time"])} {e(LABEL.get(x["code"], x["code"]))}: {e(_value(x["code"], x["value_number"], x["value_text"], x["unit"]))} {_src(x["source"])}</li>'
                 for x in s["patient_reported"])
    other_items = s["other_events"] + [
        {"time": c["time"], "detail": f'{LABEL.get(c["code"], c["code"])}: {_value(c["code"], c["value_number"], c["value_text"], c["unit"])}'}
        for c in s["clinical_observations"]]
    other = "".join(f'<li>{f.time(x["time"])} {e(x["detail"])}</li>' for x in sorted(other_items, key=lambda x: x["time"]))
    readings = "".join(f'<tr><td>{f.time(r["time"])}:{r["time"].astimezone(timezone.utc).strftime("%S")}</td><td>{e(LABEL.get(r["code"], r["code"]))}</td>'
                       f'<td class="num">{e(_value(r["code"], r["value"], None, r["unit"]))}</td><td>{e(r["quality"])}</td><td>{_src(r["source"])}</td></tr>'
                       for r in data["readings"])
    tone = {"complete": "ok", "partial": "warn", "no_data": "err"}[data["status"]]
    body = (f'<header><h1>Hourly health report</h1><p>{f.dt(rep.window_start)} – {f.time(rep.window_end)} ({f.label})</p>'
            f'<p>Generated {f.dt(rep.generated_at)} · revision {rep.revision}</p></header>'
            f'<nav><a href="/r/{escape(token)}#reports">← Back to full record</a></nav><main>'
            f'<section><h2>Status {_badge(data["status"].replace("_", " "), tone)}</h2><p>{e(dq["note"])}</p>'
            f'{"<p>" + _badge("includes simulated data", "sim") + "</p>" if dq["simulated_data_present"] else ""}'
            f'<p class="muted">{e(s["disclaimer"])}</p></section>'
            f'<section><h2>Measurements</h2>{"<table><tr><th>Measurement</th><th class=num>Readings</th><th class=num>Min</th><th class=num>Mean</th><th class=num>Max</th><th>Change</th><th>Unit</th></tr>" + meas + "</table>" if meas else "<p class=empty>No wearable readings were received in this hour.</p>"}'
            f'{"<p class=muted>Not received this hour: " + e(", ".join(LABEL.get(c, c) for c in dq["measurement_types_not_received"])) + "</p>" if dq["measurement_types_not_received"] else ""}</section>'
            f'<section><h2>Data quality and device status</h2><h3>Gaps</h3>{"<ul>" + gaps + "</ul>" if gaps else "<p class=empty>No gaps.</p>"}'
            f'<h3>Device events</h3>{"<ul>" + devev + "</ul>" if devev else "<p class=empty>None reported.</p>"}</section>'
            f'<section><h2>Medication events</h2>{"<ul>" + meds + "</ul>" if meds else "<p class=empty>None recorded this hour.</p>"}</section>'
            f'<section><h2>Patient-reported</h2>{"<ul>" + pr + "</ul>" if pr else "<p class=empty>Nothing reported this hour.</p>"}</section>'
            f'<section><h2>Other events</h2>{"<ul>" + other + "</ul>" if other else "<p class=empty>None.</p>"}</section>'
            f'<section><h2>All readings ({len(data["readings"])})</h2>{"<table><tr><th>Time</th><th>Measurement</th><th class=num>Value</th><th>Quality</th><th>Source</th></tr>" + readings + "</table>" if readings else "<p class=empty>No readings.</p>"}</section>'
            f'</main>')
    return _page("THODAR hourly report", body)


@router.get("/r/{token}/documents/{document_id}", include_in_schema=False)
def public_document(token: str, document_id: str, request: Request, db: Session = Depends(get_db)):
    found = _resolve(db, token)
    if not found:
        return _not_available()
    q, patient = found
    doc = db.get(Document, document_id)
    if doc is None or doc.patient_id != patient.id:
        return _not_available()
    _log_visit(db, q, "qr.document_view", "document", doc.id)
    return document_response(document_path(request, doc.id), doc)
