import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin
from app.db.session import Base


class RecordConsent(IdMixin, Base):
    """A patient's permission for doctors at one clinic to see records held by *other* clinics.

    Records of the clinic itself need no consent. Granted by whoever owns the profile (the patient or a
    guardian), optionally time-limited, and revocable at any time. Active = not revoked and not expired.
    """

    __tablename__ = "record_consents"

    patient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("patients.id"), index=True)
    grantee_clinic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clinics.id"), index=True
    )
    granted_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(Text)
    purpose: Mapped[str | None] = mapped_column(String(300))  # null on grants made before Sprint 12
    record_types: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))  # null = everything
