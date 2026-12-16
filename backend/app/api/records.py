import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.appointments import doctor
from app.modules.appointments.schemas import Status
from app.modules.records import access, dashboard, service, timeline, trends
from app.modules.records.schemas import (
    AccessEntry,
    ChartOut,
    ConsentIn,
    ConsentOut,
    DashboardOut,
    DoctorDashboard,
    RecordType,
    TimelineOut,
    TrendSeries,
)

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


def _filters(
    type: list[RecordType] | None = Query(default=None),
    clinic_id: uuid.UUID | None = None,
    doctor_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    offset: int = Query(default=0, ge=0),
) -> timeline.Filters:
    return timeline.Filters(list(type) if type else None, clinic_id, doctor_id, date_from, date_to, offset)


@router.get("/appointments/{appointment_id}/timeline", response_model=TimelineOut)
def doctor_timeline(
    appointment_id: uuid.UUID,
    f: timeline.Filters = Depends(_filters),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return timeline.for_doctor(db, p, appointment_id, f)


@router.get("/me/patients/{patient_id}/timeline", response_model=TimelineOut)
def my_timeline(
    patient_id: uuid.UUID,
    f: timeline.Filters = Depends(_filters),
    p: Principal = Depends(require_perm(Perm.PATIENT_SELF)),
    db: Session = Depends(get_db),
):
    return timeline.for_patient(db, p.user, patient_id, f)


@router.get("/me/patients/{patient_id}/access-history", response_model=list[AccessEntry])
def access_history(
    patient_id: uuid.UUID,
    p: Principal = Depends(require_perm(Perm.PATIENT_SELF)),
    db: Session = Depends(get_db),
):
    return access.history(db, p.user, patient_id)


@router.get("/me/patients/{patient_id}/health-trends", response_model=list[TrendSeries])
def health_trends(
    patient_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    p: Principal = Depends(require_perm(Perm.PATIENT_SELF)),
    db: Session = Depends(get_db),
):
    return trends.for_patient(db, p.user, patient_id, date_from, date_to)


@router.get("/me/patients/{patient_id}/dashboard", response_model=DashboardOut)
def patient_dashboard(
    patient_id: uuid.UUID,
    p: Principal = Depends(require_perm(Perm.PATIENT_SELF)),
    db: Session = Depends(get_db),
):
    return dashboard.for_patient(db, p.user, patient_id)
