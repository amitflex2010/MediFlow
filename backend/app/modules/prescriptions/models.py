import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin
from app.db.session import Base


def _fk(table: str, nullable: bool = False, index: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id"), nullable=nullable, index=index)


class Medicine(IdMixin, Base):
    """Catalogue entry. tenant_id NULL = platform list. Being listed is not a recommendation to prescribe."""

    __tablename__ = "medicines"

    tenant_id: Mapped[uuid.UUID | None] = _fk("tenants", nullable=True, index=True)
    generic_name: Mapped[str] = mapped_column(String(200), index=True)
    brand_name: Mapped[str | None] = mapped_column(String(200))
    strength: Mapped[str | None] = mapped_column(String(60))
    dosage_form: Mapped[str | None] = mapped_column(String(60))
    route: Mapped[str | None] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Prescription(IdMixin, Base):
    """One revision of a prescription. Issued revisions are frozen by a DB trigger; amending adds one."""

    __tablename__ = "prescriptions"
    __table_args__ = (
        Index(
            "uq_rx_open_per_consultation",
            "consultation_id",
            unique=True,
            postgresql_where=text("status IN ('draft', 'reviewed')"),
        ),
        Index(
            "uq_rx_issued_per_consultation",
            "consultation_id",
            unique=True,
            postgresql_where=text("status = 'issued'"),
        ),
        Index("uq_rx_series_revision", "series_id", "revision", unique=True),
    )

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    consultation_id: Mapped[uuid.UUID] = _fk("consultations", index=True)
    appointment_id: Mapped[uuid.UUID] = _fk("appointments")
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    doctor_id: Mapped[uuid.UUID] = _fk("doctor_profiles", index=True)
    reference: Mapped[str] = mapped_column(String(30), index=True)  # shared by every revision of the series
    series_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    supersedes_id: Mapped[uuid.UUID | None] = _fk("prescriptions", nullable=True)
    amendment_reason: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # optimistic concurrency
    advice: Mapped[str | None] = mapped_column(Text)
    follow_up_note: Mapped[str | None] = mapped_column(String(500))
    follow_up_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_by: Mapped[uuid.UUID | None] = _fk("prescriptions", nullable=True)
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB
    )  # the exact issued content; the PDF is drawn from it
    content_hash: Mapped[str | None] = mapped_column(String(64))
    patient_viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PrescriptionItem(IdMixin, Base):
    __tablename__ = "prescription_items"

    prescription_id: Mapped[uuid.UUID] = _fk("prescriptions", index=True)
    position: Mapped[int] = mapped_column(Integer)
    medicine_id: Mapped[uuid.UUID | None] = _fk("medicines", nullable=True)
    name: Mapped[str] = mapped_column(
        String(250)
    )  # what is printed; copied so later catalogue edits change nothing
    generic_name: Mapped[str | None] = mapped_column(String(200))
    strength: Mapped[str | None] = mapped_column(String(60))
    dosage_form: Mapped[str | None] = mapped_column(String(60))
    route: Mapped[str | None] = mapped_column(String(40))
    dose: Mapped[str] = mapped_column(String(100))
    frequency: Mapped[str] = mapped_column(String(100))
    duration_days: Mapped[int | None] = mapped_column(Integer)
    food: Mapped[str | None] = mapped_column(String(20))
    instructions: Mapped[str | None] = mapped_column(String(500))
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)


class PrescriptionEvent(IdMixin, Base):
    """Append-only history of what happened to a prescription series, and who did it."""

    __tablename__ = "prescription_events"

    prescription_id: Mapped[uuid.UUID] = _fk("prescriptions", index=True)
    kind: Mapped[str] = mapped_column(String(20))
    actor_user_id: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
