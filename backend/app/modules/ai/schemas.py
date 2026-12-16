"""Shapes the model must answer in, and the API's own.

The model-facing classes have no defaults on purpose: structured output needs every field required.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.labs.schemas import ResultIn

Kind = Literal["summary", "note_draft", "lab_extraction"]

Heading = Literal["Consultations", "Medicines", "Allergies", "Conditions", "Test results", "Other"]


# ---------------- what the model returns ----------------


class SummaryPoint(BaseModel):
    heading: Heading
    text: str
    sources: list[str]  # record references such as "R3"


class SummaryAnswer(BaseModel):
    points: list[SummaryPoint]
    missing_or_conflicting: list[str]


class NoteAnswer(BaseModel):
    chief_complaint: str | None
    symptoms: str | None
    symptom_duration: str | None
    history: str | None
    examination: str | None
    assessment: str | None
    plan: str | None
    notes: str | None


class ExtractedValue(BaseModel):
    name: str
    value: str
    unit: str | None
    ref_low: float | None
    ref_high: float | None
    ref_text: str | None
    uncertain: bool
    why_uncertain: str | None


class ExtractionAnswer(BaseModel):
    report_date: str | None
    values: list[ExtractedValue]
    unreadable: list[str]


# ---------------- API ----------------


class Status(BaseModel):
    available: bool  # an AI service is configured
    clinic_enabled: bool
    patient_consented: bool


class ClinicSettingIn(BaseModel):
    clinic_id: uuid.UUID
    enabled: bool | None = None  # left out: unchanged
    agents_enabled: bool | None = None


class ClinicSettingOut(BaseModel):
    clinic_id: uuid.UUID
    enabled: bool
    available: bool
    agents_enabled: bool


class ConsentChoice(BaseModel):
    clinic_id: uuid.UUID
    clinic_name: str
    granted: bool
    ai_offered: bool  # the clinic uses AI assistance
    agents_granted: bool
    agents_offered: bool


class ConsentIn(BaseModel):
    granted: bool | None = None  # left out: unchanged
    agents: bool | None = None


class NoteIn(BaseModel):
    notes: str = Field(min_length=10, max_length=5000)


class OutputOut(BaseModel):
    id: uuid.UUID
    kind: Kind
    status: str
    model: str
    created_at: datetime
    content: dict[str, Any] | None
    input_note: str | None


class ChosenLine(ResultIn):
    index: int = Field(ge=0)  # which extracted line this is
    verified: bool = False  # the doctor compared it with the report


class NoteFields(BaseModel):
    chief_complaint: str | None = Field(default=None, max_length=2000)
    symptoms: str | None = Field(default=None, max_length=5000)
    symptom_duration: str | None = Field(default=None, max_length=100)
    history: str | None = Field(default=None, max_length=5000)
    examination: str | None = Field(default=None, max_length=5000)
    assessment: str | None = Field(default=None, max_length=5000)
    plan: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=5000)


class AcceptIn(BaseModel):
    version: int | None = Field(default=None, ge=1)  # note drafts: the consultation version being edited
    fields: NoteFields | None = None
    results: list[ChosenLine] | None = Field(default=None, max_length=80)


Topic = Literal["appointment", "prescription", "report", "bill", "medical", "urgent", "other"]


class TopicAnswer(BaseModel):
    """What the model returns for a patient's question: topics only, never words to show."""

    topics: list[Topic]


class AssistantStatus(BaseModel):
    typed_questions: bool
    reason: str | None


class AssistantIn(BaseModel):
    question: str | None = Field(default=None, min_length=2, max_length=500)
    topic: Topic | None = None

    @model_validator(mode="after")
    def one_of(self):
        if (self.question is None) == (self.topic is None):
            raise ValueError("Send either a question or a topic")
        return self


class AssistantReply(BaseModel):
    topic: Topic
    text: str
    items: list[str] = []
    link: str | None = None


class AssistantOut(BaseModel):
    for_name: str
    replies: list[AssistantReply]
