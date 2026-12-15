import uuid
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

Status = Literal["draft", "reviewed", "issued", "superseded", "discarded"]
Food = Literal["before_food", "after_food", "with_food", "empty_stomach", "any"]


# ---------------- medicine catalogue ----------------


class MedicineIn(BaseModel):
    generic_name: str = Field(min_length=2, max_length=200)
    brand_name: str | None = Field(default=None, max_length=200)
    strength: str | None = Field(default=None, max_length=60)
    dosage_form: str | None = Field(default=None, max_length=60)
    route: str | None = Field(default=None, max_length=40)


class MedicineActive(BaseModel):
    active: bool


class MedicineOut(BaseModel):
    id: uuid.UUID
    generic_name: str
    brand_name: str | None
    strength: str | None
    dosage_form: str | None
    route: str | None
    active: bool
    scope: Literal["platform", "clinic"]
    display: str  # e.g. "Paracetamol 500 mg tablet (Calpol)"


# ---------------- prescription content ----------------


class ItemIn(BaseModel):
    """A catalogue medicine or free text. Dose and frequency, in the doctor's words, are required."""

    medicine_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=250)
    strength: str | None = Field(default=None, max_length=60)
    dosage_form: str | None = Field(default=None, max_length=60)
    route: str | None = Field(default=None, max_length=40)
    dose: str = Field(min_length=1, max_length=100)
    frequency: str = Field(min_length=1, max_length=100)
    duration_days: int | None = Field(default=None, ge=1, le=730)
    food: Food | None = None
    instructions: str | None = Field(default=None, max_length=500)
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.medicine_id is None) == (self.name is None):
            raise ValueError("Give either a catalogue medicine or a free-text name")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("The end date cannot be before the start date")
        return self


class ItemOut(BaseModel):
    position: int
    medicine_id: uuid.UUID | None
    name: str
    generic_name: str | None
    strength: str | None
    dosage_form: str | None
    route: str | None
    dose: str
    frequency: str
    duration_days: int | None
    food: str | None
    instructions: str | None
    start_date: date | None
    end_date: date | None


class PrescriptionSave(BaseModel):
    version: int = Field(ge=1)
    items: list[ItemIn] | None = None  # None keeps the medicines; a list replaces them
    advice: str | None = Field(default=None, max_length=3000)
    follow_up_note: str | None = Field(default=None, max_length=500)
    follow_up_date: date | None = None


class IssueIn(BaseModel):
    version: int = Field(ge=1)
    acknowledge_warnings: bool = False


class AmendIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class Warning_(BaseModel):
    kind: str  # allergy | duplicate
    message: str


class EventOut(BaseModel):
    kind: str
    revision: int
    actor_name: str | None
    created_at: datetime
    details: dict


class PrescriptionOut(BaseModel):
    id: uuid.UUID
    reference: str
    revision: int
    display_reference: str  # "RX-… " or "RX-… (revision 2)"
    status: Status
    version: int
    consultation_id: uuid.UUID
    appointment_id: uuid.UUID
    clinic_id: uuid.UUID
    clinic_name: str
    patient_id: uuid.UUID
    patient_name: str
    doctor_name: str
    items: list[ItemOut]
    advice: str | None
    follow_up_note: str | None
    follow_up_date: date | None
    created_at: datetime
    updated_at: datetime
    reviewed_at: datetime | None
    issued_at: datetime | None
    superseded_at: datetime | None
    supersedes_id: uuid.UUID | None
    superseded_by: uuid.UUID | None
    amendment_reason: str | None
    content_hash: str | None
    warnings: list[Warning_]
    actions: list[str]
    history: list[EventOut]


class PrescriptionSummary(BaseModel):
    id: uuid.UUID
    reference: str
    display_reference: str
    revision: int
    status: Status
    issued_at: datetime | None
    clinic_name: str
    doctor_name: str
    medicines: list[str]
    is_new: bool  # issued and not yet opened by the patient
    superseded_by: uuid.UUID | None
