import uuid
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

Kind = Literal["lab", "diagnostic"]
OrderStatus = Literal["requested", "collected", "processing", "completed", "cancelled"]
Source = Literal["clinic", "external_lab", "patient"]
Flag = Literal["normal", "low", "high", "abnormal"]
Category = Literal[
    "lab_report", "imaging", "prescription", "discharge_summary", "surgery", "vaccination", "other"
]


# ---------------- catalogue ----------------


class ParameterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    unit: str | None = Field(default=None, max_length=40)
    ref_low: float | None = None
    ref_high: float | None = None
    ref_text: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _range(self) -> Self:
        if self.ref_low is not None and self.ref_high is not None and self.ref_high < self.ref_low:
            raise ValueError("The upper reference value is below the lower one")
        return self


class ParameterOut(ParameterIn):
    id: uuid.UUID


class TestIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    category: str = Field(min_length=2, max_length=80)
    kind: Kind = "lab"
    description: str | None = Field(default=None, max_length=500)
    sample_type: str | None = Field(default=None, max_length=80)
    parameters: list[ParameterIn] = Field(default_factory=list, max_length=60)


class TestOut(BaseModel):
    id: uuid.UUID
    name: str
    category: str
    kind: Kind
    description: str | None
    sample_type: str | None
    active: bool
    scope: Literal["platform", "clinic"]
    parameters: list[ParameterOut]


class ActiveIn(BaseModel):
    active: bool


# ---------------- orders ----------------


class CustomTest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    kind: Kind = "lab"


class OrderIn(BaseModel):
    test_ids: list[uuid.UUID] = Field(default_factory=list, max_length=40)
    custom: list[CustomTest] = Field(default_factory=list, max_length=20)
    notes: str | None = Field(default=None, max_length=1000)
    external_provider: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _something(self) -> Self:
        if not self.test_ids and not self.custom:
            raise ValueError("Choose at least one test")
        return self


class OrderStatusIn(BaseModel):
    status: OrderStatus
    note: str | None = Field(default=None, max_length=300)
    external_provider: str | None = Field(default=None, max_length=200)
    external_reference: str | None = Field(default=None, max_length=100)


class OrderItemOut(BaseModel):
    name: str
    category: str | None
    kind: Kind
    sample_type: str | None
    test_id: uuid.UUID | None


class OrderEventOut(BaseModel):
    status: str
    actor_name: str | None
    note: str | None
    created_at: datetime


class OrderOut(BaseModel):
    id: uuid.UUID
    reference: str
    status: OrderStatus
    clinic_id: uuid.UUID
    clinic_name: str
    patient_id: uuid.UUID
    appointment_id: uuid.UUID
    consultation_id: uuid.UUID
    doctor_name: str
    items: list[OrderItemOut]
    notes: str | None
    external_provider: str | None
    external_reference: str | None
    cancel_reason: str | None
    created_at: datetime
    report_count: int
    next_statuses: list[str]
    history: list[OrderEventOut]


class PatientOrder(BaseModel):
    id: uuid.UUID
    reference: str
    status: OrderStatus
    clinic_name: str
    doctor_name: str
    tests: list[str]
    created_at: datetime


# ---------------- reports ----------------


class ResultIn(BaseModel):
    parameter_id: uuid.UUID | None = None  # takes name, unit and range from the catalogue when not given
    name: str | None = Field(default=None, max_length=120)
    value: str = Field(min_length=1, max_length=120)
    unit: str | None = Field(default=None, max_length=40)
    ref_low: float | None = None
    ref_high: float | None = None
    ref_text: str | None = Field(default=None, max_length=120)
    flag: Flag | None = None  # as printed on the report; otherwise worked out from a numeric range

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.parameter_id is None and not (self.name or "").strip():
            raise ValueError("Each result needs a test name")
        if self.ref_low is not None and self.ref_high is not None and self.ref_high < self.ref_low:
            raise ValueError("The upper reference value is below the lower one")
        return self


class ResultsIn(BaseModel):
    results: list[ResultIn] = Field(min_length=1, max_length=80)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class ReviewIn(BaseModel):
    note: str = Field(min_length=3, max_length=3000)
    follow_up_consultation_id: uuid.UUID | None = None


class ResultOut(BaseModel):
    id: uuid.UUID
    name: str
    value: str
    value_number: float | None
    unit: str | None
    ref_low: float | None
    ref_high: float | None
    ref_text: str | None
    flag: Flag | None
    flag_source: str | None
    result_date: date
    source: Source
    voided: bool
    void_reason: str | None


class ReviewOut(BaseModel):
    note: str
    doctor_name: str | None
    follow_up_consultation_id: uuid.UUID | None
    created_at: datetime


class ReportOut(BaseModel):
    id: uuid.UUID
    title: str
    report_date: date
    source: Source
    lab_name: str | None
    clinic_id: uuid.UUID
    clinic_name: str
    patient_id: uuid.UUID
    patient_name: str
    order_id: uuid.UUID | None
    order_reference: str | None
    filename: str
    content_type: str
    size_bytes: int
    uploaded_by_name: str | None
    created_at: datetime
    reviewed: bool
    entered_in_error: bool
    error_reason: str | None
    via_consent: bool
    results: list[ResultOut]
    reviews: list[ReviewOut]  # doctors only
    category: str | None
    description: str | None


class UploadAck(BaseModel):
    """What someone who may upload but not read (front desk) gets back."""

    id: uuid.UUID
    title: str
    report_date: date


class DocumentUpdate(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    report_date: date
    category: Category
    description: str | None = Field(default=None, max_length=1000)
    lab_name: str | None = Field(default=None, max_length=200)


class DocumentChange(BaseModel):
    changed_at: datetime
    previous: dict[str, str | None]
