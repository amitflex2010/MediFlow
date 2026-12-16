import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.permissions import Role
from app.core.security import new_opaque_token
from app.modules.audit import service as audit
from app.modules.identity.models import Membership, OneTimeToken, User
from app.modules.tenants.models import Clinic, Tenant
from app.modules.tenants.schemas import ClinicCreate, ClinicUpdate, TenantCreate, TenantUpdate


def create_tenant(db: Session, data: TenantCreate, actor: User) -> tuple[Tenant, User, str]:
    email = data.owner_email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise AppError(409, "email_in_use", "A user with this email already exists")
    if db.scalar(select(Tenant.id).where(Tenant.slug == data.slug)):
        raise AppError(409, "slug_in_use", "This slug is already taken")
    tenant = Tenant(name=data.name, slug=data.slug, config=data.config)
    db.add(tenant)
    db.flush()
    owner = User(tenant_id=tenant.id, email=email, full_name=data.owner_name, status="pending")
    db.add(owner)
    db.flush()
    db.add(Membership(user_id=owner.id, clinic_id=None, role=Role.CLINIC_ADMIN))
    raw, hashed = new_opaque_token()
    expires = datetime.now(UTC) + timedelta(hours=get_settings().one_time_token_hours)
    db.add(OneTimeToken(user_id=owner.id, purpose="activation", token_hash=hashed, expires_at=expires))
    audit.record(
        db,
        action="tenant.create",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_user_id=actor.id,
        tenant_id=tenant.id,
        details={"slug": tenant.slug, "owner_user_id": str(owner.id)},
    )
    db.commit()
    return tenant, owner, raw


def get_tenant(db: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise not_found("Tenant")
    return tenant


def update_tenant(db: Session, tenant_id: uuid.UUID, data: TenantUpdate, actor: User) -> Tenant:
    tenant = get_tenant(db, tenant_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    for k, v in changes.items():
        setattr(tenant, k, v)
    audit.record(
        db,
        action="tenant.update",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_user_id=actor.id,
        tenant_id=tenant.id,
        details={"fields": sorted(changes)},
    )
    db.commit()
    return tenant


def set_tenant_status(db: Session, tenant_id: uuid.UUID, status: str, actor: User) -> Tenant:
    tenant = get_tenant(db, tenant_id)
    old, tenant.status = tenant.status, status
    audit.record(
        db,
        action="tenant.status_change",
        resource_type="tenant",
        resource_id=tenant.id,
        actor_user_id=actor.id,
        tenant_id=tenant.id,
        details={"from": old, "to": status},
    )
    db.commit()
    return tenant


# ---- clinics: every query is filtered by tenant_id ----


def create_clinic(db: Session, tenant_id: uuid.UUID, data: ClinicCreate, actor: User) -> Clinic:
    get_tenant(db, tenant_id)
    clinic = Clinic(
        tenant_id=tenant_id,
        code=data.code.upper(),
        **data.model_dump(exclude={"code"}, mode="json"),
    )
    db.add(clinic)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise AppError(409, "clinic_code_in_use", "Clinic code already used in this tenant") from e
    audit.record(
        db,
        action="clinic.create",
        resource_type="clinic",
        resource_id=clinic.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"code": clinic.code},
    )
    db.commit()
    return clinic


def get_clinic(db: Session, tenant_id: uuid.UUID, clinic_id: uuid.UUID) -> Clinic:
    clinic = db.scalar(select(Clinic).where(Clinic.id == clinic_id, Clinic.tenant_id == tenant_id))
    if clinic is None:
        raise not_found("Clinic")  # same answer whether it exists in another tenant or not
    return clinic


def list_clinics(db: Session, tenant_id: uuid.UUID, only_ids: set[uuid.UUID] | None = None) -> list[Clinic]:
    q = select(Clinic).where(Clinic.tenant_id == tenant_id).order_by(Clinic.name)
    if only_ids is not None:
        q = q.where(Clinic.id.in_(only_ids))
    return list(db.scalars(q))


def update_clinic(
    db: Session, tenant_id: uuid.UUID, clinic_id: uuid.UUID, data: ClinicUpdate, actor: User
) -> Clinic:
    clinic = get_clinic(db, tenant_id, clinic_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True, mode="json")
    for k in ("phone", "email"):  # these may be cleared: an explicit null means "none"
        if k in data.model_fields_set and getattr(data, k) is None:
            changes[k] = None
    for k, v in changes.items():
        setattr(clinic, k, v)
    audit.record(
        db,
        action="clinic.update",
        resource_type="clinic",
        resource_id=clinic.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"fields": sorted(changes)},
    )
    db.commit()
    return clinic
