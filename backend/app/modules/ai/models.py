import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin
from app.db.session import Base


def _fk(table: str, nullable: bool = False, index: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id"), nullable=nullable, index=index)


def _now_default():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class AiClinicSetting(IdMixin, Base):
    """Whether a clinic uses AI at all. No row means off."""

    __tablename__ = "ai_clinic_settings"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean)
    agents_enabled: Mapped[bool] = mapped_column(Boolean, server_default="false")  # staff's own AI agents
    updated_by: Mapped[uuid.UUID] = _fk("users")
    updated_at: Mapped[datetime] = _now_default()


class AiConsent(IdMixin, Base):
    """A patient's (or guardian's) permission for one clinic to use AI on their records."""

    __tablename__ = "ai_consents"
    __table_args__ = (UniqueConstraint("patient_id", "clinic_id", name="uq_ai_consent"),)

    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics")
    granted: Mapped[bool] = mapped_column(Boolean)  # the built-in AI assistance
    agents_granted: Mapped[bool] = mapped_column(Boolean, server_default="false")  # outside AI agents
    updated_by: Mapped[uuid.UUID] = _fk("users")
    updated_at: Mapped[datetime] = _now_default()


class AiOutput(IdMixin, Base):
    """One request to the model and what a doctor did with the answer. Doubles as the usage log."""

    __tablename__ = "ai_outputs"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    appointment_id: Mapped[uuid.UUID | None] = _fk("appointments", nullable=True, index=True)
    report_id: Mapped[uuid.UUID | None] = _fk("reports", nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(20))  # summary | note_draft | lab_extraction
    status: Mapped[str] = mapped_column(String(10))  # draft | accepted | rejected | failed
    prompt_version: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(60))
    requested_by: Mapped[uuid.UUID] = _fk("users")
    content: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    input_note: Mapped[str | None] = mapped_column(Text)  # the doctor's own rough notes, kept as written
    error_code: Mapped[str | None] = mapped_column(String(40))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now_default()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
