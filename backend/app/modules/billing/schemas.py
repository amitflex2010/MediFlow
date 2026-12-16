import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Method = Literal["cash", "upi", "card", "bank_transfer"]
RefundKind = Literal["refund", "reversal"]
Money = Annotated[Decimal, Field(ge=0, le=10_000_000, decimal_places=2)]
PositiveMoney = Annotated[Decimal, Field(gt=0, le=10_000_000, decimal_places=2)]
Key = Annotated[str, Field(min_length=8, max_length=64)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class SettingsIn(BaseModel):
    clinic_id: uuid.UUID
    allow_partial: bool = False
    tax_registration: str | None = Field(default=None, max_length=40)


class SettingsOut(BaseModel):
    allow_partial: bool
    tax_registration: str | None


class ServiceIn(BaseModel):
    clinic_id: uuid.UUID
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
    price: Money
    tax_rate: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)] = Decimal("0")


class ServiceUpdate(BaseModel):
    price: Money | None = None
    tax_rate: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)] | None = None
    active: bool | None = None


class ServiceOut(BaseModel):
    id: uuid.UUID
    name: str
    price: Decimal
    tax_rate: Decimal
    active: bool


class LineIn(BaseModel):
    service_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=100)
    discount: Money = Decimal("0")


class InvoiceIn(BaseModel):
    clinic_id: uuid.UUID
    patient_id: uuid.UUID | None = None  # required without an appointment
    appointment_id: uuid.UUID | None = None
    consultation: Literal["consultation", "follow_up"] | None = None
    consultation_discount: Money = Decimal("0")
    items: list[LineIn] = Field(default_factory=list, max_length=50)
    discount_reason: str | None = Field(default=None, max_length=300)
    idempotency_key: Key


class PaymentIn(BaseModel):
    amount: PositiveMoney
    method: Method
    reference: str | None = Field(default=None, max_length=100)
    idempotency_key: Key


class RefundIn(BaseModel):
    payment_id: uuid.UUID
    kind: RefundKind = "refund"
    amount: PositiveMoney
    reason: Reason


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)
    method: Method | None = None  # how the money went back; the payment's method if not given
    reference: str | None = Field(default=None, max_length=100)


class CancelIn(BaseModel):
    reason: Reason


class LineOut(BaseModel):
    description: str
    quantity: int
    unit_price: Decimal
    discount: Decimal
    tax_rate: Decimal
    tax: Decimal
    amount: Decimal


class PaymentOut(BaseModel):
    id: uuid.UUID
    number: str
    amount: Decimal
    method: str
    reference: str | None
    received_at: datetime
    refundable: Decimal


class RefundOut(BaseModel):
    id: uuid.UUID
    payment_id: uuid.UUID
    kind: str
    amount: Decimal
    reason: str | None  # not shown to patients
    status: str
    requested_at: datetime
    requested_by_me: bool
    decision_note: str | None


class InvoiceSummary(BaseModel):
    id: uuid.UUID
    number: str
    issued_at: datetime
    clinic_id: uuid.UUID
    clinic_name: str
    patient_name: str
    total: Decimal
    balance: Decimal
    status: str
    refund_waiting: bool


class InvoiceOut(InvoiceSummary):
    appointment_reference: str | None
    subtotal: Decimal
    discount: Decimal
    tax: Decimal
    paid: Decimal
    refunded: Decimal
    discount_reason: str | None
    cancel_reason: str | None
    allow_partial: bool
    lines: list[LineOut]
    payments: list[PaymentOut]
    refunds: list[RefundOut]


class BillableAppointment(BaseModel):
    id: uuid.UUID
    reference: str
    patient_id: uuid.UUID
    patient_name: str
    doctor_name: str
    start_at: datetime
    consultation_fee: Decimal
    follow_up_fee: Decimal
    invoice_number: str | None  # a consultation charge already exists


class Options(BaseModel):
    services: list[ServiceOut]
    appointment: BillableAppointment | None


class MethodTotal(BaseModel):
    method: str
    received: Decimal
    returned: Decimal  # approved refunds and reversals


class DaySummary(BaseModel):
    methods: list[MethodTotal]
    received: Decimal
    returned: Decimal
    net: Decimal
    outstanding: Decimal  # still owed on all invoices of the clinic
