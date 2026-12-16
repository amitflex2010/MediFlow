import re
import uuid
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class TenantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9]([a-z0-9-]{1,78}[a-z0-9])$")
    owner_email: EmailStr
    owner_name: str = Field(min_length=2, max_length=200)
    config: dict[str, Any] = {}


class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    config: dict[str, Any] | None = None


class StatusUpdate(BaseModel):
    status: Literal["active", "suspended", "inactive"]


class TenantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    slug: str
    status: str
    config: dict[str, Any]
    created_at: datetime


class TenantCreated(TenantOut):
    owner_user_id: uuid.UUID
    activation_token: str | None = None  # returned only in development (no email provider yet)


class Period(BaseModel):
    open: str
    close: str

    @field_validator("open", "close")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("must be HH:MM (24h)")
        return v


class Address(BaseModel):
    line1: str | None = None
    line2: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    country: str | None = None


class ClinicBase(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    address: Address = Address()
    timezone: str = "Asia/Kolkata"
    operating_hours: dict[str, list[Period]] = {}
    settings: dict[str, Any] = {}

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError("unknown time zone") from e
        return v

    @field_validator("operating_hours")
    @classmethod
    def _hours(cls, v: dict[str, list[Period]]) -> dict[str, list[Period]]:
        for day, periods in v.items():
            if day not in DAYS:
                raise ValueError(f"unknown day '{day}'")
            for p in periods:
                if p.open >= p.close:
                    raise ValueError(f"{day}: open must be before close")
            ordered = sorted(periods, key=lambda p: p.open)
            if any(b.open < a.close for a, b in zip(ordered, ordered[1:], strict=False)):
                raise ValueError(f"{day}: periods must not overlap")
        return v


class ClinicCreate(ClinicBase):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{2,40}$")


class ClinicUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = None
    email: EmailStr | None = None
    address: Address | None = None
    timezone: str | None = None
    operating_hours: dict[str, list[Period]] | None = None
    settings: dict[str, Any] | None = None
    status: Literal["active", "inactive"] | None = None

    _tz = field_validator("timezone")(ClinicBase._tz.__func__)  # type: ignore[attr-defined]
    _hours = field_validator("operating_hours")(ClinicBase._hours.__func__)  # type: ignore[attr-defined]


class ClinicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    code: str
    status: str
    phone: str | None
    email: str | None
    address: dict[str, Any]
    timezone: str
    operating_hours: dict[str, Any]
    settings: dict[str, Any]
