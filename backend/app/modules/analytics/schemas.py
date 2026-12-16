import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Cell = str | int | float | None


class Stat(BaseModel):
    label: str
    value: str
    how: str  # the calculation rule, shown with the figure


class Table(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[Cell]]
    chart: int | None = None  # the column to draw as bars


class AnalyticsOut(BaseModel):
    date_from: date
    date_to: date
    stats: list[Stat]
    tables: list[Table]


Measure = Literal[
    "bp_systolic",
    "bp_diastolic",
    "weight",
    "bmi",
    "fasting_glucose",
    "hba1c",
    "total_cholesterol",
    "ldl",
    "hdl",
    "triglycerides",
]


class ThresholdIn(BaseModel):
    clinic_id: uuid.UUID
    measure: Measure
    direction: Literal["above", "below"]
    value: float = Field(gt=0, lt=100000)
    unit: str = Field(default="", max_length=30)
    active: bool = True


class ThresholdOut(BaseModel):
    measure: str
    direction: str
    value: float
    unit: str
    active: bool


class MeasureOut(BaseModel):
    key: str
    label: str
    directions: list[str]
    unit: str | None  # fixed for vitals; lab limits say their own


class Thresholds(BaseModel):
    measures: list[MeasureOut]
    limits: list[ThresholdOut]


class ReviewItem(BaseModel):
    appointment_id: uuid.UUID  # the latest visit, to open the trends from
    patient_name: str
    clinic_name: str
    measure: str
    reading: str
    at: datetime
    note: str
