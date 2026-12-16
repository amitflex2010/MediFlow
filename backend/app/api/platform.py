import uuid

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_perm
from app.core import mail
from app.core.config import get_settings
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.tenants import service
from app.modules.tenants.models import Tenant
from app.modules.tenants.schemas import (
    ClinicCreate,
    ClinicOut,
    ClinicUpdate,
    StatusUpdate,
    TenantCreate,
    TenantCreated,
    TenantOut,
    TenantUpdate,
)

router = APIRouter(prefix="/platform", tags=["platform"])
admin = Depends(require_perm(Perm.TENANT_MANAGE))


@router.post("/tenants", response_model=TenantCreated, status_code=201)
def create_tenant(
    data: TenantCreate,
    background: BackgroundTasks,
    p: Principal = admin,
    db: Session = Depends(get_db),
) -> TenantCreated:
    tenant, owner, raw = service.create_tenant(db, data, p.user)
    background.add_task(mail.invite, owner.email, raw)
    dev = get_settings().environment == "development"
    return TenantCreated(
        **TenantOut.model_validate(tenant).model_dump(),
        owner_user_id=owner.id,
        activation_token=raw if dev else None,
    )


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(_: Principal = admin, db: Session = Depends(get_db)) -> list[Tenant]:
    return list(db.scalars(select(Tenant).order_by(Tenant.name)))


@router.get("/tenants/{tenant_id}", response_model=TenantOut)
def get_tenant(tenant_id: uuid.UUID, _: Principal = admin, db: Session = Depends(get_db)):
    return service.get_tenant(db, tenant_id)


@router.patch("/tenants/{tenant_id}", response_model=TenantOut)
def update_tenant(
    tenant_id: uuid.UUID, data: TenantUpdate, p: Principal = admin, db: Session = Depends(get_db)
):
    return service.update_tenant(db, tenant_id, data, p.user)


@router.patch("/tenants/{tenant_id}/status", response_model=TenantOut)
def set_status(tenant_id: uuid.UUID, data: StatusUpdate, p: Principal = admin, db: Session = Depends(get_db)):
    return service.set_tenant_status(db, tenant_id, data.status, p.user)


@router.post("/tenants/{tenant_id}/clinics", response_model=ClinicOut, status_code=201)
def create_clinic(
    tenant_id: uuid.UUID, data: ClinicCreate, p: Principal = admin, db: Session = Depends(get_db)
):
    return service.create_clinic(db, tenant_id, data, p.user)


@router.get("/tenants/{tenant_id}/clinics", response_model=list[ClinicOut])
def list_clinics(tenant_id: uuid.UUID, _: Principal = admin, db: Session = Depends(get_db)):
    service.get_tenant(db, tenant_id)
    return service.list_clinics(db, tenant_id)


@router.patch("/tenants/{tenant_id}/clinics/{clinic_id}", response_model=ClinicOut)
def update_clinic(
    tenant_id: uuid.UUID,
    clinic_id: uuid.UUID,
    data: ClinicUpdate,
    p: Principal = admin,
    db: Session = Depends(get_db),
):
    return service.update_clinic(db, tenant_id, clinic_id, data, p.user)
