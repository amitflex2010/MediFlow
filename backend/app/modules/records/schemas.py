import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class ConsentIn(BaseModel):
    clinic_id: uuid.UUID
    expires_at: datetime | None = None
    note: str | None = Field(default=None, max_length=300)


class ConsentOut(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    clinic_id: uuid.UUID
    clinic_name: str
    city: str | None
    created_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    active: bool


class Source(BaseModel):
    type: str  # clinic | patient
    label: str  # e.g. "Sunrise Health Central" or "Reported by the patient"
    clinic_id: uuid.UUID | None = None
    organisation: str | None = None


class Author(BaseModel):
    user_id: uuid.UUID | None
    name: str | None


class ChartEntry(BaseModel):
    id: uuid.UUID
    kind: str
    occurred_at: datetime
    title: str
    summary: str | None
    source: Source
    author: Author
    via_consent: bool  # true when it comes from another clinic under the patient's consent


class ChartHeader(BaseModel):
    id: uuid.UUID
    patient_number: str
    clinic_patient_number: str
    name: str
    date_of_birth: date
    age: int
    gender: str
    blood_group: str | None
    is_minor: bool
    mobile: str | None
    mobile_verified: bool
    registered_at: datetime
    registration_source: str


class ChartAppointment(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    start_at: datetime
    consultation_type: str
    reason: str | None
    symptoms: str | None
    clinic_id: uuid.UUID
    clinic_name: str
    timezone: str
    doctor_name: str
    queue_number: int | None
    queue_state: str | None
    arrival: str | None
    waiting_position: int | None


class Alert(BaseModel):
    kind: str  # allergy | condition | minor
    text: str
    source: Source
    recorded_at: datetime | None


class Section(BaseModel):
    key: str
    title: str
    available: bool
    note: str | None = None
    entries: list[ChartEntry] = []


class SelfReported(BaseModel):
    height_cm: float | None
    weight_kg: float | None
    known_allergies: str | None
    chronic_conditions: str | None
    source: Source
    recorded_at: datetime


class CrossClinic(BaseModel):
    consent_active: bool
    expires_at: datetime | None
    note: str


class ChartOut(BaseModel):
    patient: ChartHeader
    appointment: ChartAppointment | None
    alerts: list[Alert]
    self_reported: SelfReported
    sections: list[Section]
    cross_clinic: CrossClinic


class DoctorAppt(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    start_at: datetime
    end_at: datetime
    timezone: str
    clinic_id: uuid.UUID
    clinic_name: str
    patient_id: uuid.UUID
    patient_name: str
    consultation_type: str
    reason: str | None
    queue_number: int | None
    queue_state: str | None
    priority: bool
    arrival: str | None
    chart_available: bool
    actions: list[str]


class DoctorDashboard(BaseModel):
    day: date
    totals: dict[str, int]
    appointments: list[DoctorAppt]
    in_consultation: list[DoctorAppt]
    waiting: list[DoctorAppt]
    upcoming: list[DoctorAppt]


__all__ = ["Any"]
