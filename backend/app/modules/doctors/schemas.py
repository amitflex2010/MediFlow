import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

ConsultationType = Literal["in_person", "teleconsultation"]
DocKind = Literal["registration_certificate", "degree", "id_proof", "other"]
VerificationStatus = Literal["pending", "verified", "rejected"]


class SpecializationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    parent_id: uuid.UUID | None = None


class SpecializationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    status: Literal["active", "inactive"] | None = None


class SpecializationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    tenant_id: uuid.UUID | None
    status: str


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    status: Literal["active", "inactive"] | None = None


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    clinic_id: uuid.UUID
    name: str
    status: str


class Qualification(BaseModel):
    degree: str = Field(min_length=1, max_length=120)
    institution: str | None = Field(default=None, max_length=200)
    year: int | None = Field(default=None, ge=1940, le=2100)


class Registration(BaseModel):
    council: str = Field(min_length=2, max_length=150)
    number: str = Field(min_length=2, max_length=60)
    year: int | None = Field(default=None, ge=1940, le=2100)


class SpecializationLink(BaseModel):
    specialization_id: uuid.UUID
    is_primary: bool = False


class ClinicConfig(BaseModel):
    """Doctor settings at one clinic (fee, types, appointment rules)."""

    status: Literal["active", "inactive"] = "active"
    department_id: uuid.UUID | None = None
    consultation_fee: Decimal = Field(default=Decimal("0"), ge=0, le=1_000_000, decimal_places=2)
    follow_up_fee: Decimal = Field(default=Decimal("0"), ge=0, le=1_000_000, decimal_places=2)
    follow_up_days: int = Field(default=7, ge=0, le=365)
    consultation_types: list[ConsultationType] = ["in_person"]
    slot_duration_minutes: int = Field(default=15, ge=5, le=240)
    requires_approval: bool = False

    @field_validator("consultation_types")
    @classmethod
    def _types(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("at least one consultation type is required")
        return list(dict.fromkeys(v))


class ClinicAssignment(ClinicConfig):
    clinic_id: uuid.UUID


class DoctorCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    qualifications: list[Qualification] = []
    experience_years: int | None = Field(default=None, ge=0, le=70)
    bio: str | None = Field(default=None, max_length=2000)
    registration: Registration | None = None
    specializations: list[SpecializationLink] = []
    clinics: list[ClinicAssignment] = Field(min_length=1)


class DoctorUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    qualifications: list[Qualification] | None = None
    experience_years: int | None = Field(default=None, ge=0, le=70)
    bio: str | None = Field(default=None, max_length=2000)
    registration: Registration | None = None


class VerificationIn(BaseModel):
    status: VerificationStatus
    notes: str | None = Field(default=None, max_length=1000)


class ClinicAssociationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    clinic_id: uuid.UUID
    status: str
    department_id: uuid.UUID | None
    consultation_fee: Decimal
    follow_up_fee: Decimal
    follow_up_days: int
    currency: str
    consultation_types: list[Any]
    slot_duration_minutes: int
    requires_approval: bool


class SpecializationBrief(BaseModel):
    id: uuid.UUID
    name: str
    is_primary: bool


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime


class DoctorOut(BaseModel):
    """Public/professional view: safe for any staff who may see the doctor."""

    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    qualifications: list[Any]
    experience_years: int | None
    bio: str | None
    verified: bool
    has_photo: bool
    specializations: list[SpecializationBrief]
    clinics: list[ClinicAssociationOut]


class DoctorAdminOut(DoctorOut):
    """Adds credentials and account details; only admins and the doctor themselves."""

    email: str
    phone: str | None
    user_status: str
    registration: dict[str, Any] | None
    verification_status: str
    verification_notes: str | None
    verified_at: datetime | None
    documents: list[DocumentOut]


class DoctorCreated(DoctorAdminOut):
    activation_token: str | None = None  # development only
