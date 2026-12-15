import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin, TimestampMixin
from app.db.session import Base


class Patient(IdMixin, TimestampMixin, Base):
    """Global patient identity. Clinic relationships live in ClinicRegistration.

    owner_user_id is the account that manages this profile (the patient themself, or a guardian).
    It is NULL for walk-in patients registered by clinic staff who have no account.
    """

    __tablename__ = "patients"
    __table_args__ = (
        Index(
            "uq_patient_self_per_owner",
            "owner_user_id",
            unique=True,
            postgresql_where=text("relationship = 'self'"),
        ),
    )

    patient_number: Mapped[str] = mapped_column(String(20), unique=True)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    # self | spouse | child | parent | sibling | other (relationship to the account holder)
    relationship: Mapped[str] = mapped_column(String(20), default="self", server_default="self")
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(20))  # female | male | other | undisclosed
    mobile: Mapped[str | None] = mapped_column(String(20), index=True)  # normalised E.164
    email: Mapped[str | None] = mapped_column(String(254))
    address: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    emergency_contact: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    blood_group: Mapped[str | None] = mapped_column(String(5))
    health_profile: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    mobile_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClinicRegistration(IdMixin, TimestampMixin, Base):
    __tablename__ = "clinic_registrations"
    __table_args__ = (
        UniqueConstraint("clinic_id", "patient_id", name="uq_registration_clinic_patient"),
        UniqueConstraint("clinic_id", "clinic_patient_number", name="uq_registration_clinic_number"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"), index=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id"), index=True)
    clinic_patient_number: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(20))  # self | staff
    registered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class ClinicPatientCounter(Base):
    """Atomic per-clinic sequence for clinic patient numbers."""

    __tablename__ = "clinic_patient_counters"

    clinic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clinics.id"), primary_key=True
    )
    last_value: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class OtpChallenge(IdMixin, Base):
    __tablename__ = "otp_challenges"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id", ondelete="CASCADE"), index=True
    )
    channel: Mapped[str] = mapped_column(String(10))  # mobile | email
    destination: Mapped[str] = mapped_column(String(254))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
