import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.scheduling.engine import parse_hhmm

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
ConsultationType = Literal["in_person", "teleconsultation"]
HHMM = str


def _check(*values: str | None) -> None:
    for v in values:
        if v is not None and not _HHMM.match(v):
            raise ValueError("time must be HH:MM (24 hour)")


def _check_range(start: str | None, end: str | None) -> None:
    if (start is None) != (end is None):
        raise ValueError("give both start and end, or neither for a full day")
    if start and end:
        _check(start, end)
        if parse_hhmm(start) >= parse_hhmm(end):
            raise ValueError("start must be before end")


class TimeRange(BaseModel):
    start: HHMM
    end: HHMM

    @model_validator(mode="after")
    def _valid(self) -> "TimeRange":
        _check_range(self.start, self.end)
        return self


def validate_breaks(start: str, end: str, breaks: list[TimeRange]) -> None:
    prev = parse_hhmm(start)
    for b in sorted(breaks, key=lambda x: parse_hhmm(x.start)):
        if parse_hhmm(b.start) < prev or parse_hhmm(b.end) > parse_hhmm(end):
            raise ValueError("breaks must lie inside the working hours and must not overlap")
        prev = parse_hhmm(b.end)


class ScheduleBase(BaseModel):
    day_of_week: int = Field(ge=0, le=6, description="Monday = 0")
    start: HHMM
    end: HHMM
    slot_duration_minutes: int | None = Field(default=None, ge=5, le=240)
    buffer_minutes: int = Field(default=0, ge=0, le=120)
    consultation_types: list[ConsultationType] = ["in_person"]
    breaks: list[TimeRange] = []
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def _valid(self) -> "ScheduleBase":
        _check_range(self.start, self.end)
        if not self.consultation_types:
            raise ValueError("at least one consultation type is required")
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not be before effective_from")
        validate_breaks(self.start, self.end, self.breaks)
        return self


class ScheduleCreate(ScheduleBase):
    clinic_id: uuid.UUID


class ScheduleUpdate(BaseModel):
    start: HHMM | None = None
    end: HHMM | None = None
    slot_duration_minutes: int | None = Field(default=None, ge=5, le=240)
    buffer_minutes: int | None = Field(default=None, ge=0, le=120)
    consultation_types: list[ConsultationType] | None = None
    breaks: list[TimeRange] | None = None
    effective_to: date | None = None
    status: Literal["active", "inactive"] | None = None
    force: bool = False  # proceed although existing bookings would fall outside the new hours

    @model_validator(mode="after")
    def _valid(self) -> "ScheduleUpdate":
        _check(self.start, self.end)
        if self.consultation_types is not None and not self.consultation_types:
            raise ValueError("at least one consultation type is required")
        return self


class ScheduleOut(BaseModel):
    id: uuid.UUID
    doctor_id: uuid.UUID
    clinic_id: uuid.UUID
    day_of_week: int
    start: HHMM
    end: HHMM
    slot_duration_minutes: int | None
    buffer_minutes: int
    consultation_types: list[str]
    breaks: list[TimeRange]
    effective_from: date
    effective_to: date | None
    status: str


class ExceptionCreate(BaseModel):
    kind: Literal["leave", "emergency", "block", "override"]
    clinic_id: uuid.UUID | None = None  # None = every clinic of the doctor
    start_date: date
    end_date: date | None = None
    start: HHMM | None = None  # None = the whole day(s)
    end: HHMM | None = None
    windows: list[TimeRange] = []  # override: replaces the weekly hours on these dates
    reason: str | None = Field(default=None, max_length=500)
    force: bool = False

    @model_validator(mode="after")
    def _valid(self) -> "ExceptionCreate":
        self.end_date = self.end_date or self.start_date
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        _check_range(self.start, self.end)
        if self.kind == "block" and (self.start is None or self.end_date != self.start_date):
            raise ValueError("a block needs a time range on a single day")
        if self.kind == "override":
            if not self.windows:
                raise ValueError("an override needs at least one window")
            if self.clinic_id is None:
                raise ValueError("an override must name the clinic it applies to")
        elif self.windows:
            raise ValueError("windows are only for overrides")
        return self


class ClosureCreate(BaseModel):
    start_date: date
    end_date: date | None = None
    start: HHMM | None = None
    end: HHMM | None = None
    reason: str | None = Field(default=None, max_length=500)
    force: bool = False

    @model_validator(mode="after")
    def _valid(self) -> "ClosureCreate":
        self.end_date = self.end_date or self.start_date
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        _check_range(self.start, self.end)
        return self


class ExceptionOut(BaseModel):
    id: uuid.UUID
    kind: str
    doctor_id: uuid.UUID | None
    clinic_id: uuid.UUID | None
    start_date: date
    end_date: date
    start: HHMM | None
    end: HHMM | None
    windows: list[TimeRange]
    reason: str | None


class SlotOut(BaseModel):
    start_at: datetime  # UTC
    end_at: datetime
    local_date: date
    local_start: HHMM
    local_end: HHMM
    consultation_type: str


class AvailabilityOut(BaseModel):
    doctor_id: uuid.UUID
    clinic_id: uuid.UUID
    timezone: str
    consultation_type: str
    slots: list[SlotOut]
    has_working_hours: bool


class ReserveIn(BaseModel):
    doctor_id: uuid.UUID
    clinic_id: uuid.UUID
    start_at: datetime
    consultation_type: ConsultationType = "in_person"
    patient_id: uuid.UUID | None = None


class ReservationOut(BaseModel):
    id: uuid.UUID
    doctor_id: uuid.UUID
    clinic_id: uuid.UUID
    patient_id: uuid.UUID | None
    start_at: datetime
    end_at: datetime
    consultation_type: str
    status: str
    held_until: datetime | None
    needs_attention: bool


class ConfirmIn(BaseModel):
    patient_id: uuid.UUID | None = None
