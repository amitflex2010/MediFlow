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
    checked_in_at: datetime | None = None
    queue_number: int | None = None
    queue_state: str | None = None  # waiting | called | in_consultation (while in the queue)
    priority: bool = False
    priority_reason: str | None = None
    arrival: str | None = None  # early | on_time | late, relative to the slot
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


class QueueActionIn(BaseModel):
    action: Literal["call", "uncall", "prioritize", "deprioritize"]
    reason: str | None = Field(default=None, max_length=500)


class CallNextIn(BaseModel):
    clinic_id: uuid.UUID
    doctor_id: uuid.UUID | None = None  # doctors call for themselves; staff name the doctor


class QueueItem(BaseModel):
    appointment_id: uuid.UUID
    reference: str
    queue_number: int
    position: int | None  # 1 = next; None once in consultation
    patient_name: str
    status: str
    state: str  # waiting | called | in_consultation
    priority: bool
    priority_reason: str | None
    arrived_at: datetime | None
    scheduled_start: datetime
    arrival: str | None
    waited_minutes: int | None
    walk_in: bool


class DoctorQueue(BaseModel):
    doctor_id: uuid.UUID
    doctor_name: str
    clinic_id: uuid.UUID
    clinic_name: str
    in_consultation: list[QueueItem]
    waiting: list[QueueItem]
    completed_today: int
    still_expected: int  # confirmed for today but not yet arrived


class QueueOut(BaseModel):
    day: date
    doctors: list[DoctorQueue]


class DoctorDay(BaseModel):
    doctor_id: uuid.UUID
    doctor_name: str
    clinic_name: str
    counts: dict[str, int]
    queue_length: int
    appointments: list[AppointmentOut]


class FrontDeskOut(BaseModel):
    day: date
    totals: dict[str, int]
    walk_ins: int
    average_wait_minutes: int | None
    upcoming: list[AppointmentOut]
    doctors: list[DoctorDay]


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=1000)


class NoteOut(BaseModel):
    id: uuid.UUID
    author_user_id: uuid.UUID | None
    author_name: str | None
    note: str
    created_at: datetime


class FilterClinic(BaseModel):
    id: uuid.UUID
    name: str


class DiscoverFilters(BaseModel):
    specializations: list[str]
    clinics: list[FilterClinic]
