import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshIn(BaseModel):
    refresh_token: str | None = None  # browsers use the httpOnly cookie instead


class EmailIn(BaseModel):
    email: EmailStr


class SetPasswordIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=10, max_length=256)


class OneTimeTokenOut(BaseModel):
    message: str
    token: str | None = None  # development only


class MembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    clinic_id: uuid.UUID | None
    role: str


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    tenant_id: uuid.UUID | None
    tenant_status: str | None
    roles: list[MembershipOut]
    permissions: list[str]


class MembershipIn(BaseModel):
    role: Literal["clinic_admin", "doctor", "receptionist"]
    clinic_ids: list[uuid.UUID] = []


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: Literal["clinic_admin", "doctor", "receptionist"]
    clinic_ids: list[uuid.UUID] = []


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    designation: str | None = Field(default=None, max_length=100)


class UserStatusIn(BaseModel):
    status: Literal["active", "suspended", "inactive"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    email: str
    full_name: str
    status: str
    tenant_id: uuid.UUID | None
    phone: str | None = None
    designation: str | None = None
    last_login_at: datetime | None
    memberships: list[MembershipOut] = []


class UserCreated(UserOut):
    activation_token: str | None = None  # development only


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    created_at: datetime
    tenant_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    details: dict
