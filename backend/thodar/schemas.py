"""Request and response models.

Requests reject unknown fields, so a client cannot smuggle in values the
server sets itself (recorded_by, source for patients, hospital, ...).
Responses list their fields explicitly; password hashes, token hashes and
other internal columns are never serialised.
"""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import Annotated, Generic, TypeVar

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .models import (AllergySeverity, ConditionStatus, DataQuality, DataSource, DeviceKind, DeviceStatus,
                     DocumentCategory, EncounterStatus, EncounterType, FollowUpStatus,
                     GrantBasis, GrantRelationship, GrantStatus, MedicationEventType,
                     MedicationStatus, QrStatus, RecordStatus, Role, Verification)
from .security import MIN_PASSWORD_LENGTH

Str = lambda n: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=n)]
T = TypeVar("T")


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ItemList(BaseModel, Generic[T]):
    items: list[T]
    count: int


def as_list(items: list) -> dict:
    return {"items": items, "count": len(items)}


# ------------------------------------------------------------------ auth/users

class LoginIn(In):
    login: Str(80)
    password: Annotated[str, Field(min_length=1, max_length=200)]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    role: Role


class UserOut(Out):
    id: str
    login: str
    display_name: str
    role: Role
    hospital_id: str | None
    patient_id: str | None


class UserCreateIn(In):
    login: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=80,
                                            pattern=r"^[A-Za-z0-9._-]+$")]
    display_name: Str(120)
    password: Annotated[str, Field(min_length=MIN_PASSWORD_LENGTH, max_length=200)]
    role: Role

    @field_validator("role")
    @classmethod
    def hospital_roles_only(cls, v: Role) -> Role:
        if v not in (Role.CLINICIAN, Role.HOSPITAL_ADMIN, Role.COMMUNITY_HEALTH_WORKER):
            raise ValueError("hospital admins can create clinician, community_health_worker or hospital_admin accounts only")
        return v


class HospitalOut(Out):
    id: str
    name: str
    city: str | None
    state: str | None
    is_synthetic: bool


# -------------------------------------------------------------------- patients

class PatientCreateIn(In):
    given_name: Str(100)
    family_name: Str(100) | None = None
    date_of_birth: date | None = None
    sex: Annotated[str, StringConstraints(pattern=r"^(female|male|other|unknown)$")] | None = None

    @field_validator("date_of_birth")
    @classmethod
    def not_in_future(cls, v: date | None) -> date | None:
        if v is not None and v > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return v


class PatientOut(Out):
    id: str
    given_name: str
    family_name: str | None
    date_of_birth: date | None
    sex: str | None
    record_status: RecordStatus
    is_synthetic: bool
    created_at: datetime
    updated_at: datetime


# ------------------------------------------------------------------ encounters

class EncounterCreateIn(In):
    encounter_type: EncounterType
    status: EncounterStatus = EncounterStatus.IN_PROGRESS
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    reason: Str(500) | None = None
    clinical_notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10000)] | None = None

    @field_validator("ended_at")
    @classmethod
    def ends_after_start(cls, v, info):
        start = info.data.get("started_at")
        if v is not None and start is not None and v < start:
            raise ValueError("ended_at must not be before started_at")
        return v


class EncounterOut(Out):
    id: str
    patient_id: str
    hospital_id: str
    hospital_name: str
    encounter_type: EncounterType
    status: EncounterStatus
    started_at: datetime
    ended_at: datetime | None
    responsible_user_id: str
    responsible_user_name: str
    reason: str | None
    clinical_notes: str | None
    clinical_notes_restricted: bool = False


# ---------------------------------------------------------------- observations

class ObservationCreateIn(In):
    code: Str(40)
    value_number: float | None = None
    value_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)] | None = None
    unit: Str(20) | None = None
    observed_at: AwareDatetime
    encounter_id: str | None = None
    # Clinicians may set these; for patients and caregivers the server sets them.
    source: DataSource | None = None
    quality: DataQuality = DataQuality.UNKNOWN

    @field_validator("value_number")
    @classmethod
    def finite(cls, v):
        if v is not None and not math.isfinite(v):
            raise ValueError("value_number must be a finite number")
        return v


class ObservationOut(Out):
    id: str
    patient_id: str
    encounter_id: str | None
    code: str
    value_number: float | None
    value_text: str | None
    unit: str | None
    observed_at: datetime
    recorded_at: datetime
    source: DataSource
    quality: DataQuality
    verification: Verification
    recorded_by_user_id: str


# ----------------------------------------------------------------- medications

class MedicationCreateIn(In):
    name: Str(200)
    dose: Str(100) | None = None
    frequency: Str(100) | None = None
    route: Str(50) | None = None
    prescribing_encounter_id: str | None = None
    prescriber_name_text: Str(200) | None = None  # for medications reported by patients
    start_date: date | None = None
    end_date: date | None = None
    status: MedicationStatus = MedicationStatus.UNKNOWN

    @field_validator("end_date")
    @classmethod
    def ends_after_start(cls, v, info):
        start = info.data.get("start_date")
        if v is not None and start is not None and v < start:
            raise ValueError("end_date must not be before start_date")
        return v


class MedicationEventIn(In):
    event_type: MedicationEventType
    occurred_at: AwareDatetime
    note: Str(500) | None = None


class MedicationEventOut(Out):
    id: str
    event_type: MedicationEventType
    occurred_at: datetime
    recorded_at: datetime
    recorded_by_user_id: str
    source: DataSource
    verification: Verification
    note: str | None


