import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.appointments import queue, service
from app.modules.appointments.schemas import (
    AppointmentDetail,
    AppointmentOut,
    BookIn,
    CallNextIn,
    CancelIn,
    ConsultationType,
    DiscoverDoctor,
    DiscoverFilters,
    FrontDeskOut,
    NoteIn,
    NoteOut,
    Policy,
    QueueActionIn,
    QueueOut,
    RescheduleIn,
    Status,
    StatusIn,
)
from app.modules.scheduling import service as scheduling
from app.modules.scheduling.schemas import AvailabilityOut

router = APIRouter(tags=["appointments"])


@router.get("/discover/filters", response_model=DiscoverFilters)
def discover_filters(
    _: Principal = Depends(require_perm(Perm.APPOINTMENT_SELF)), db: Session = Depends(get_db)
):
    return service.discover_filters(db)


@router.get("/discover/doctors", response_model=list[DiscoverDoctor])
def discover_doctors(
    q: str | None = Query(default=None, max_length=100),
    specialization_id: uuid.UUID | None = None,
    clinic_id: uuid.UUID | None = None,
    city: str | None = Query(default=None, max_length=100),
    specialization: str | None = Query(default=None, max_length=200),
    _: Principal = Depends(require_perm(Perm.APPOINTMENT_SELF)),
    db: Session = Depends(get_db),
):
    return service.discover_doctors(
        db,
        q=q,
        specialization_id=specialization_id,
        clinic_id=clinic_id,
        city=city,
        specialization=specialization,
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
        has_working_hours=scheduling.has_working_hours(db, doctor.id, clinic_id),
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


@router.get("/queue", response_model=QueueOut)
def get_queue(
    clinic_id: uuid.UUID | None = None,
    doctor_id: uuid.UUID | None = None,
    p: Principal = Depends(require_perm(Perm.APPOINTMENT_READ)),
    db: Session = Depends(get_db),
):
    """Today's waiting queue per doctor. Receptionists see their clinics, doctors only their own."""
    return queue.queue_view(db, p, clinic_id, doctor_id)


@router.post("/queue/call-next", response_model=AppointmentDetail)
def call_next(
    data: CallNextIn,
    p: Principal = Depends(require_perm(Perm.APPOINTMENT_READ)),
    db: Session = Depends(get_db),
):
    return queue.call_next(db, p, data.clinic_id, data.doctor_id)


@router.post("/appointments/{appointment_id}/queue", response_model=AppointmentDetail)
def queue_action(
    appointment_id: uuid.UUID,
    data: QueueActionIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return queue.queue_action(db, p, appointment_id, data.action, data.reason)


@router.get("/front-desk/dashboard", response_model=FrontDeskOut)
def front_desk_dashboard(
    clinic_id: uuid.UUID | None = None,
    p: Principal = Depends(require_perm(Perm.APPOINTMENT_MANAGE)),
    db: Session = Depends(get_db),
):
    return queue.dashboard(db, p, clinic_id)


@router.get("/appointments/{appointment_id}/notes", response_model=list[NoteOut])
def list_notes(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return queue.list_notes(db, p, appointment_id)


@router.post("/appointments/{appointment_id}/notes", response_model=NoteOut, status_code=201)
def add_note(
    appointment_id: uuid.UUID,
    data: NoteIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return queue.add_note(db, p, appointment_id, data.note)
