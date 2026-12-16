import re
import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app import localtime

Gender = Literal["female", "male", "other", "undisclosed"]
Relationship = Literal["spouse", "child", "parent", "sibling", "other"]
BLOOD_GROUPS = {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}


def normalize_mobile(v: str) -> str:
    digits = re.sub(r"[\s\-()]", "", v)
    if re.fullmatch(r"\d{10}", digits):
        digits = "+91" + digits  # default country: India
    if not re.fullmatch(r"\+\d{10,15}", digits):
        raise ValueError("enter a valid mobile number (10 digits or +country code)")
    return digits


class Address(BaseModel):
    line1: str | None = None
    line2: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None


class EmergencyContact(BaseModel):
    name: str | None = None
    relationship: str | None = None
    mobile: str | None = None

    @field_validator("mobile")
    @classmethod
    def _m(cls, v: str | None) -> str | None:
        return normalize_mobile(v) if v else v


class HealthProfile(BaseModel):
    """Basic self-reported fields only; clinical data arrives in later sprints."""

    height_cm: float | None = Field(default=None, gt=30, lt=272)
    weight_kg: float | None = Field(default=None, gt=1, lt=700)
    known_allergies: str | None = Field(default=None, max_length=500)
    chronic_conditions: str | None = Field(default=None, max_length=500)


class PatientFields(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    date_of_birth: date
    gender: Gender
    mobile: str | None = None
    email: EmailStr | None = None
    address: Address = Address()
    emergency_contact: EmergencyContact = EmergencyContact()
    blood_group: str | None = None
    health_profile: HealthProfile = HealthProfile()

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str | None) -> str | None:
        return normalize_mobile(v) if v else v

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date) -> date:
        if v > localtime.today() or v.year < 1900:
            raise ValueError("date of birth is not valid")
        return v

    @field_validator("blood_group")
    @classmethod
    def _bg(cls, v: str | None) -> str | None:
        if v and v not in BLOOD_GROUPS:
            raise ValueError("unknown blood group")
        return v


class PatientRegister(PatientFields):
    """Self-registration: creates the account and the account holder's own profile."""

    password: str = Field(min_length=10, max_length=256)
    email: EmailStr  # type: ignore[assignment]
    mobile: str  # type: ignore[assignment]


class DependentCreate(PatientFields):
    relationship: Relationship
    confirm_distinct: bool = False


class PatientUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = None
    date_of_birth: date | None = None
    gender: Gender | None = None
    mobile: str | None = None
    email: EmailStr | None = None
    address: Address | None = None
    emergency_contact: EmergencyContact | None = None
    blood_group: str | None = None
    health_profile: HealthProfile | None = None

    _m = field_validator("mobile")(PatientFields._mobile.__func__)  # type: ignore[attr-defined]
    _d = field_validator("date_of_birth")(PatientFields._dob.__func__)  # type: ignore[attr-defined]
    _b = field_validator("blood_group")(PatientFields._bg.__func__)  # type: ignore[attr-defined]


class StaffUpdate(BaseModel):
    """Staff may only complete or correct contact details, never identity fields."""

    mobile: str | None = None
    email: EmailStr | None = None
    address: Address | None = None
    emergency_contact: EmergencyContact | None = None

    _m = field_validator("mobile")(PatientFields._mobile.__func__)  # type: ignore[attr-defined]


class StaffPatientCreate(PatientFields):
    confirm_distinct: bool = False
    registration_data: dict[str, Any] = {}


class LookupIn(BaseModel):
    patient_number: str | None = None
    mobile: str | None = None
    date_of_birth: date | None = None

    _m = field_validator("mobile")(PatientFields._mobile.__func__)  # type: ignore[attr-defined]


class RegisterExistingIn(BaseModel):
    patient_id: uuid.UUID
    registration_data: dict[str, Any] = {}


class SelfClinicRegistrationIn(BaseModel):
    clinic_id: uuid.UUID
    registration_data: dict[str, Any] = {}


class OtpRequestIn(BaseModel):
    channel: Literal["mobile", "email"]


class OtpConfirmIn(BaseModel):
    channel: Literal["mobile", "email"]
    code: str = Field(pattern=r"^\d{6}$")


class OtpOut(BaseModel):
    message: str
    dev_code: str | None = None  # development only


class PatientOut(BaseModel):
    """Owner's view of a profile."""

    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    patient_number: str
    relationship: str
    first_name: str
    last_name: str | None
    date_of_birth: date
    gender: str
    mobile: str | None
    email: str | None
    address: dict[str, Any]
    emergency_contact: dict[str, Any]
    blood_group: str | None
    health_profile: dict[str, Any]
    mobile_verified: bool = False
    email_verified: bool = False
    is_minor: bool = False
    profile_complete: bool = False
    records_open: bool = True


class StaffPatientOut(BaseModel):
    """Clinic staff view; health_profile is only populated for clinical roles."""

    id: uuid.UUID
    patient_number: str
    clinic_patient_number: str
    first_name: str
    last_name: str | None
    date_of_birth: date
    gender: str
    mobile: str | None
    email: str | None
    address: dict[str, Any]
    emergency_contact: dict[str, Any]
    mobile_verified: bool
    email_verified: bool
    login: Literal["none", "invited", "active"]
    is_minor: bool
    missing_fields: list[str] = []
    blood_group: str | None = None
    health_profile: dict[str, Any] | None = None


class PatientSearchHit(BaseModel):
    id: uuid.UUID
    patient_number: str
    clinic_patient_number: str
    name: str
    gender: str
    age: int
    mobile_masked: str | None


class MaskedMatch(BaseModel):
    """What a staff member learns about a patient not yet registered at their clinic."""

    patient_id: uuid.UUID
    patient_number: str
    name_masked: str
    birth_year: int
    mobile_masked: str | None


class RegistrationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    clinic_id: uuid.UUID
    patient_id: uuid.UUID
    clinic_patient_number: str
    source: str
    status: str
    created_at: datetime


class ClinicDirectoryEntry(BaseModel):
    id: uuid.UUID
    name: str
    city: str | None
