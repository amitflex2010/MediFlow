import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.appointments import doctor
from app.modules.appointments.schemas import Status
from app.modules.records import service
from app.modules.records.schemas import ChartOut, ConsentIn, ConsentOut, DoctorDashboard

router = APIRouter(tags=["records"])
me = Depends(require_perm(Perm.PATIENT_SELF))


@router.get("/doctor/dashboard", response_model=DoctorDashboard)
def doctor_dashboard(
    clinic_id: uuid.UUID | None = None,
    day: date | None = None,
    status: list[Status] | None = Query(default=None),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return doctor.dashboard(db, p, clinic_id, day, list(status) if status else None)


@router.get("/appointments/{appointment_id}/chart", response_model=ChartOut)
def chart_for_appointment(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.open_for_appointment(db, p, appointment_id)


@router.get("/patients/{patient_id}/chart", response_model=ChartOut)
def chart_for_patient(
    patient_id: uuid.UUID,
    clinic_id: uuid.UUID,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.open_for_patient(db, p, patient_id, clinic_id)


@router.get("/me/patients/{patient_id}/consents", response_model=list[ConsentOut])
def list_consents(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.list_consents(db, p.user, patient_id)


@router.post("/me/patients/{patient_id}/consents", response_model=ConsentOut, status_code=201)
def grant_consent(patient_id: uuid.UUID, data: ConsentIn, p: Principal = me, db: Session = Depends(get_db)):
    return service.grant_consent(db, p.user, patient_id, data)


@router.delete("/me/patients/{patient_id}/consents/{consent_id}", response_model=ConsentOut)
def revoke_consent(
    patient_id: uuid.UUID, consent_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)
):
    return service.revoke_consent(db, p.user, patient_id, consent_id)
