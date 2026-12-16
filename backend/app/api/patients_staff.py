import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core import mail
from app.core.config import get_settings
from app.core.errors import forbidden, not_found
from app.core.limits import check
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.audit import service as audit
from app.modules.patients import service
from app.modules.patients.schemas import (
    LookupIn,
    MaskedMatch,
    OtpConfirmIn,
    OtpOut,
    OtpRequestIn,
    PatientSearchHit,
    RegisterExistingIn,
    StaffPatientCreate,
    StaffPatientOut,
    StaffUpdate,
)
from app.modules.tenants.models import Clinic
from app.modules.tenants.service import get_clinic

router = APIRouter(prefix="/clinics/{clinic_id}/patients", tags=["clinic-patients"])


def _clinic_for(perm: Perm):
    """Resolves the clinic inside the caller's tenant and requires `perm` for that clinic.

    Unknown clinics, other tenants' clinics and clinics outside the caller's scope all
    answer 404, so nothing is revealed about their existence.
    """

    def dep(
        clinic_id: uuid.UUID,
        p: Principal = Depends(get_principal),
        db: Session = Depends(get_db),
    ) -> tuple[Principal, Clinic]:
        if p.tenant_id is None:
            raise forbidden("A tenant context is required")
        if not p.can(perm):
            raise forbidden()
        clinic = get_clinic(db, p.tenant_id, clinic_id)
        if not p.can(perm, clinic_id):
            raise not_found("Clinic")
        return p, clinic

    return dep


read = Depends(_clinic_for(Perm.PATIENT_READ))
write = Depends(_clinic_for(Perm.PATIENT_REGISTER))


@router.get("", response_model=list[PatientSearchHit])
def search(q: str, ctx=read, db: Session = Depends(get_db)):
    _, clinic = ctx
    return service.search(db, clinic.id, q)


@router.post("", response_model=StaffPatientOut, status_code=201)
def create_patient(data: StaffPatientCreate, ctx=write, db: Session = Depends(get_db)):
    p, clinic = ctx
    patient, reg = service.staff_create(db, clinic, p.user, data)
    return service.staff_out(patient, reg, p.can(Perm.CLINICAL_READ, clinic.id))


@router.post("/lookup", response_model=list[MaskedMatch])
def lookup(data: LookupIn, ctx=write, db: Session = Depends(get_db)):
    p, clinic = ctx
    return service.lookup_global(db, clinic, p.user, data)


@router.post("/register-existing", response_model=StaffPatientOut)
def register_existing(data: RegisterExistingIn, response: Response, ctx=write, db: Session = Depends(get_db)):
    p, clinic = ctx
    patient, reg, created = service.register_existing(
        db, clinic, p.user, data.patient_id, data.registration_data
    )
    response.status_code = 201 if created else 200
    return service.staff_out(patient, reg, p.can(Perm.CLINICAL_READ, clinic.id))


@router.get("/{patient_id}", response_model=StaffPatientOut)
def get_patient(patient_id: uuid.UUID, ctx=read, db: Session = Depends(get_db)):
    p, clinic = ctx
    patient, reg = service.get_registered(db, clinic, patient_id)
    audit.record(
        db,
        action="patient.view",
        resource_type="patient",
        resource_id=patient.id,
        actor_user_id=p.user.id,
        tenant_id=clinic.tenant_id,
        details={"clinic_id": str(clinic.id)},
    )
    db.commit()
    return service.staff_out(patient, reg, p.can(Perm.CLINICAL_READ, clinic.id))


@router.patch("/{patient_id}", response_model=StaffPatientOut)
def update_patient(patient_id: uuid.UUID, data: StaffUpdate, ctx=write, db: Session = Depends(get_db)):
    p, clinic = ctx
    patient, reg = service.staff_update(db, clinic, p.user, patient_id, data)
    return service.staff_out(patient, reg, p.can(Perm.CLINICAL_READ, clinic.id))


@router.post("/{patient_id}/invite", response_model=StaffPatientOut)
def invite_to_login(
    patient_id: uuid.UUID, background: BackgroundTasks, ctx=write, db: Session = Depends(get_db)
):
    """Emails the patient a link to choose a password and see their own records."""
    p, clinic = ctx
    service.get_registered(db, clinic, patient_id)  # another clinic's requests must not use up the limit
    check(db, "patient-invite", str(patient_id), 3, 3600)  # before the old link is cancelled
    patient, reg, token = service.invite_to_login(db, clinic, p.user, patient_id)
    background.add_task(mail.invite, str(patient.email), token)  # required by the invite
    return service.staff_out(patient, reg, p.can(Perm.CLINICAL_READ, clinic.id))


@router.post("/{patient_id}/verify/request", response_model=OtpOut)
def request_verification(patient_id: uuid.UUID, data: OtpRequestIn, ctx=write, db: Session = Depends(get_db)):
    """Sends a code to the patient's own phone or email; the patient reads it out at the desk."""
    p, clinic = ctx
    code = service.staff_request_otp(db, clinic, patient_id, data.channel)
    audit.record(
        db,
        action="patient.verification_requested",
        resource_type="patient",
        resource_id=patient_id,
        actor_user_id=p.user.id,
        tenant_id=clinic.tenant_id,
        details={"clinic_id": str(clinic.id), "channel": data.channel},
    )
    db.commit()
    dev = get_settings().environment == "development"
    return OtpOut(message="A verification code has been sent to the patient.", dev_code=code if dev else None)


@router.post("/{patient_id}/verify/confirm", response_model=StaffPatientOut)
def confirm_verification(patient_id: uuid.UUID, data: OtpConfirmIn, ctx=write, db: Session = Depends(get_db)):
    p, clinic = ctx
    patient, reg = service.staff_confirm_otp(db, clinic, p.user, patient_id, data.channel, data.code)
    return service.staff_out(patient, reg, p.can(Perm.CLINICAL_READ, clinic.id))
