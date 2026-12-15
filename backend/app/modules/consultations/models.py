import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin
from app.db.session import Base


def _fk(table: str, nullable: bool = False, index: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id"), nullable=nullable, index=index)


class Diagnosis(IdMixin, Base):
    """Reference list for searching. Being listed is not a recommendation to use a diagnosis."""

    __tablename__ = "diagnoses"

    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    system: Mapped[str] = mapped_column(String(20), default="ICD-10", server_default="ICD-10")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Consultation(IdMixin, Base):
    """One per appointment. Editable until finalised; then frozen by a DB trigger (addenda only)."""

    __tablename__ = "consultations"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    appointment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id"), unique=True
    )
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    doctor_id: Mapped[uuid.UUID] = _fk("doctor_profiles", index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # optimistic concurrency
    chief_complaint: Mapped[str | None] = mapped_column(Text)
    symptoms: Mapped[str | None] = mapped_column(Text)
    symptom_duration: Mapped[str | None] = mapped_column(String(100))
    history: Mapped[str | None] = mapped_column(Text)
    examination: Mapped[str | None] = mapped_column(Text)
    assessment: Mapped[str | None] = mapped_column(Text)
    plan: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    medications_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)


class ConsultationDiagnosis(IdMixin, Base):
    __tablename__ = "consultation_diagnoses"
    __table_args__ = (
        Index(
            "uq_consultation_primary_dx", "consultation_id", unique=True, postgresql_where=text("is_primary")
        ),
    )

    consultation_id: Mapped[uuid.UUID] = _fk("consultations", index=True)
    diagnosis_id: Mapped[uuid.UUID | None] = _fk("diagnoses", nullable=True)
    code: Mapped[str | None] = mapped_column(String(20))  # snapshot, so later catalogue edits change nothing
    label: Mapped[str] = mapped_column(String(200))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    note: Mapped[str | None] = mapped_column(String(500))


class ConsultationRevision(IdMixin, Base):
    """Append-only history of every save, finalisation and addendum (full snapshot, who and when)."""

    __tablename__ = "consultation_revisions"

    consultation_id: Mapped[uuid.UUID] = _fk("consultations", index=True)
    revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # save | finalize | addendum
    author_user_id: Mapped[uuid.UUID] = _fk("users")
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConsultationAddendum(IdMixin, Base):
    """The only way to change a finalised consultation: a dated, attributed addition with a reason."""

    __tablename__ = "consultation_addenda"

    consultation_id: Mapped[uuid.UUID] = _fk("consultations", index=True)
    author_user_id: Mapped[uuid.UUID] = _fk("users")
    reason: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Vitals(IdMixin, Base):
    """One measurement set. Stored in canonical units with the units originally entered kept alongside."""

    __tablename__ = "vitals"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    appointment_id: Mapped[uuid.UUID | None] = _fk("appointments", nullable=True)
    consultation_id: Mapped[uuid.UUID | None] = _fk("consultations", nullable=True)
    recorded_by: Mapped[uuid.UUID] = _fk("users")
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(20))  # clinician | device | patient
    bp_systolic: Mapped[int | None] = mapped_column(Integer)  # mmHg
    bp_diastolic: Mapped[int | None] = mapped_column(Integer)  # mmHg
    pulse: Mapped[int | None] = mapped_column(Integer)  # beats/min
    temperature_c: Mapped[float | None] = mapped_column(Float)
    height_cm: Mapped[float | None] = mapped_column(Float)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    bmi: Mapped[float | None] = mapped_column(Float)
    respiratory_rate: Mapped[int | None] = mapped_column(Integer)  # breaths/min
    spo2: Mapped[int | None] = mapped_column(Integer)  # %
    entered: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClinicalItem(IdMixin, Base):
    """An allergy, condition or current medication a doctor recorded, tagged with its source clinic."""

    __tablename__ = "clinical_items"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    consultation_id: Mapped[uuid.UUID | None] = _fk("consultations", nullable=True)
    kind: Mapped[str] = mapped_column(String(20))  # allergy | condition | medication
    name: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str | None] = mapped_column(String(500))  # reaction and severity, dose, onset...
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    recorded_by: Mapped[uuid.UUID] = _fk("users")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(300))
