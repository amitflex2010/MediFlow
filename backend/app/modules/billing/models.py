import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.mixins import IdMixin, TimestampMixin
from app.db.session import Base

ZERO = Decimal("0.00")


def _fk(table: str, *, nullable: bool = False, index: bool = False) -> Mapped[Any]:
    return mapped_column(UUID(as_uuid=True), ForeignKey(f"{table}.id"), nullable=nullable, index=index)


def _money(default: bool = False) -> Mapped[Decimal]:
    if default:
        return mapped_column(Numeric(12, 2), default=ZERO, server_default="0")
    return mapped_column(Numeric(12, 2))


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class BillingService(IdMixin, TimestampMixin, Base):
    """One entry of a clinic's price list."""

    __tablename__ = "billing_services"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    name: Mapped[str] = mapped_column(String(200))
    price: Mapped[Decimal] = _money()
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=ZERO, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class BillingCounter(Base):
    __tablename__ = "billing_counters"

    clinic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clinics.id"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(10), primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer)


class Invoice(IdMixin, Base):
    """Issued once and never edited. Only the money totals and the cancellation mark change (DB trigger)."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("clinic_id", "number", name="uq_invoice_number"),
        UniqueConstraint("clinic_id", "idempotency_key", name="uq_invoice_key"),
    )

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    patient_id: Mapped[uuid.UUID] = _fk("patients", index=True)
    appointment_id: Mapped[uuid.UUID | None] = _fk("appointments", nullable=True, index=True)
    number: Mapped[str] = mapped_column(String(60))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    subtotal: Mapped[Decimal] = _money()
    discount: Mapped[Decimal] = _money()
    tax: Mapped[Decimal] = _money()
    total: Mapped[Decimal] = _money()
    paid: Mapped[Decimal] = _money(default=True)  # everything recorded as received
    refunded: Mapped[Decimal] = _money(default=True)  # returned to the patient
    reversed: Mapped[Decimal] = _money(default=True)  # recorded in error, so owed again
    discount_reason: Mapped[str | None] = mapped_column(String(300))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)  # clinic and patient as printed
    issued_by: Mapped[uuid.UUID] = _fk("users")
    issued_at: Mapped[datetime] = _now()
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(String(300))


class InvoiceLine(IdMixin, Base):
    __tablename__ = "invoice_lines"

    invoice_id: Mapped[uuid.UUID] = _fk("invoices", index=True)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # consultation | service
    service_id: Mapped[uuid.UUID | None] = _fk("billing_services", nullable=True)
    description: Mapped[str] = mapped_column(String(250))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = _money()
    discount: Mapped[Decimal] = _money()
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    tax: Mapped[Decimal] = _money()
    amount: Mapped[Decimal] = _money()  # quantity * price - discount + tax


class Payment(IdMixin, Base):
    """Money received. Append-only."""

    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("clinic_id", "idempotency_key", name="uq_payment_key"),)

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    invoice_id: Mapped[uuid.UUID] = _fk("invoices", index=True)
    number: Mapped[str] = mapped_column(String(60))  # receipt number
    amount: Mapped[Decimal] = _money()
    method: Mapped[str] = mapped_column(String(20))
    reference: Mapped[str | None] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    received_by: Mapped[uuid.UUID] = _fk("users")
    received_at: Mapped[datetime] = _now()


class Refund(IdMixin, Base):
    """A request to return or reverse part of a payment, decided once by someone else."""

    __tablename__ = "refunds"

    tenant_id: Mapped[uuid.UUID] = _fk("tenants", index=True)
    clinic_id: Mapped[uuid.UUID] = _fk("clinics", index=True)
    invoice_id: Mapped[uuid.UUID] = _fk("invoices", index=True)
    payment_id: Mapped[uuid.UUID] = _fk("payments", index=True)
    kind: Mapped[str] = mapped_column(String(10))  # refund | reversal
    amount: Mapped[Decimal] = _money()
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), default="requested", server_default="requested")
    requested_by: Mapped[uuid.UUID] = _fk("users")
    requested_at: Mapped[datetime] = _now()
    decided_by: Mapped[uuid.UUID | None] = _fk("users", nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(300))
    method: Mapped[str | None] = mapped_column(String(20))  # how the money went back
    reference: Mapped[str | None] = mapped_column(String(100))
