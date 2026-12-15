import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_perm
from app.core.errors import forbidden, not_found
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.tenants import service
from app.modules.tenants.schemas import ClinicCreate, ClinicOut, ClinicUpdate

router = APIRouter(prefix="/clinics", tags=["clinics"])


def _tenant(p: Principal) -> uuid.UUID:
    if p.tenant_id is None:
        raise forbidden("A tenant context is required")
    return p.tenant_id


@router.get("", response_model=list[ClinicOut])
def list_clinics(p: Principal = Depends(require_perm(Perm.CLINIC_READ)), db: Session = Depends(get_db)):
    return service.list_clinics(db, _tenant(p), p.accessible_clinic_ids(Perm.CLINIC_READ))


@router.get("/{clinic_id}", response_model=ClinicOut)
def get_clinic(
    clinic_id: uuid.UUID,
    p: Principal = Depends(require_perm(Perm.CLINIC_READ)),
    db: Session = Depends(get_db),
):
    clinic = service.get_clinic(db, _tenant(p), clinic_id)
    if not p.can(Perm.CLINIC_READ, clinic_id):
        # Same answer as a clinic that does not exist.
        raise not_found("Clinic")
    return clinic


@router.post("", response_model=ClinicOut, status_code=201)
def create_clinic(
    data: ClinicCreate,
    p: Principal = Depends(require_perm(Perm.CLINIC_MANAGE)),
    db: Session = Depends(get_db),
):
    if not p.is_tenant_wide(Perm.CLINIC_MANAGE):
        raise forbidden()
    return service.create_clinic(db, _tenant(p), data, p.user)


@router.patch("/{clinic_id}", response_model=ClinicOut)
def update_clinic(
    clinic_id: uuid.UUID,
    data: ClinicUpdate,
    p: Principal = Depends(require_perm(Perm.CLINIC_MANAGE)),
    db: Session = Depends(get_db),
):
    service.get_clinic(db, _tenant(p), clinic_id)
    if not p.can(Perm.CLINIC_MANAGE, clinic_id):
        raise not_found("Clinic")
    return service.update_clinic(db, _tenant(p), clinic_id, data, p.user)
