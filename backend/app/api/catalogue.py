import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.errors import forbidden, not_found
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.doctors import service
from app.modules.doctors.schemas import (
    DepartmentCreate,
    DepartmentOut,
    DepartmentUpdate,
    SpecializationCreate,
    SpecializationOut,
    SpecializationUpdate,
)
from app.modules.tenants.service import get_clinic

router = APIRouter(tags=["catalogue"])


@router.get("/specializations", response_model=list[SpecializationOut])
def list_specializations(
    q: str | None = None, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    """Platform catalogue plus the tenant's own entries."""
    if not (p.can(Perm.DOCTOR_READ) or p.can(Perm.TENANT_MANAGE)):
        raise forbidden()
    return service.list_specializations(db, p.tenant_id, q)


@router.post("/specializations", response_model=SpecializationOut, status_code=201)
def create_specialization(
    data: SpecializationCreate,
    p: Principal = Depends(require_perm(Perm.DOCTOR_MANAGE)),
    db: Session = Depends(get_db),
):
    if not p.is_tenant_wide(Perm.DOCTOR_MANAGE):
        raise forbidden()
    return service.create_specialization(db, p.tenant_id, data, p.user)


@router.patch("/specializations/{spec_id}", response_model=SpecializationOut)
def update_specialization(
    spec_id: uuid.UUID,
    data: SpecializationUpdate,
    p: Principal = Depends(require_perm(Perm.DOCTOR_MANAGE)),
    db: Session = Depends(get_db),
):
    if not p.is_tenant_wide(Perm.DOCTOR_MANAGE):
        raise forbidden()
    return service.update_specialization(db, p.tenant_id, spec_id, data, p.user)


@router.post("/platform/specializations", response_model=SpecializationOut, status_code=201)
def create_global(
    data: SpecializationCreate,
    p: Principal = Depends(require_perm(Perm.SPECIALIZATION_GLOBAL)),
    db: Session = Depends(get_db),
):
    return service.create_specialization(db, None, data, p.user)


@router.patch("/platform/specializations/{spec_id}", response_model=SpecializationOut)
def update_global(
    spec_id: uuid.UUID,
    data: SpecializationUpdate,
    p: Principal = Depends(require_perm(Perm.SPECIALIZATION_GLOBAL)),
    db: Session = Depends(get_db),
):
    return service.update_specialization(db, None, spec_id, data, p.user)


def _clinic(p: Principal, clinic_id: uuid.UUID, perm: Perm, db: Session):
    if p.tenant_id is None or not p.can(perm):
        raise forbidden()
    clinic = get_clinic(db, p.tenant_id, clinic_id)
    if not p.can(perm, clinic_id):
        raise not_found("Clinic")
    return clinic


@router.get("/clinics/{clinic_id}/departments", response_model=list[DepartmentOut])
def list_departments(
    clinic_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.list_departments(db, _clinic(p, clinic_id, Perm.CLINIC_READ, db))


@router.post("/clinics/{clinic_id}/departments", response_model=DepartmentOut, status_code=201)
def create_department(
    clinic_id: uuid.UUID,
    data: DepartmentCreate,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.create_department(db, _clinic(p, clinic_id, Perm.CLINIC_MANAGE, db), data, p.user)


@router.patch("/clinics/{clinic_id}/departments/{dept_id}", response_model=DepartmentOut)
def update_department(
    clinic_id: uuid.UUID,
    dept_id: uuid.UUID,
    data: DepartmentUpdate,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    clinic = _clinic(p, clinic_id, Perm.CLINIC_MANAGE, db)
    return service.update_department(db, clinic, dept_id, data, p.user)
