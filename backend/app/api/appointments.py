import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.appointments import service
from app.modules.appointments.schemas import (
    AppointmentDetail,
    AppointmentOut,
    BookIn,
    CancelIn,
    ConsultationType,
    DiscoverDoctor,
    Policy,
    RescheduleIn,
    Status,
    StatusIn,
)
from app.modules.scheduling.schemas import AvailabilityOut

router = APIRouter(tags=["appointments"])


@router.get("/discover/doctors", response_model=list[DiscoverDoctor])
def discover_doctors(
    q: str | None = Query(default=None, max_length=100),
    specialization_id: uuid.UUID | None = None,
    clinic_id: uuid.UUID | None = None,
    city: str | None = Query(default=None, max_length=100),
    _: Principal = Depends(require_perm(Perm.APPOINTMENT_SELF)),
    db: Session = Depends(get_db),
):
    return service.discover_doctors(
        db, q=q, specialization_id=specialization_id, clinic_id=clinic_id, city=city
    )


@router.get("/discover/doctors/{doctor_id}/availability", response_model=AvailabilityOut)
def discover_availability(
    doctor_id: uuid.UUID,
    clinic_id: uuid.UUID,
    from_date: date,
    to_date: date | None = None,
    consultation_type: ConsultationType = "in_person",
    _: Principal = Depends(require_perm(Perm.APPOINTMENT_SELF)),
    db: Session = Depends(get_db),
):
    _clinic, doctor, tz, slots = service.discover_availability(
        db, doctor_id, clinic_id, from_date, to_date or from_date, consultation_type
    )
    return AvailabilityOut(
        doctor_id=doctor.id,
        clinic_id=clinic_id,
        timezone=tz,
        consultation_type=consultation_type,
        slots=slots,
    )


@router.get("/clinics/{clinic_id}/booking-policy", response_model=Policy)
def booking_policy(
    clinic_id: uuid.UUID,
    _: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    from sqlalchemy import select

    from app.core.errors import not_found
    from app.modules.tenants.models import Clinic

    clinic = db.scalar(select(Clinic).where(Clinic.id == clinic_id, Clinic.status == "active"))
    if clinic is None:
        raise not_found("Clinic")
    return service.policy(clinic)


@router.post("/appointments", response_model=AppointmentDetail, status_code=201)
def book(data: BookIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.book(db, p, data)


@router.get("/appointments", response_model=list[AppointmentOut])
def list_appointments(
    clinic_id: uuid.UUID | None = None,
    doctor_id: uuid.UUID | None = None,
    patient_id: uuid.UUID | None = None,
    status: list[Status] | None = Query(default=None),
    consultation_type: ConsultationType | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    when: str | None = Query(default=None, pattern="^(upcoming|past)$"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.list_appointments(
        db,
        p,
        clinic_id=clinic_id,
        doctor_id=doctor_id,
        patient_id=patient_id,
        statuses=list(status) if status else None,
        consultation_type=consultation_type,
        from_date=from_date,
        to_date=to_date,
        when=when,
        limit=limit,
        offset=offset,
    )


@router.get("/appointments/{appointment_id}", response_model=AppointmentDetail)
def get_appointment(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.get(db, p, appointment_id)


@router.post("/appointments/{appointment_id}/cancel", response_model=AppointmentDetail)
def cancel(
    appointment_id: uuid.UUID,
    data: CancelIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.cancel(db, p, appointment_id, data.reason.strip())


@router.post("/appointments/{appointment_id}/reschedule", response_model=AppointmentDetail)
def reschedule(
    appointment_id: uuid.UUID,
    data: RescheduleIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.reschedule(db, p, appointment_id, data)


@router.post("/appointments/{appointment_id}/status", response_model=AppointmentDetail)
def change_status(
    appointment_id: uuid.UUID,
    data: StatusIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.change_status(db, p, appointment_id, data.status, data.reason)
