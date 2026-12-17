"""Database tables.

Every clinical row records provenance: who recorded it (user id), in what
capacity (source), when it happened versus when it was recorded, and its
verification state. Enums are stored as strings with CHECK constraints.
"""
from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import Boolean, Date, Enum, Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, UTCDateTime, new_id, utcnow


def _enum(cls):
    return Enum(cls, native_enum=False, validate_strings=True, length=40,
                values_callable=lambda e: [m.value for m in e])


# ---------------------------------------------------------------- enumerations

class Role(StrEnum):
    CLINICIAN = "clinician"
    PATIENT = "patient"
    CAREGIVER = "caregiver"
    HOSPITAL_ADMIN = "hospital_admin"
    # ASHA worker / community health worker: belongs to a sub-centre, records
    # community visits, follow-ups and referrals; no diagnoses or prescriptions.
    COMMUNITY_HEALTH_WORKER = "community_health_worker"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class RecordStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class EncounterType(StrEnum):
    OUTPATIENT = "outpatient"
    INPATIENT = "inpatient"
    EMERGENCY = "emergency"
    TELECONSULTATION = "teleconsultation"
    COMMUNITY_VISIT = "community_visit"


class EncounterStatus(StrEnum):
    PLANNED = "planned"
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"
    CANCELLED = "cancelled"


class DataSource(StrEnum):
    """Who or what produced a piece of data."""
    CLINICIAN_ENTERED = "clinician_entered"
    PATIENT_REPORTED = "patient_reported"
    CAREGIVER_REPORTED = "caregiver_reported"
    HEALTH_WORKER_RECORDED = "health_worker_recorded"  # ASHA worker during a community visit (unverified)
    DEVICE_MEASURED = "device_measured"      # a real sensor (e.g. the ESP32 bridge)
    SIMULATED = "simulated"                  # the monitoring Engine's simulator
    RECORDED_REPLAY = "recorded_replay"      # public-dataset replay
    IMPORTED_DOCUMENT = "imported_document"  # transcribed from an uploaded document


class DataQuality(StrEnum):
    VALID = "valid"
    QUESTIONABLE = "questionable"
    INVALID = "invalid"
    UNKNOWN = "unknown"


class Verification(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    ENTERED_IN_ERROR = "entered_in_error"


class MedicationStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    DISCONTINUED = "discontinued"
    ON_HOLD = "on_hold"
    UNKNOWN = "unknown"


class MedicationEventType(StrEnum):
    """What happened to a medication. A prescription is not proof of intake."""
    PRESCRIBED = "prescribed"
    DISPENSED = "dispensed"
    ADMINISTERED = "administered"                      # by a healthcare professional
    PATIENT_REPORTED_TAKEN = "patient_reported_taken"  # self/caregiver report, unverified
    PATIENT_REPORTED_MISSED = "patient_reported_missed"
    DISCONTINUED = "discontinued"
    CHANGED = "changed"
    STATUS_UNKNOWN = "status_unknown"


class FollowUpStatus(StrEnum):
    REQUESTED = "requested"
    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    INSUFFICIENT_INFORMATION = "insufficient_information"


class GrantRelationship(StrEnum):
    TREATING_HOSPITAL = "treating_hospital"  # all active clinicians of one hospital
    CAREGIVER = "caregiver"                  # one caregiver user account


class GrantBasis(StrEnum):
    REGISTRATION = "registration"        # hospital that registered the patient
    PATIENT_CONSENT = "patient_consent"  # granted by the patient in the app


class GrantStatus(StrEnum):
    ACTIVE = "active"
    REVOKED = "revoked"


class AuditOutcome(StrEnum):
    ALLOWED = "allowed"
    DENIED = "denied"


# ---------------------------------------------------------------------- tables

class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    given_name: Mapped[str] = mapped_column(String(100))
    family_name: Mapped[str | None] = mapped_column(String(100))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    sex: Mapped[str | None] = mapped_column(String(20))
    record_status: Mapped[RecordStatus] = mapped_column(_enum(RecordStatus), default=RecordStatus.ACTIVE)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=True)
    # Display time zone as a fixed UTC offset (default IST, +330 min). Stored
    # times are always UTC; this only changes how they are shown.
    utc_offset_minutes: Mapped[int] = mapped_column(default=330)
    # Plain id, not a foreign key: users.patient_id already points here, and a
    # second FK would make the two tables depend on each other.
    created_by_user_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    login: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[Role] = mapped_column(_enum(Role))
    status: Mapped[AccountStatus] = mapped_column(_enum(AccountStatus), default=AccountStatus.ACTIVE)
    # Clinicians and hospital admins belong to one hospital.
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    # A patient account is linked to exactly one patient record.
    patient_id: Mapped[str | None] = mapped_column(ForeignKey("patients.id"), unique=True)
    # Created by the development seed script; the app refuses to start in
    # production while any such account exists.
    is_dev_account: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    hospital: Mapped[Hospital | None] = relationship(foreign_keys=[hospital_id])