class MedicationOut(Out):
    id: str
    patient_id: str
    name: str
    dose: str | None
    frequency: str | None
    route: str | None
    prescribing_encounter_id: str | None
    prescriber_user_id: str | None
    prescriber_name_text: str | None
    hospital_id: str | None
    start_date: date | None
    end_date: date | None
    status: MedicationStatus
    source: DataSource
    verification: Verification
    created_at: datetime
    events: list[MedicationEventOut]


# ------------------------------------------------------------------ follow-ups

class FollowUpCreateIn(In):
    description: Str(1000)
    encounter_id: str | None = None
    due_date: date | None = None
    status: FollowUpStatus = FollowUpStatus.REQUESTED


class FollowUpUpdateIn(In):
    status: FollowUpStatus
    resolution_note: Str(1000) | None = None


class FollowUpOut(Out):
    id: str
    patient_id: str
    encounter_id: str | None
    description: str
    responsible_hospital_id: str | None
    responsible_user_id: str | None
    due_date: date | None
    status: FollowUpStatus
    is_overdue: bool
    resolution_note: str | None
    resolved_at: datetime | None
    created_by_user_id: str
    created_at: datetime


# ----------------------------------------------------------- consent and audit

class GrantCreateIn(In):
    relationship_type: GrantRelationship
    hospital_id: str | None = None      # for treating_hospital
    caregiver_login: Str(80) | None = None  # for caregiver
    purpose: Str(300) | None = None
    expires_at: AwareDatetime | None = None


class GrantOut(Out):
    id: str
    patient_id: str
    relationship_type: GrantRelationship
    grantee_hospital_id: str | None
    grantee_user_id: str | None
    basis: GrantBasis
    purpose: str | None
    status: GrantStatus
    granted_by_user_id: str
    granted_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None


class AccessLogOut(Out):
    occurred_at: datetime
    actor_user_id: str | None
    actor_role: str | None
    action: str
    outcome: str


# ------------------------------------------------- medical history, allergies, documents

class ConditionCreateIn(In):
    name: Str(200)
    status: ConditionStatus = ConditionStatus.UNKNOWN
    onset_date: date | None = None
    notes: Str(1000) | None = None
    encounter_id: str | None = None


class ConditionOut(Out):
    id: str
    patient_id: str
    encounter_id: str | None
    name: str
    status: ConditionStatus
    onset_date: date | None
    notes: str | None
    source: DataSource
    verification: Verification
    recorded_by_user_id: str
    recorded_at: datetime


class AllergyCreateIn(In):
    substance: Str(200)
    reaction: Str(300) | None = None
    severity: AllergySeverity = AllergySeverity.UNKNOWN
    notes: Str(1000) | None = None


class AllergyOut(Out):
    id: str
    patient_id: str
    substance: str
    reaction: str | None
    severity: AllergySeverity
    notes: str | None
    source: DataSource
    verification: Verification
    recorded_by_user_id: str
    recorded_at: datetime


class DocumentCreateIn(In):
    title: Str(200)
    category: DocumentCategory
    document_date: date | None = None
    content_type: Annotated[str, StringConstraints(pattern=r"^(application/pdf|image/png|image/jpeg|text/plain)$")]
    content_base64: Annotated[str, Field(min_length=4, max_length=7_000_000)]  # ~5 MB file


class DocumentOut(Out):
    id: str
    patient_id: str
    title: str
    category: DocumentCategory
    document_date: date | None
    content_type: str
    size_bytes: int
    source: DataSource
    verification: Verification
    uploaded_by_user_id: str
    uploaded_at: datetime


# ----------------------------------------------------------------- wearable devices

class DeviceRegisterIn(In):
    serial: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")]
    kind: DeviceKind = DeviceKind.WEARABLE
    label: Str(100) | None = None
    replaces_device_id: str | None = None   # deregister this device in the same step


class DeviceOut(Out):
    id: str
    serial: str
    kind: DeviceKind
    label: str | None
    patient_id: str
    status: DeviceStatus
    registered_at: datetime
    deregistered_at: datetime | None
    replaced_by_device_id: str | None
    last_seen_at: datetime | None
    last_status: str | None


class DeviceRegisteredOut(DeviceOut):
    device_key: str  # shown once; the wrist unit sends it with every message


class IngestMeasurementIn(In):
    type: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,40}$")]
    value: float | None
    unit: Str(20) | None = None
    observed_at: AwareDatetime
    quality: DataQuality = DataQuality.UNKNOWN


class IngestStatusIn(In):
    event: Annotated[str, StringConstraints(pattern=r"^(connected|disconnected|transmission_error|battery_low|sensor_fault)$")]
    occurred_at: AwareDatetime
    detail: Str(200) | None = None


class IngestIn(In):
    serial: Annotated[str, StringConstraints(min_length=3, max_length=64)]
    sent_at: AwareDatetime | None = None
    measurements: Annotated[list[IngestMeasurementIn], Field(max_length=2000)] = []
    status_events: Annotated[list[IngestStatusIn], Field(max_length=100)] = []


class IngestResultOut(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[dict]
    status_events_accepted: int
    patient_record: str = "linked to the device's registered patient"


# ------------------------------------------------------------------------ QR link

class QrOut(BaseModel):
    status: QrStatus
    url: str
    svg: str
    created_at: datetime
    last_used_at: datetime | None
    warning: str = ("Anyone who scans this code or has this link can read your complete medical record "
                    "without signing in. Revoke it if your wearable is lost.")
