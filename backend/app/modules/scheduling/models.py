import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin, TimestampMixin
from app.db.session import Base

# The no-overlap guarantees are PostgreSQL exclusion constraints created in migration 0005:
#   doctor_schedules : one doctor cannot have overlapping active working hours, even across clinics
#   slot_reservations: one doctor cannot have two overlapping held/booked slots, even across clinics


class DoctorSchedule(IdMixin, TimestampMixin, Base):
    """Weekly working hours for a doctor at a clinic, valid between two dates."""

    __tablename__ = "doctor_schedules"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), index=True
    )
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), index=True)
    day_of_week: Mapped[int] = mapped_column(SmallInteger)  # Monday = 0
    start_minute: Mapped[int] = mapped_column(SmallInteger)  # minutes after local midnight
    end_minute: Mapped[int] = mapped_column(SmallInteger)
    slot_duration_minutes: Mapped[int | None] = mapped_column(Integer)  # NULL = doctor-clinic default
    buffer_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    consultation_types: Mapped[list[Any]] = mapped_column(
        JSONB, default=lambda: ["in_person"], server_default='["in_person"]'
    )
    breaks: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)  # NULL = open ended
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class ScheduleException(IdMixin, TimestampMixin, Base):
    """leave | emergency (doctor), holiday (clinic closure), block (doctor time block), override."""

    __tablename__ = "schedule_exceptions"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), index=True
    )
    clinic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clinics.id"), index=True
    )  # NULL: all of the doctor's clinics (leave) or every clinic of the tenant (holiday)
    kind: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    start_minute: Mapped[int | None] = mapped_column(SmallInteger)  # NULL = whole day(s)
    end_minute: Mapped[int | None] = mapped_column(SmallInteger)
    windows: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class SlotReservation(IdMixin, TimestampMixin, Base):
    """A hold on a doctor's time. Sprint 6 turns booked reservations into appointments."""

    __tablename__ = "slot_reservations"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), index=True
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consultation_type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))  # held | booked | released | expired
    held_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id"), index=True
    )
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Set when a schedule change was forced through over this booking: a human must resolve it.
    needs_attention: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