class AuthSession(Base):
    """Login sessions. Only a SHA-256 of the bearer token is stored, so a
    copy of the database cannot be used to log in; sessions can be revoked."""
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    user: Mapped[User] = relationship()


class Encounter(Base):
    __tablename__ = "encounters"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"))
    encounter_type: Mapped[EncounterType] = mapped_column(_enum(EncounterType))
    status: Mapped[EncounterStatus] = mapped_column(_enum(EncounterStatus))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    responsible_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(String(500))       # visible to patient/caregiver
    clinical_notes: Mapped[str | None] = mapped_column(Text)      # clinicians only
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    hospital: Mapped[Hospital] = relationship()
    responsible_user: Mapped[User] = relationship()


class Observation(Base):
    __tablename__ = "observations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
    code: Mapped[str] = mapped_column(String(40))        # see observation_codes.py
    value_number: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(String(1000))
    unit: Mapped[str | None] = mapped_column(String(20))
    observed_at: Mapped[datetime] = mapped_column(UTCDateTime)    # when it was measured
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)  # when stored
    source: Mapped[DataSource] = mapped_column(_enum(DataSource))
    quality: Mapped[DataQuality] = mapped_column(_enum(DataQuality), default=DataQuality.UNKNOWN)
    verification: Mapped[Verification] = mapped_column(_enum(Verification), default=Verification.UNVERIFIED)
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    # Wearable readings: which registered device sent it, and a dedupe key
    # (device, measurement, timestamp) so re-sent readings are stored once.
    device_id: Mapped[str | None] = mapped_column(String(36), index=True)
    ingest_key: Mapped[str | None] = mapped_column(String(160))

    __table_args__ = (Index("ix_observations_patient_time", "patient_id", "observed_at"),
                      Index("ux_observations_ingest_key", "ingest_key", unique=True))


class Medication(Base):
    """A medication in the patient's record (prescribed, or reported by the
    patient). What actually happened is in MedicationEvent rows."""
    __tablename__ = "medications"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    dose: Mapped[str | None] = mapped_column(String(100))        # free text, as written
    frequency: Mapped[str | None] = mapped_column(String(100))
    route: Mapped[str | None] = mapped_column(String(50))
    prescribing_encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
    prescriber_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    prescriber_name_text: Mapped[str | None] = mapped_column(String(200))  # external prescriber, as reported
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[MedicationStatus] = mapped_column(_enum(MedicationStatus), default=MedicationStatus.UNKNOWN)
    source: Mapped[DataSource] = mapped_column(_enum(DataSource))
    verification: Mapped[Verification] = mapped_column(_enum(Verification), default=Verification.UNVERIFIED)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    events: Mapped[list["MedicationEvent"]] = relationship(
        back_populates="medication", order_by="MedicationEvent.occurred_at")


class MedicationEvent(Base):
    __tablename__ = "medication_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    medication_id: Mapped[str] = mapped_column(ForeignKey("medications.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    event_type: Mapped[MedicationEventType] = mapped_column(_enum(MedicationEventType))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    source: Mapped[DataSource] = mapped_column(_enum(DataSource))
    verification: Mapped[Verification] = mapped_column(_enum(Verification), default=Verification.UNVERIFIED)
    note: Mapped[str | None] = mapped_column(String(500))

    medication: Mapped[Medication] = relationship(back_populates="events")


class FollowUp(Base):
    __tablename__ = "follow_ups"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
    description: Mapped[str] = mapped_column(String(1000))
    responsible_hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    responsible_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    due_date: Mapped[date | None] = mapped_column(Date)   # clinician-defined; overdue is computed
    status: Mapped[FollowUpStatus] = mapped_column(_enum(FollowUpStatus), default=FollowUpStatus.REQUESTED)
    resolution_note: Mapped[str | None] = mapped_column(String(1000))
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    resolved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class AccessGrant(Base):
    """Consent / permission record: who may see a patient's record and why.

    Clinicians only see patients whose record has an active grant to their
    hospital. Caregivers only see patients with an active grant to them.
    """
    __tablename__ = "access_grants"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    relationship_type: Mapped[GrantRelationship] = mapped_column(_enum(GrantRelationship))
    grantee_hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    grantee_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    basis: Mapped[GrantBasis] = mapped_column(_enum(GrantBasis))
    purpose: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[GrantStatus] = mapped_column(_enum(GrantStatus), default=GrantStatus.ACTIVE)
    granted_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class AuditEvent(Base):
    """Append-only log of security-relevant actions. Holds identifiers only,
    never clinical values or free text from the record."""
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    actor_role: Mapped[str | None] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(60))
    outcome: Mapped[AuditOutcome] = mapped_column(_enum(AuditOutcome))
    patient_id: Mapped[str | None] = mapped_column(String(36), index=True)  # no FK: kept even if ids are wrong
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(36))


