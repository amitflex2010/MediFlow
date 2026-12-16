import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin
from app.db.session import Base


def _fk(table: str, **kw: Any) -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id"), **kw)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentKey(IdMixin, Base):
    __tablename__ = "agent_keys"

    user_id: Mapped[uuid.UUID] = _fk("users", index=True)
    name: Mapped[str] = mapped_column(String(80))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    can_act: Mapped[bool] = mapped_column(Boolean)
    token_version: Mapped[int] = mapped_column(Integer)  # "revoke sessions" kills the key too
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentProposal(IdMixin, Base):
    """An action an agent asked for. Nothing happens until it is confirmed, and then only once."""

    __tablename__ = "agent_proposals"

    key_id: Mapped[uuid.UUID] = _fk("agent_keys", index=True)
    action: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10))  # pending | running | done | failed | cancelled
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class FollowUpTask(IdMixin, Base):
    __tablename__ = "follow_up_tasks"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    due_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), server_default="open")  # open | done
    created_by: Mapped[uuid.UUID] = _fk("users")
    created_at: Mapped[datetime] = _created()
    done_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
