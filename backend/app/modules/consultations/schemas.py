import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

Status = Literal["draft", "in_progress", "finalized"]
ItemKind = Literal["allergy", "condition", "medication", "procedure", "vaccination"]


# ---------------- diagnoses ----------------


class DiagnosisOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    system: str


class DiagnosisIn(BaseModel):
    """Either a catalogue entry or free text (for anything the catalogue does not hold)."""

    diagnosis_id: uuid.UUID | None = None
    label: str | None = Field(default=None, min_length=2, max_length=200)
    is_primary: bool = False
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _one_source(self) -> Self:
        if (self.diagnosis_id is None) == (self.label is None):
            raise ValueError("Give either a catalogue diagnosis or a free-text label")
        return self


class DiagnosisLine(BaseModel):
    id: uuid.UUID
    diagnosis_id: uuid.UUID | None
    code: str | None
    label: str
    is_primary: bool
    note: str | None


# ---------------- consultation ----------------


class ConsultationFields(BaseModel):
    chief_complaint: str | None = Field(default=None, max_length=2000)
    symptoms: str | None = Field(default=None, max_length=5000)
    symptom_duration: str | None = Field(default=None, max_length=100)
    history: str | None = Field(default=None, max_length=5000)
    examination: str | None = Field(default=None, max_length=5000)
    assessment: str | None = Field(default=None, max_length=5000)
    plan: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=5000)


class ConsultationSave(ConsultationFields):
    version: int = Field(ge=1)  # the version the doctor was editing; refused if someone saved since
    diagnoses: list[DiagnosisIn] | None = None  # None leaves them as they are; a list replaces them
    medications_reviewed: bool | None = None


class FinalizeIn(BaseModel):
    version: int = Field(ge=1)
    complete_appointment: bool = True


class AddendumIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    text: str = Field(min_length=3, max_length=5000)


class AddendumOut(BaseModel):
    id: uuid.UUID
    reason: str
    text: str
    author_user_id: uuid.UUID
    author_name: str | None
    created_at: datetime


class RevisionOut(BaseModel):
    revision: int
    kind: str
    author_name: str | None
    created_at: datetime


class ConsultationOut(ConsultationFields):
    id: uuid.UUID
    appointment_id: uuid.UUID
    appointment_reference: str
    appointment_status: str
    clinic_id: uuid.UUID
    clinic_name: str
    patient_id: uuid.UUID
    patient_name: str
    doctor_id: uuid.UUID
    doctor_name: str
    status: Status
    version: int
    started_at: datetime
    updated_at: datetime
    finalized_at: datetime | None
    medications_reviewed_at: datetime | None
    diagnoses: list[DiagnosisLine]
    addenda: list[AddendumOut]
    revisions: list[RevisionOut]
    editable: bool
    can_add_addendum: bool


# ---------------- vitals ----------------

TempUnit = Literal["C", "F"]
HeightUnit = Literal["cm", "in"]
WeightUnit = Literal["kg", "lb"]


class VitalsIn(BaseModel):
    measured_at: datetime | None = None  # defaults to now
    source: Literal["clinician", "device", "patient"] = "clinician"
    bp_systolic: int | None = Field(default=None, ge=40, le=300)
    bp_diastolic: int | None = Field(default=None, ge=20, le=200)
    pulse: int | None = Field(default=None, ge=20, le=300)
    temperature: float | None = None
    temperature_unit: TempUnit = "C"
    height: float | None = None
    height_unit: HeightUnit = "cm"
    weight: float | None = None
    weight_unit: WeightUnit = "kg"
    respiratory_rate: int | None = Field(default=None, ge=4, le=80)
    spo2: int | None = Field(default=None, ge=50, le=100)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.bp_systolic is None) != (self.bp_diastolic is None):
            raise ValueError("Give both systolic and diastolic blood pressure")
        if (
            self.bp_systolic is not None
            and self.bp_diastolic is not None
            and self.bp_systolic <= self.bp_diastolic
        ):
            raise ValueError("Systolic pressure must be higher than diastolic")
        if self.temperature is not None:
            lo, hi = (30.0, 45.0) if self.temperature_unit == "C" else (86.0, 113.0)
            if not lo <= self.temperature <= hi:
                raise ValueError(f"Temperature must be between {lo:g} and {hi:g} °{self.temperature_unit}")
        if self.height is not None:
            lo, hi = (30.0, 272.0) if self.height_unit == "cm" else (12.0, 107.0)
            if not lo <= self.height <= hi:
                raise ValueError(f"Height must be between {lo:g} and {hi:g} {self.height_unit}")
        if self.weight is not None:
            lo, hi = (1.0, 700.0) if self.weight_unit == "kg" else (2.0, 1540.0)
            if not lo <= self.weight <= hi:
                raise ValueError(f"Weight must be between {lo:g} and {hi:g} {self.weight_unit}")
        fields = (
            self.bp_systolic,
            self.pulse,
            self.temperature,
            self.height,
            self.weight,
            self.respiratory_rate,
            self.spo2,
        )
        if all(v is None for v in fields):
            raise ValueError("Record at least one measurement")
        return self


class VitalsOut(BaseModel):
    id: uuid.UUID
    measured_at: datetime
    source: str
    recorded_by_name: str | None
    clinic_id: uuid.UUID
    clinic_name: str
    consultation_id: uuid.UUID | None
    bp_systolic: int | None
    bp_diastolic: int | None
    pulse: int | None
    temperature_c: float | None
    height_cm: float | None
    weight_kg: float | None
    bmi: float | None
    respiratory_rate: int | None
    spo2: int | None
    units: dict[str, str]  # unit of each value as stored and as originally entered
    entered: dict[str, dict[str, float | str]]
    via_consent: bool


# ---------------- allergies, conditions, medications ----------------


class ItemIn(BaseModel):
    kind: ItemKind
    name: str = Field(min_length=2, max_length=200)
    detail: str | None = Field(default=None, max_length=500)


class ItemResolve(BaseModel):
    status: Literal["resolved", "entered_in_error"] = "resolved"
    resolution: str = Field(min_length=3, max_length=300)


class ItemOut(BaseModel):
    id: uuid.UUID
    kind: ItemKind
    name: str
    detail: str | None
    status: str
    clinic_id: uuid.UUID
    clinic_name: str
    recorded_by_name: str | None
    created_at: datetime
    resolved_at: datetime | None
    resolution: str | None
    via_consent: bool
