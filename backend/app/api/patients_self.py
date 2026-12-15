import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_perm
from app.core.config import get_settings
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.patients import service
from app.modules.patients.schemas import (
    ClinicDirectoryEntry,
    DependentCreate,
    OtpConfirmIn,
    OtpOut,
    OtpRequestIn,
    PatientOut,
    PatientUpdate,
    RegistrationOut,
    SelfClinicRegistrationIn,
)

router = APIRouter(tags=["patient-portal"])
me = Depends(require_perm(Perm.PATIENT_SELF))


@router.get("/me/patients", response_model=list[PatientOut])
def my_profiles(p: Principal = me, db: Session = Depends(get_db)):
    return [service.owner_out(x) for x in service.list_own(db, p.user)]


@router.post("/me/patients", response_model=PatientOut, status_code=201)
def add_family_member(data: DependentCreate, p: Principal = me, db: Session = Depends(get_db)):
    return service.owner_out(service.add_dependent(db, p.user, data))


@router.get("/me/patients/{patient_id}", response_model=PatientOut)
def my_profile(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.owner_out(service.get_own(db, p.user, patient_id))


@router.patch("/me/patients/{patient_id}", response_model=PatientOut)
def update_profile(
    patient_id: uuid.UUID, data: PatientUpdate, p: Principal = me, db: Session = Depends(get_db)
):
    return service.owner_out(service.update_own(db, p.user, patient_id, data))


@router.post("/me/patients/{patient_id}/verify/request", response_model=OtpOut)
def request_verification(
    patient_id: uuid.UUID, data: OtpRequestIn, p: Principal = me, db: Session = Depends(get_db)
):
    code = service.request_otp(db, p.user, patient_id, data.channel)
    dev = get_settings().environment == "development"
    return OtpOut(message="A verification code has been sent.", dev_code=code if dev else None)


@router.post("/me/patients/{patient_id}/verify/confirm", response_model=PatientOut)
def confirm_verification(
    patient_id: uuid.UUID, data: OtpConfirmIn, p: Principal = me, db: Session = Depends(get_db)
):
    return service.owner_out(service.confirm_otp(db, p.user, patient_id, data.channel, data.code))


@router.get("/clinic-directory", response_model=list[ClinicDirectoryEntry])
def clinic_directory(_: Principal = me, db: Session = Depends(get_db)):
    """Minimal public details (name, city) so patients can choose where to register."""
    return [ClinicDirectoryEntry(id=c.id, name=c.name, city=city) for c, city in service.clinic_directory(db)]


@router.get("/me/patients/{patient_id}/clinics", response_model=list[ClinicDirectoryEntry])
def my_clinics(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    """Clinics this profile is registered at."""
    rows = service.own_clinics(db, p.user, patient_id)
    return [ClinicDirectoryEntry(id=c.id, name=c.name, city=city) for c, city in rows]


@router.post("/me/patients/{patient_id}/clinic-registrations", response_model=RegistrationOut)
def register_at_clinic(
    patient_id: uuid.UUID,
    data: SelfClinicRegistrationIn,
    response: Response,
    p: Principal = me,
    db: Session = Depends(get_db),
):
    reg, created = service.self_register_at_clinic(
        db, p.user, patient_id, data.clinic_id, data.registration_data
    )
    response.status_code = 201 if created else 200
    return reg
