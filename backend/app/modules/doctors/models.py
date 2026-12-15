import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin, TimestampMixin
from app.db.session import Base


class Specialization(IdMixin, TimestampMixin, Base):
    """tenant_id NULL = platform catalogue; otherwise a clinic-group specific entry.
    parent_id makes a sub-specialisation."""

    __tablename__ = "specializations"
    # Case-insensitive uniqueness of (tenant, name, parent) is a SQL expression index (see migration 0004).

    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id"), index=True
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("specializations.id"))
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")


class DoctorProfile(IdMixin, TimestampMixin, Base):
    __tablename__ = "doctor_profiles"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "registration_council", "registration_number", name="uq_doctor_registration"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), unique=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    qualifications: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")
    experience_years: Mapped[int | None] = mapped_column(Integer)
    bio: Mapped[str | None] = mapped_column(Text)
    registration_council: Mapped[str | None] = mapped_column(String(150))
    registration_number: Mapped[str | None] = mapped_column(String(60))
    registration_year: Mapped[int | None] = mapped_column(Integer)
    # unverified | pending | verified | rejected
    verification_status: Mapped[str] = mapped_column(
        String(20), default="unverified", server_default="unverified"
    )
    verification_notes: Mapped[str | None] = mapped_column(Text)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    photo_document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class DoctorSpecialization(IdMixin, Base):
    __tablename__ = "doctor_specializations"
    __table_args__ = (UniqueConstraint("doctor_id", "specialization_id"),)

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctor_profiles.id", ondelete="CASCADE"), index=True
    )
    specialization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("specializations.id"), index=True
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class Department(IdMixin, TimestampMixin, Base):
    __tablename__ = "departments"
    # Unique (clinic_id, lower(name)) is an expression index created in migration 0004.

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")


class DoctorClinic(IdMixin, TimestampMixin, Base):
    """Doctor-at-clinic configuration. An active row grants the doctor's clinic membership."""

    __tablename__ = "doctor_clinics"
    __table_args__ = (UniqueConstraint("doctor_id", "clinic_id", name="uq_doctor_clinic"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), index=True
    )
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("departments.id"))
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    consultation_fee: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0"), server_default="0"
    )
    follow_up_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"), server_default="0")
    follow_up_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7")
    currency: Mapped[str] = mapped_column(String(3), default="INR", server_default="INR")
    consultation_types: Mapped[list[Any]] = mapped_column(
        JSONB, default=lambda: ["in_person"], server_default='["in_person"]'
    )
    slot_duration_minutes: Mapped[int] = mapped_column(Integer, default=15, server_default="15")
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class DoctorDocument(IdMixin, Base):
    __tablename__ = "doctor_documents"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctor_profiles.id"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))  # photo|registration_certificate|degree|id_proof|other
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
