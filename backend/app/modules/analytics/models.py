import uuid

from sqlalchemy import Boolean, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin, TimestampMixin
from app.db.session import Base


class HealthThreshold(IdMixin, TimestampMixin, Base):
    """A clinic's own limit for flagging a reading to its doctors. None exist until an admin sets one."""

    __tablename__ = "health_thresholds"
    __table_args__ = (UniqueConstraint("clinic_id", "measure", "direction", name="uq_threshold"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id"), index=True)
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("clinics.id"))
    measure: Mapped[str] = mapped_column(String(30))
    direction: Mapped[str] = mapped_column(String(5))  # above | below
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(30))
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    updated_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
