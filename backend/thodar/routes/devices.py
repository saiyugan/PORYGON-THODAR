"""Wearable registration and the wrist-unit ingestion endpoint.

Device contract: docs/thodar_device_contract.md. The wrist unit (or the
software simulator) authenticates with the device key it received once at
registration. Readings are stored as observations of the device's registered
patient; the patient id is never taken from the message.
"""
from __future__ import annotations

import math
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import audit
from ..db import utcnow
from ..deps import current_user, get_db
from ..models import (DataSource, Device, DeviceEvent, DeviceKind, DeviceStatus, Observation, User,
                      Verification)
from ..observation_codes import NUMERIC, OBSERVATION_CODES
from ..permissions import Access, require_access
from ..schemas import DeviceOut, DeviceRegisteredOut, DeviceRegisterIn, IngestIn, IngestResultOut, ItemList, as_list
from ..security import new_session_token, token_digest

router = APIRouter(tags=["wearable devices"])
SELF_ONLY = (Access.SELF,)
MAX_FUTURE = timedelta(minutes=5)     # tolerate small clock drift on the device
MAX_AGE = timedelta(days=7)           # store-and-forward window for the wrist unit


@router.post("/patients/{patient_id}/devices", response_model=DeviceRegisteredOut, status_code=201)
def register_device(patient_id: str, body: DeviceRegisterIn, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    """The patient registers their own wearable. The device key in the reply
    is shown once and must be configured on the wrist unit."""
    require_access(db, user, patient_id, "device.register", SELF_ONLY)
    if db.scalar(select(Device.id).where(Device.serial == body.serial, Device.status == DeviceStatus.ACTIVE)):
        raise HTTPException(409, "A device with this serial number is already registered.")
    old = None
    if body.replaces_device_id:
        old = db.get(Device, body.replaces_device_id)
        if old is None or old.patient_id != patient_id or old.status != DeviceStatus.ACTIVE:
            raise HTTPException(422, "replaces_device_id must be one of your active devices.")
    key = new_session_token()
    dev = Device(serial=body.serial, kind=body.kind, label=body.label, patient_id=patient_id,
                 key_hash=token_digest(key), registered_by_user_id=user.id)
    db.add(dev)
    db.flush()
    if old is not None:
        old.status, old.deregistered_at, old.replaced_by_device_id = DeviceStatus.DEREGISTERED, utcnow(), dev.id
        audit.record(db, user, "device.deregister", patient_id=patient_id, target_type="device", target_id=old.id)
    audit.record(db, user, "device.register", patient_id=patient_id, target_type="device", target_id=dev.id)
    db.commit()
    return DeviceRegisteredOut.model_validate({**DeviceOut.model_validate(dev).model_dump(), "device_key": key})


@router.get("/patients/{patient_id}/devices", response_model=ItemList[DeviceOut])
def list_devices(patient_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "device.list")
    items = list(db.scalars(select(Device).where(Device.patient_id == patient_id).order_by(Device.registered_at.desc())))
    return as_list(items)


@router.post("/patients/{patient_id}/devices/{device_id}/deregister", response_model=DeviceOut)
def deregister_device(patient_id: str, device_id: str, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    require_access(db, user, patient_id, "device.deregister", SELF_ONLY)
    dev = db.get(Device, device_id)
    if dev is None or dev.patient_id != patient_id:
        raise HTTPException(404, "Device not found for this patient.")
    if dev.status == DeviceStatus.ACTIVE:
        dev.status, dev.deregistered_at = DeviceStatus.DEREGISTERED, utcnow()
        audit.record(db, user, "device.deregister", patient_id=patient_id, target_type="device", target_id=dev.id)
        db.commit()
    return dev


@router.post("/ingest", response_model=IngestResultOut)
def ingest(body: IngestIn, x_thodar_device_key: str | None = Header(default=None), db: Session = Depends(get_db)):
    """Readings and status events from a registered wrist unit or simulator."""
    dev = db.scalar(select(Device).where(Device.key_hash == token_digest(x_thodar_device_key or "")))
    if dev is None or dev.status != DeviceStatus.ACTIVE or dev.serial != body.serial:
        raise HTTPException(401, "Unknown, deregistered or mismatched device.")
    now = utcnow()
    source = DataSource.SIMULATED if dev.kind == DeviceKind.SIMULATOR else DataSource.DEVICE_MEASURED
    rejected, accepted, duplicates, seen = [], 0, 0, set()
    for i, m in enumerate(body.measurements):
        spec = OBSERVATION_CODES.get(m.type)
        problem = None
        if spec is None or spec[0] != NUMERIC:
            problem = "unknown measurement type"
        elif m.value is None or not math.isfinite(m.value):
            problem = "missing or non-finite value (not stored; missing data stays missing)"
        elif m.unit not in spec[1]:
            problem = f"unit must be {' or '.join(spec[1])}"
        elif m.observed_at > now + MAX_FUTURE:
            problem = "timestamp is in the future"
        elif m.observed_at < now - MAX_AGE or m.observed_at < dev.registered_at - MAX_FUTURE:
            problem = "timestamp is too old or before the device was registered"
        if problem:
            rejected.append({"index": i, "type": m.type, "reason": problem})
            continue
        key = f"{dev.id}|{m.type}|{m.observed_at.astimezone(timezone.utc).isoformat()}"
        if key in seen or db.scalar(select(Observation.id).where(Observation.ingest_key == key)):
            duplicates += 1
            continue
        seen.add(key)
        db.add(Observation(patient_id=dev.patient_id, code=m.type, value_number=m.value, unit=m.unit,
                           observed_at=m.observed_at, source=source, quality=m.quality,
                           verification=Verification.UNVERIFIED, recorded_by_user_id=dev.registered_by_user_id,
                           device_id=dev.id, ingest_key=key))
        accepted += 1
    events = 0
    for e in body.status_events:
        key = f"{dev.id}|{e.event}|{e.occurred_at.astimezone(timezone.utc).isoformat()}"
        if key in seen or db.scalar(select(DeviceEvent.id).where(DeviceEvent.ingest_key == key)):
            continue
        seen.add(key)
        db.add(DeviceEvent(device_id=dev.id, patient_id=dev.patient_id, event_type=e.event, occurred_at=e.occurred_at,
                           detail=e.detail, ingest_key=key))
        dev.last_status = e.event
        events += 1
    dev.last_seen_at = now
    if body.measurements and not body.status_events:
        dev.last_status = "connected"
    try:
        db.commit()
    except IntegrityError:  # a concurrent re-send stored the same readings first
        db.rollback()
        raise HTTPException(409, "Some readings were stored by a concurrent request; re-send the batch.") from None
    return IngestResultOut(accepted=accepted, duplicates=duplicates, rejected=rejected, status_events_accepted=events)
