import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin
from app.db.session import Base


def _fk(table: str, nullable: bool = False, index: bool = False):
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id"), nullable=nullable, index=index)


def _created():
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class LabTest(IdMixin, Base):
    """Catalogue of laboratory tests and diagnostic procedures. tenant_id NULL = platform list."""

    __tablename__ = "lab_tests"

    tenant_id: Mapped[uuid.UUID | None] = _fk("tenants", nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    category: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default="lab", server_default="lab")  # lab | diagnostic
    description: Mapped[str | None] = mapped_column(String(500))
    sample_type: Mapped[str | None] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = _created()


class LabTestParameter(IdMixin, Base):
    """A value a test reports, with its unit and the organisation's reference range (if it sets one)."""

    __tablename__ = "lab_test_parameters"

    test_id: Mapped[uuid.UUID] = _fk("lab_tests", index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str | None] = mapped_column(String(40))
    ref_low: Mapped[float | None] = mapped_column(Float)
    ref_high: Mapped[float | None] = mapped_column(Float)
    ref_text: Mapped[str | None] = mapped_column(String(120))


class LabOrder(IdMixin, Base):
    __tablename__ = "lab_orders"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    consultation_id: Mapped[uuid.UUID] = _fk("consultations", index=True)
    appointment_id: Mapped[uuid.UUID] = _fk("appointments", index=True)
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    doctor_id: Mapped[uuid.UUID] = _fk("doctor_profiles", index=True)
    reference: Mapped[str] = mapped_column(String(30), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="requested", server_default="requested")
    external_provider: Mapped[str | None] = mapped_column(String(200))
    external_reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    cancel_reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _created()


class LabOrderItem(IdMixin, Base):
    __tablename__ = "lab_order_items"

    order_id: Mapped[uuid.UUID] = _fk("lab_orders", index=True)
    position: Mapped[int] = mapped_column(Integer)
    test_id: Mapped[uuid.UUID | None] = _fk("lab_tests", nullable=True)
    name: Mapped[str] = mapped_column(
        String(200)
    )  # copied, so catalogue edits change nothing already ordered
    category: Mapped[str | None] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default="lab", server_default="lab")
    sample_type: Mapped[str | None] = mapped_column(String(80))


class LabOrderEvent(IdMixin, Base):
    """Append-only status history of an order."""

    __tablename__ = "lab_order_events"

    order_id: Mapped[uuid.UUID] = _fk("lab_orders", index=True)
    status: Mapped[str] = mapped_column(String(20))
    actor_user_id: Mapped[uuid.UUID] = _fk("users")
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = _created()


class Report(IdMixin, Base):
    """An uploaded report file. The file and its links never change; a wrong upload is marked, not removed."""

    __tablename__ = "reports"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    order_id: Mapped[uuid.UUID | None] = _fk("lab_orders", nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    report_date: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(20))  # clinic | external_lab | patient
    lab_name: Mapped[str | None] = mapped_column(String(200))
    storage_key: Mapped[str] = mapped_column(String(40), unique=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[uuid.UUID] = _fk("users")
    created_at: Mapped[datetime] = _created()
    error_marked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_marked_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    error_reason: Mapped[str | None] = mapped_column(String(300))
    category: Mapped[str | None] = mapped_column(String(30))  # patient documents only
    description: Mapped[str | None] = mapped_column(String(1000))
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class ReportResult(IdMixin, Base):
    """A structured value taken from a report; the original file is always kept alongside."""

    __tablename__ = "report_results"

    report_id: Mapped[uuid.UUID] = _fk("reports", index=True)
    name: Mapped[str] = mapped_column(String(120))
    value: Mapped[str] = mapped_column(String(120))  # exactly as written
    value_number: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(40))
    ref_low: Mapped[float | None] = mapped_column(Float)
    ref_high: Mapped[float | None] = mapped_column(Float)
    ref_text: Mapped[str | None] = mapped_column(String(120))
    flag: Mapped[str | None] = mapped_column(String(20))  # normal | low | high | abnormal
    flag_source: Mapped[str | None] = mapped_column(String(10))  # lab (as supplied) | rule (from the range)
    entered_by: Mapped[uuid.UUID] = _fk("users")
    created_at: Mapped[datetime] = _created()
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    void_reason: Mapped[str | None] = mapped_column(String(300))


class ReportReview(IdMixin, Base):
    """A doctor's dated review of a report. Append-only."""

    __tablename__ = "report_reviews"

    report_id: Mapped[uuid.UUID] = _fk("reports", index=True)
    doctor_user_id: Mapped[uuid.UUID] = _fk("users")
    note: Mapped[str] = mapped_column(Text)
    follow_up_consultation_id: Mapped[uuid.UUID | None] = _fk("consultations", nullable=True)
    created_at: Mapped[datetime] = _created()


class ReportMetadataChange(IdMixin, Base):
    """What a patient upload's details said before a correction. Append-only."""

    __tablename__ = "report_metadata_changes"

    report_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("reports.id"), index=True)
    changed_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    previous: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
