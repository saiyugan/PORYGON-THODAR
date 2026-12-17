"""Automatic hourly health reports.

Rules
- Windows are whole UTC hours [HH:00, HH+1:00). A window is reported only
  after it has ended (now >= window_end + GRACE).
- A patient is reported for every hour in which they had a registered device
  (from its registration hour until deregistration). Patients who never
  registered a device get no hourly reports.
- Measurements are assigned to windows by their own `observed_at`, never by
  the time they arrived.
- Idempotent: one row per (patient, window_start), enforced by a unique index.
  Running the job twice, or on two processes, cannot create duplicates.
- Restart recovery: nothing is kept in memory; each run looks for missing
  windows in the database, oldest first (at most MAX_CATCH_UP per patient per
  run, so a long outage is worked off over a few runs instead of all at once).
- Late data: if anything in a window was recorded after its report was
  generated, and the window ended less than LATE_DATA_DAYS ago, the report is
  regenerated in place with revision + 1. Older late data still appears in the
  full record, but the hourly report is not reissued (documented policy).
- Raw readings are never copied or altered; reports reference them by window.
- No interpretation: summaries are descriptive statistics only. Missing data is
  reported as missing, never filled in.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import utcnow
from .models import (DataSource, Device, DeviceEvent, Encounter, FollowUp, HourlyReport, MedicalCondition,
                     Medication, MedicationEvent, Observation, ReportStatus)
from .observation_codes import NUMERIC, OBSERVATION_CODES

HOUR = timedelta(hours=1)
GRACE = timedelta(minutes=2)       # let readings sent at the end of an hour arrive
MAX_CATCH_UP = 168                 # windows per patient per run (7 days)
LATE_DATA_DAYS = 7
GAP_MINUTES = 5                    # no reading for longer than this counts as a gap
WEARABLE_SOURCES = (DataSource.DEVICE_MEASURED, DataSource.SIMULATED, DataSource.RECORDED_REPLAY)
REPORTED_SOURCES = (DataSource.PATIENT_REPORTED, DataSource.CAREGIVER_REPORTED, DataSource.HEALTH_WORKER_RECORDED)


def floor_hour(t: datetime) -> datetime:
    return t.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def _iso(t: datetime | None) -> str | None:
    return t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if t else None


# ------------------------------------------------------------------ building one report

def _gaps(times: list[datetime], start: datetime, end: datetime) -> list[dict]:
    """Intervals longer than GAP_MINUTES with no reading (including at the
    start and end of the window)."""
    limit = timedelta(minutes=GAP_MINUTES)
    points = [start] + sorted(times) + [end]
    out = []
    for a, b in zip(points, points[1:]):
        if b - a > limit:
            out.append({"from": _iso(a), "to": _iso(b), "minutes": round((b - a).total_seconds() / 60, 1)})
    return out


def _numeric_summary(values: list[tuple[datetime, float]]) -> dict:
    vals = [v for _, v in sorted(values)]
    first, last = vals[0], vals[-1]
    return {
        "count": len(vals), "min": min(vals), "max": max(vals),
        "mean": round(statistics.fmean(vals), 2), "median": round(statistics.median(vals), 2),
        "first": first, "last": last, "change": round(last - first, 2),
        "trend": "rose" if last > first else "fell" if last < first else "unchanged",
    }


def build_report(db: Session, patient_id: str, start: datetime) -> tuple[ReportStatus, int, dict]:
    end = start + HOUR
    in_window = lambda col: (col >= start) & (col < end)  # noqa: E731

    obs = list(db.scalars(select(Observation).where(Observation.patient_id == patient_id,
                                                    in_window(Observation.observed_at))
                          .order_by(Observation.observed_at)))
    wearable = [o for o in obs if o.source in WEARABLE_SOURCES]
    reported = [o for o in obs if o.source in REPORTED_SOURCES]
    clinical = [o for o in obs if o.source not in WEARABLE_SOURCES and o.source not in REPORTED_SOURCES]

    measurements: dict[str, dict] = {}
    for o in wearable:
        m = measurements.setdefault(o.code, {"unit": o.unit, "readings": 0, "sources": set(), "_v": [], "_t": []})
        m["readings"] += 1
        m["sources"].add(o.source.value)
        m["_t"].append(o.observed_at)
        if o.value_number is not None and OBSERVATION_CODES.get(o.code, ("", ()))[0] == NUMERIC:
            m["_v"].append((o.observed_at, o.value_number))
    for code, m in measurements.items():
        m["summary"] = _numeric_summary(m["_v"]) if m["_v"] else None
        m["gaps"] = _gaps(m["_t"], start, end)
        m["sources"] = sorted(m["sources"])
        del m["_v"], m["_t"]

    devices = list(db.scalars(select(Device).where(Device.patient_id == patient_id, Device.registered_at < end,
                                                   or_(Device.deregistered_at.is_(None), Device.deregistered_at > start))))
    dev_events = list(db.scalars(select(DeviceEvent).where(DeviceEvent.patient_id == patient_id,
                                                           in_window(DeviceEvent.occurred_at))
                                 .order_by(DeviceEvent.occurred_at)))
    med_events = list(db.execute(select(MedicationEvent, Medication).join(Medication, MedicationEvent.medication_id == Medication.id)
                                 .where(MedicationEvent.patient_id == patient_id, in_window(MedicationEvent.occurred_at))
                                 .order_by(MedicationEvent.occurred_at)))
    encounters = list(db.scalars(select(Encounter).where(Encounter.patient_id == patient_id, in_window(Encounter.started_at))))
    follow_ups = list(db.scalars(select(FollowUp).where(FollowUp.patient_id == patient_id, in_window(FollowUp.created_at))))
    conditions = list(db.scalars(select(MedicalCondition).where(MedicalCondition.patient_id == patient_id,
                                                                in_window(MedicalCondition.recorded_at))))

    all_times = [o.observed_at for o in wearable]
    overall_gaps = _gaps(all_times, start, end)
    disconnections = [e for e in dev_events if e.event_type in ("disconnected", "transmission_error")]
    # Hardware capabilities are not assumed: "expected" means types this
    # patient's devices have actually sent at some point.
    expected = sorted(db.scalars(select(Observation.code).where(Observation.patient_id == patient_id,
                                                                Observation.device_id.is_not(None)).distinct()))
    quality = {
        "registered_devices": [{"id": d.id, "serial": d.serial, "kind": d.kind.value} for d in devices],
        "wearable_reading_count": len(wearable),
        "measurement_types_received": sorted(measurements),
        "measurement_types_not_received": [c for c in expected if c not in measurements],
        "gaps_without_any_reading": overall_gaps,
        "device_events": [{"time": _iso(e.occurred_at), "event": e.event_type, "detail": e.detail} for e in dev_events],
        "disconnection_count": len(disconnections),
        "simulated_data_present": any(o.source == DataSource.SIMULATED for o in wearable),
        "note": ("No wearable readings were received in this hour." if not wearable else
                 "Readings with gaps or device interruptions; values are shown only where received." if (overall_gaps or disconnections)
                 else "Readings received throughout the hour."),
    }
    if not wearable:
        status = ReportStatus.NO_DATA
    elif overall_gaps or disconnections:
        status = ReportStatus.PARTIAL
    else:
        status = ReportStatus.COMPLETE

    summary = {
        "window_start": _iso(start), "window_end": _iso(end),
        "measurements": measurements,
        "medication_events": [{
            "time": _iso(ev.occurred_at), "medication": med.name, "dose": med.dose, "frequency": med.frequency,
            "event_type": ev.event_type.value, "source": ev.source.value, "verification": ev.verification.value, "note": ev.note,
        } for ev, med in med_events],
        "patient_reported": [{
            "time": _iso(o.observed_at), "code": o.code, "value_text": o.value_text, "value_number": o.value_number,
            "unit": o.unit, "source": o.source.value,
        } for o in reported],
        "clinical_observations": [{
            "time": _iso(o.observed_at), "code": o.code, "value_text": o.value_text, "value_number": o.value_number,
            "unit": o.unit, "source": o.source.value, "verification": o.verification.value,
        } for o in clinical],
        "other_events": (
            [{"time": _iso(e.started_at), "type": "encounter", "detail": f"{e.encounter_type.value} encounter started"} for e in encounters]
            + [{"time": _iso(f.created_at), "type": "follow_up", "detail": f"Follow-up requested: {f.description}"} for f in follow_ups]
            + [{"time": _iso(c.recorded_at), "type": "condition", "detail": f"Condition recorded: {c.name}"} for c in conditions]),
        "data_quality": quality,
        "disclaimer": "Descriptive summary of recorded data only. Not a diagnosis. Missing data is shown as missing.",
    }
    return status, len(wearable), summary


# ------------------------------------------------------------------ the job

def _coverage_start(db: Session, patient_id: str) -> datetime | None:
    first = db.scalar(select(func.min(Device.registered_at)).where(Device.patient_id == patient_id))
    return floor_hour(first) if first else None


def _covered(devices: list[Device], start: datetime) -> bool:
    end = start + HOUR
    return any(d.registered_at < end and (d.deregistered_at is None or d.deregistered_at > start) for d in devices)


def _latest_change(db: Session, patient_id: str, start: datetime) -> datetime | None:
    end = start + HOUR
    candidates = [
        db.scalar(select(func.max(Observation.recorded_at)).where(Observation.patient_id == patient_id,
                                                                   Observation.observed_at >= start, Observation.observed_at < end)),
        db.scalar(select(func.max(MedicationEvent.recorded_at)).where(MedicationEvent.patient_id == patient_id,
                                                                       MedicationEvent.occurred_at >= start, MedicationEvent.occurred_at < end)),
        db.scalar(select(func.max(DeviceEvent.recorded_at)).where(DeviceEvent.patient_id == patient_id,
                                                                   DeviceEvent.occurred_at >= start, DeviceEvent.occurred_at < end)),
    ]
    found = [c for c in candidates if c is not None]
    return max(found) if found else None


def run(db: Session, now: datetime | None = None) -> dict:
    """Generate missing reports and refresh late-data reports. Safe to call
    repeatedly and concurrently. Returns counts for logging and tests."""
    now = now or utcnow()
    last_complete_start = floor_hour(now - GRACE) - HOUR
    stats = {"created": 0, "refreshed": 0, "patients": 0, "skipped_duplicates": 0}
    patient_ids = list(db.scalars(select(Device.patient_id).distinct()))
    for pid in patient_ids:
        stats["patients"] += 1
        first = _coverage_start(db, pid)
        if first is None or first > last_complete_start:
            continue
        devices = list(db.scalars(select(Device).where(Device.patient_id == pid)))
        existing = {r.window_start: r for r in db.scalars(select(HourlyReport).where(
            HourlyReport.patient_id == pid, HourlyReport.window_start >= first))}
        created_here = 0
        t = first
        while t <= last_complete_start and created_here < MAX_CATCH_UP:
            if _covered(devices, t):
                rep = existing.get(t)
                if rep is None:
                    status, n, summary = build_report(db, pid, t)
                    db.add(HourlyReport(patient_id=pid, window_start=t, window_end=t + HOUR, generated_at=now,
                                        status=status, measurement_count=n, summary_json=json.dumps(summary)))
                    try:
                        db.commit()
                        stats["created"] += 1
                        created_here += 1
                    except IntegrityError:  # another run created it first
                        db.rollback()
                        stats["skipped_duplicates"] += 1
                elif now - (t + HOUR) <= timedelta(days=LATE_DATA_DAYS):
                    changed = _latest_change(db, pid, t)
                    if changed is not None and changed > rep.generated_at:
                        status, n, summary = build_report(db, pid, t)
                        rep.status, rep.measurement_count, rep.summary_json = status, n, json.dumps(summary)
                        rep.generated_at, rep.revision = now, rep.revision + 1
                        db.commit()
                        stats["refreshed"] += 1
            t += HOUR
    return stats


def report_view(rep: HourlyReport, db: Session | None = None, with_readings: bool = False) -> dict:
    data = {
        "id": rep.id, "patient_id": rep.patient_id, "window_start": rep.window_start, "window_end": rep.window_end,
        "generated_at": rep.generated_at, "status": rep.status.value, "revision": rep.revision,
        "measurement_count": rep.measurement_count, "summary": json.loads(rep.summary_json),
    }
    if with_readings and db is not None:
        rows = db.scalars(select(Observation).where(
            Observation.patient_id == rep.patient_id, Observation.observed_at >= rep.window_start,
            Observation.observed_at < rep.window_end, Observation.source.in_(WEARABLE_SOURCES))
            .order_by(Observation.observed_at))
        data["readings"] = [{"time": o.observed_at, "code": o.code, "value": o.value_number, "unit": o.unit,
                             "quality": o.quality.value, "source": o.source.value, "device_id": o.device_id} for o in rows]
    return data