# ============================================ wearable, QR link, hourly reports, full record

class ConditionStatus(StrEnum):
    ACTIVE = "active"
    RESOLVED = "resolved"
    HISTORICAL = "historical"
    UNKNOWN = "unknown"


class AllergySeverity(StrEnum):
    MILD = "mild"
    MODERATE = "moderate"
    SEVERE = "severe"
    UNKNOWN = "unknown"


class DocumentCategory(StrEnum):
    LAB_REPORT = "lab_report"
    DISCHARGE_SUMMARY = "discharge_summary"
    PRESCRIPTION = "prescription"
    IMAGING = "imaging"
    MEDICAL_REPORT = "medical_report"
    OTHER = "other"


class DeviceKind(StrEnum):
    WEARABLE = "wearable"    # real THODAR wrist unit: readings stored as device_measured
    SIMULATOR = "simulator"  # software simulator: readings stored as simulated


class DeviceStatus(StrEnum):
    ACTIVE = "active"
    DEREGISTERED = "deregistered"


class QrStatus(StrEnum):
    ACTIVE = "active"
    REVOKED = "revoked"


class ReportStatus(StrEnum):
    COMPLETE = "complete"   # readings throughout the hour, no gaps or disconnections
    PARTIAL = "partial"     # some readings, but gaps or device interruptions
    NO_DATA = "no_data"     # no wearable readings received in the hour


class MedicalCondition(Base):
    """Diagnoses and medical history."""
    __tablename__ = "medical_conditions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[ConditionStatus] = mapped_column(_enum(ConditionStatus), default=ConditionStatus.UNKNOWN)
    onset_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(String(1000))
    source: Mapped[DataSource] = mapped_column(_enum(DataSource))
    verification: Mapped[Verification] = mapped_column(_enum(Verification), default=Verification.UNVERIFIED)
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Allergy(Base):
    __tablename__ = "allergies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    substance: Mapped[str] = mapped_column(String(200))
    reaction: Mapped[str | None] = mapped_column(String(300))
    severity: Mapped[AllergySeverity] = mapped_column(_enum(AllergySeverity), default=AllergySeverity.UNKNOWN)
    notes: Mapped[str | None] = mapped_column(String(1000))
    source: Mapped[DataSource] = mapped_column(_enum(DataSource))
    verification: Mapped[Verification] = mapped_column(_enum(Verification), default=Verification.UNVERIFIED)
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Document(Base):
    """Uploaded medical document. Bytes live in backend/var/documents/<id>."""
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[DocumentCategory] = mapped_column(_enum(DocumentCategory))
    document_date: Mapped[date | None] = mapped_column(Date)
    content_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column()
    sha256: Mapped[str] = mapped_column(String(64))
    source: Mapped[DataSource] = mapped_column(_enum(DataSource))
    verification: Mapped[Verification] = mapped_column(_enum(Verification), default=Verification.UNVERIFIED)
    uploaded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Device(Base):
    """A THODAR wearable (or software simulator) registered to one patient.
    The device key is shown once at registration; only its SHA-256 is stored."""
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    serial: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[DeviceKind] = mapped_column(_enum(DeviceKind))
    label: Mapped[str | None] = mapped_column(String(100))
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    status: Mapped[DeviceStatus] = mapped_column(_enum(DeviceStatus), default=DeviceStatus.ACTIVE)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    registered_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    registered_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    deregistered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    replaced_by_device_id: Mapped[str | None] = mapped_column(String(36))
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_status: Mapped[str | None] = mapped_column(String(30))


class DeviceEvent(Base):
    """Connectivity events reported by a device (connected, disconnected, ...)."""
    __tablename__ = "device_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(30))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    detail: Mapped[str | None] = mapped_column(String(200))
    ingest_key: Mapped[str | None] = mapped_column(String(160), unique=True)


