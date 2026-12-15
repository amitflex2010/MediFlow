import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin, TimestampMixin
from app.db.session import Base

STATUSES = (
    "requested",
    "confirmed",
    "checked_in",
    "waiting",
    "in_consultation",
    "completed",
    "cancelled",
    "no_show",
)
SOURCES = ("patient_portal", "receptionist", "walk_in", "phone")


class Appointment(IdMixin, TimestampMixin, Base):
    """One booked visit. Its time and double-booking guarantee come from the linked slot reservation."""

    __tablename__ = "appointments"
    __table_args__ = (
        # created in migration 0007; declared so autogenerate does not try to drop them
        Index(
            "uq_appointment_queue_number",
            "clinic_id",
            "doctor_id",
            "queue_day",
            "queue_number",
            unique=True,
            postgresql_where=text("queue_number IS NOT NULL"),
        ),
        Index(
            "ix_appointments_queue",
            "clinic_id",
            "doctor_id",
            "queue_day",
            postgresql_where=text("queue_number IS NOT NULL"),
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), index=True
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id"), index=True)
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("slot_reservations.id"), unique=True
    )
    reference: Mapped[str] = mapped_column(String(20), unique=True)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consultation_type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), index=True)
    source: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(Text)
    symptoms: Mapped[str | None] = mapped_column(Text)
    booked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    reschedule_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cancelled_reason: Mapped[str | None] = mapped_column(Text)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consultation_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    walk_in: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Front-desk queue. queue_number restarts each clinic-local day per doctor and clinic; it is
    # cleared if the check-in is reversed. A patient is "called" once called_at is set.
    queue_number: Mapped[int | None] = mapped_column(Integer)
    queue_day: Mapped[date | None] = mapped_column(Date)
    called_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrival_offset_minutes: Mapped[int | None] = mapped_column(Integer)  # arrival minus slot start
    priority: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    priority_reason: Mapped[str | None] = mapped_column(Text)
    priority_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))


class AppointmentStatusHistory(IdMixin, Base):
    """Append-only trail of every status change and reschedule."""

    __tablename__ = "appointment_status_history"

    appointment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id"), index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    event: Mapped[str] = mapped_column(String(20), default="status", server_default="status")
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppointmentNote(IdMixin, Base):
    """Operational front-desk note (not clinical): e.g. 'patient running late, caller on 98...'."""

    __tablename__ = "appointment_notes"

    appointment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("appointments.id"), index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
