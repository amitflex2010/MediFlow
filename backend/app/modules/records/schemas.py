import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

RecordType = Literal[
    "visits",
    "consultations",
    "prescriptions",
    "reports",
    "documents",
    "allergies",
    "conditions",
    "medications",
    "procedures",
    "vaccinations",
    "vitals",
]


class ConsentIn(BaseModel):
    purpose: str = Field(min_length=3, max_length=300)
    record_types: list[RecordType] | None = Field(default=None, min_length=1)  # None = everything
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
    purpose: str | None
    record_types: list[str] | None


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
    appointment_id: uuid.UUID | None = None  # groups the records of one visit
    details: dict[str, str] = Field(default_factory=dict)
    current: bool = True  # false for closed allergies, conditions and medications (history)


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


class Facet(BaseModel):
    id: uuid.UUID
    name: str


class TimelineOut(BaseModel):
    entries: list[ChartEntry]
    total: int
    clinics: list[Facet]  # choices for the filters, from what the viewer may see
    doctors: list[Facet]
    not_shared: list[str]  # record types the patient left out of the share


class AccessEntry(BaseModel):
    at: datetime
    who: str
    clinic: str | None
    action: str


class TrendPoint(BaseModel):
    at: datetime
    value: float
    value2: float | None = None  # diastolic, for blood pressure
    source: str
    ref_low: float | None = None  # as printed on the report
    ref_high: float | None = None
    flags: list[str] = []  # doctors only: outside a limit the clinic set


class TrendSeries(BaseModel):
    key: str
    label: str
    unit: str | None
    points: list[TrendPoint]  # oldest first; empty means no readings, not a normal result


class DashboardAppointment(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    start_at: datetime
    timezone: str
    doctor_name: str
    clinic_name: str


class PendingAction(BaseModel):
    text: str
    link: str  # a page of the patient portal


class DashboardRecord(BaseModel):
    id: uuid.UUID
    title: str
    at: datetime
    clinic_name: str


class FollowUp(BaseModel):
    due: date
    note: str | None
    doctor_name: str
    clinic_name: str


class DashboardOut(BaseModel):
    records_open: bool
    upcoming: list[DashboardAppointment]
    recent: list[DashboardAppointment]
    actions: list[PendingAction]
    follow_ups: list[FollowUp]
    prescriptions: list[DashboardRecord]
    reports: list[DashboardRecord]
