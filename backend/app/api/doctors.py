import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core import mail
from app.core.config import get_settings
from app.core.errors import AppError, forbidden
from app.core.permissions import Perm
from app.core.storage import get_storage
from app.db.session import get_db
from app.modules.doctors import service
from app.modules.doctors.schemas import (
    ClinicConfig,
    DocKind,
    DoctorAdminOut,
    DoctorCreate,
    DoctorCreated,
    DoctorOut,
    DoctorUpdate,
    DocumentOut,
    SpecializationLink,
    VerificationIn,
)
from app.modules.identity.models import User

router = APIRouter(tags=["doctors"])
SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}


def _tenant_admin(perm: Perm):
    def dep(p: Principal = Depends(require_perm(perm))) -> Principal:
        if not p.is_tenant_wide(perm):
            raise forbidden()
        return p

    return dep


def _need_tenant(p: Principal) -> uuid.UUID:
    if p.tenant_id is None:
        raise forbidden("A tenant context is required")
    return p.tenant_id


@router.post("/doctors", response_model=DoctorCreated, status_code=201)
def create_doctor(
    data: DoctorCreate,
    background: BackgroundTasks,
    p: Principal = Depends(_tenant_admin(Perm.DOCTOR_MANAGE)),
    db: Session = Depends(get_db),
):
    doctor, token = service.create_doctor(db, _need_tenant(p), data, p.user)
    user = db.get(User, doctor.user_id)
    assert user is not None
    background.add_task(mail.invite, user.email, token)
    out = service.render(db, p, doctor)
    dev = get_settings().environment == "development"
    return DoctorCreated(**out.model_dump(), activation_token=token if dev else None)


@router.get("/doctors", response_model=list[DoctorOut])
def list_doctors(
    specialization_id: uuid.UUID | None = None,
    clinic_id: uuid.UUID | None = None,
    q: str | None = None,
    verified: bool | None = None,
    p: Principal = Depends(require_perm(Perm.DOCTOR_READ)),
    db: Session = Depends(get_db),
):
    _need_tenant(p)
    docs = service.list_doctors(
        db, p, specialization_id=specialization_id, clinic_id=clinic_id, q=q, verified=verified
    )
    return [service.render(db, p, d) for d in docs]


@router.get("/doctors/{doctor_id}", response_model=DoctorAdminOut | DoctorOut)
def get_doctor(
    doctor_id: uuid.UUID,
    p: Principal = Depends(require_perm(Perm.DOCTOR_READ)),
    db: Session = Depends(get_db),
):
    return service.render(db, p, service.require_view(db, p, doctor_id))


@router.patch("/doctors/{doctor_id}", response_model=DoctorAdminOut)
def update_doctor(
    doctor_id: uuid.UUID,
    data: DoctorUpdate,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    doctor = service.require_admin_or_self(db, p, doctor_id)
    return service.render(db, p, service.update_doctor(db, p, doctor, data))


@router.put("/doctors/{doctor_id}/specializations", response_model=DoctorAdminOut)
def set_specializations(
    doctor_id: uuid.UUID,
    links: list[SpecializationLink],
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    doctor = service.require_admin_or_self(db, p, doctor_id)
    service.set_specializations(db, p, doctor, links)
    return service.render(db, p, doctor)


@router.put("/doctors/{doctor_id}/clinics/{clinic_id}", response_model=DoctorAdminOut)
def set_clinic(
    doctor_id: uuid.UUID,
    clinic_id: uuid.UUID,
    cfg: ClinicConfig,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Create or update the doctor's association, fee and appointment settings for a clinic."""
    doctor = service.require_admin(db, p, doctor_id)
    service.upsert_clinic(db, p, doctor, clinic_id, cfg)
    return service.render(db, p, doctor)


@router.post("/doctors/{doctor_id}/verification", response_model=DoctorAdminOut)
def verify(
    doctor_id: uuid.UUID,
    data: VerificationIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    doctor = service.require_admin(db, p, doctor_id)
    service.set_verification(db, p, doctor, data.status, data.notes)
    return service.render(db, p, doctor)


@router.post("/doctors/{doctor_id}/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    doctor_id: uuid.UUID,
    kind: DocKind = Form(...),
    file: UploadFile = File(...),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    doctor = service.require_admin_or_self(db, p, doctor_id)
    data = await file.read(get_settings().max_upload_bytes + 1)
    return service.add_document(db, p, doctor, kind, file.filename, file.content_type, data)


@router.get("/doctors/{doctor_id}/documents/{doc_id}")
def download_document(
    doctor_id: uuid.UUID,
    doc_id: uuid.UUID,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    doctor = service.require_admin_or_self(db, p, doctor_id)
    doc = service.get_document(db, doctor, doc_id)
    safe = doc.filename.replace('"', "")
    return Response(
        get_storage().get(doc.storage_key),
        media_type=doc.content_type,
        headers={**SECURITY_HEADERS, "Content-Disposition": f'attachment; filename="{safe}"'},
    )


@router.delete("/doctors/{doctor_id}/documents/{doc_id}", status_code=204)
def delete_document(
    doctor_id: uuid.UUID,
    doc_id: uuid.UUID,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> None:
    service.delete_document(db, p, service.require_admin_or_self(db, p, doctor_id), doc_id)


@router.put("/doctors/{doctor_id}/photo", status_code=204)
async def upload_photo(
    doctor_id: uuid.UUID,
    file: UploadFile = File(...),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> None:
    doctor = service.require_admin_or_self(db, p, doctor_id)
    data = await file.read(get_settings().max_upload_bytes + 1)
    service.add_document(db, p, doctor, "photo", file.filename, file.content_type, data)


@router.get("/doctors/{doctor_id}/photo")
def get_photo(
    doctor_id: uuid.UUID,
    p: Principal = Depends(require_perm(Perm.DOCTOR_READ)),
    db: Session = Depends(get_db),
):
    doctor = service.require_view(db, p, doctor_id)
    data, ctype = service.read_photo(db, doctor)
    return Response(data, media_type=ctype, headers=SECURITY_HEADERS)


# ---- a doctor's own profile ----


@router.get("/me/doctor-profile", response_model=DoctorAdminOut)
def my_profile(p: Principal = Depends(require_perm(Perm.DOCTOR_SELF)), db: Session = Depends(get_db)):
    return service.render(db, p, service.doctor_for_user(db, p.user))


@router.post("/me/doctor-profile/submit-verification", response_model=DoctorAdminOut)
def submit_verification(
    p: Principal = Depends(require_perm(Perm.DOCTOR_SELF)), db: Session = Depends(get_db)
):
    doctor = service.doctor_for_user(db, p.user)
    service.submit_for_verification(db, p, doctor)
    return service.render(db, p, doctor)


__all__ = ["router", "AppError"]