class QrAccess(Base):
    """Opaque link token for the public full-record page. At most one active
    per patient; regenerating revokes the previous one. The token is kept so
    the patient can display the same QR again (it is printed on the wearable)."""
    __tablename__ = "qr_access"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[QrStatus] = mapped_column(_enum(QrStatus), default=QrStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class HourlyReport(Base):
    """One report per patient per completed UTC hour. Raw readings stay in
    `observations`; summary_json holds the derived summary and data-quality
    findings. Unique (patient_id, window_start) makes generation idempotent."""
    __tablename__ = "hourly_reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime)
    window_end: Mapped[datetime] = mapped_column(UTCDateTime)
    generated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    status: Mapped[ReportStatus] = mapped_column(_enum(ReportStatus))
    revision: Mapped[int] = mapped_column(default=1)
    measurement_count: Mapped[int] = mapped_column(default=0)
    summary_json: Mapped[str] = mapped_column(Text)

    __table_args__ = (Index("ux_hourly_reports_patient_window", "patient_id", "window_start", unique=True),)


# ============================================================ Vēr (medication reasons)

class ReasonRelation(StrEnum):
    TREATS = "treats"                      # medication -> condition/symptom it is for
    TRIGGERED_BY = "triggered_by"          # symptom/condition possibly linked to this medication
    STOPPED_BECAUSE = "stopped_because"
    CHANGED_BECAUSE = "changed_because"
    RESTARTED_AFTER = "restarted_after"
    REASON_UNKNOWN = "reason_unknown"      # someone recorded that the purpose is not known


class ReasonCategory(StrEnum):
    ADVERSE_EFFECT = "adverse_effect"
    INEFFECTIVE = "ineffective"
    CONDITION_RESOLVED = "condition_resolved"
    PATIENT_PREFERENCE = "patient_preference"
    OTHER = "other"
    UNKNOWN = "unknown"


class ReasonOrigin(StrEnum):
    RECORDED = "recorded"          # entered by a person (clinician, patient, caregiver)
    AI_SUGGESTED = "ai_suggested"  # Nemotron suggestion: never used by detectors until confirmed


class FindingStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    DISMISSED = "dismissed"


class MedicationReason(Base):
    """Why a medication was started, changed, stopped or restarted, or what
    was observed after it. A typed link, never a claim of proven causation."""
    __tablename__ = "medication_reasons"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    medication_id: Mapped[str] = mapped_column(ForeignKey("medications.id"), index=True)
    medication_event_id: Mapped[str | None] = mapped_column(ForeignKey("medication_events.id"))
    relation: Mapped[ReasonRelation] = mapped_column(_enum(ReasonRelation))
    category: Mapped[ReasonCategory | None] = mapped_column(_enum(ReasonCategory))
    condition_id: Mapped[str | None] = mapped_column(ForeignKey("medical_conditions.id"))
    observation_id: Mapped[str | None] = mapped_column(ForeignKey("observations.id"))
    related_medication_id: Mapped[str | None] = mapped_column(ForeignKey("medications.id"))
    reason_text: Mapped[str | None] = mapped_column(String(500))
    source: Mapped[DataSource] = mapped_column(_enum(DataSource))
    verification: Mapped[Verification] = mapped_column(_enum(Verification), default=Verification.UNVERIFIED)
    origin: Mapped[ReasonOrigin] = mapped_column(_enum(ReasonOrigin), default=ReasonOrigin.RECORDED)
    hospital_id: Mapped[str | None] = mapped_column(ForeignKey("hospitals.id"))
    recorded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    confirmed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class VerFinding(Base):
    """A deterministic Vēr finding for clinician review. Re-evaluation updates
    the same row (same fingerprint); `active` is false once the data no longer
    produces it. Review status is kept across re-evaluations."""
    __tablename__ = "ver_findings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    detector: Mapped[str] = mapped_column(String(30))
    fingerprint: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(300))
    explanation: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[str] = mapped_column(Text)
    rule_version: Mapped[str] = mapped_column(String(40))
    kb_version: Mapped[str] = mapped_column(String(40))
    first_generated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_evaluated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[FindingStatus] = mapped_column(_enum(FindingStatus), default=FindingStatus.OPEN)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    review_note: Mapped[str | None] = mapped_column(String(500))

    __table_args__ = (Index("ux_ver_findings_patient_fp", "patient_id", "fingerprint", unique=True),)


# ============================================================ referrals (field workflow)

class ReferralStatus(StrEnum):
    SENT = "sent"            # created by the referring worker
    RECEIVED = "received"    # receiving facility has opened it
    SEEN = "seen"            # patient seen at the receiving facility; outcome recorded
    CLOSED = "closed"        # referring side has noted the outcome
    CANCELLED = "cancelled"


class Referral(Base):
    """A traceable referral from one facility to another. The reason is what
    the referring person recorded; THODAR does not decide whether to refer."""
    __tablename__ = "referrals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    from_hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"))
    to_hospital_id: Mapped[str] = mapped_column(ForeignKey("hospitals.id"))
    reason: Mapped[str] = mapped_column(String(1000))
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
    status: Mapped[ReferralStatus] = mapped_column(_enum(ReferralStatus), default=ReferralStatus.SENT)
    created_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    updated_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    outcome_note: Mapped[str | None] = mapped_column(String(1000))
    outcome_encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
