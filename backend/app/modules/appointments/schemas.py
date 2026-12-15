import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

ConsultationType = Literal["in_person", "teleconsultation"]
Status = Literal[
    "requested", "confirmed", "checked_in", "waiting", "in_consultation", "completed", "cancelled", "no_show"
]
StaffSource = Literal["receptionist", "walk_in", "phone"]


class BookIn(BaseModel):
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    clinic_id: uuid.UUID
    start_at: datetime
    consultation_type: ConsultationType = "in_person"
    reason: str | None = Field(default=None, max_length=1000)
    symptoms: str | None = Field(default=None, max_length=2000)
    source: StaffSource = "receptionist"  # ignored for patients: always the patient portal


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class RescheduleIn(BaseModel):
    start_at: datetime
    consultation_type: ConsultationType | None = None
    reason: str | None = Field(default=None, max_length=500)


class StatusIn(BaseModel):
    status: Status
    reason: str | None = Field(default=None, max_length=500)


class HistoryOut(BaseModel):
    from_status: str | None
    to_status: str
    event: str
    actor_user_id: uuid.UUID | None
    reason: str | None
    detail: str | None
    created_at: datetime


class AppointmentOut(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    source: str
    walk_in: bool
    clinic_id: uuid.UUID
    clinic_name: str
    timezone: str
    doctor_id: uuid.UUID
    doctor_name: str
    patient_id: uuid.UUID
    patient_name: str
    start_at: datetime
    end_at: datetime
    consultation_type: str
    reason: str | None
    symptoms: str | None
    needs_attention: bool
    reschedule_count: int
    cancelled_reason: str | None
    # what the viewer may do next, so screens need no hard-coded rules
    actions: list[str] = []


class AppointmentDetail(AppointmentOut):
    history: list[HistoryOut]


class DiscoverClinic(BaseModel):
    clinic_id: uuid.UUID
    clinic_name: str
    city: str | None
    consultation_fee: Decimal
    follow_up_fee: Decimal
    consultation_types: list[Any]
    slot_duration_minutes: int
    requires_approval: bool


class DiscoverDoctor(BaseModel):
    id: uuid.UUID
    full_name: str
    qualifications: list[Any]
    experience_years: int | None
    bio: str | None
    specializations: list[str]
    clinics: list[DiscoverClinic]


class Policy(BaseModel):
    window_days: int
    min_notice_minutes: int
    cancel_cutoff_minutes: int
    slot_hold_minutes: int


__all__ = ["date"]
