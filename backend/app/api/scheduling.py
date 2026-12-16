import uuid
from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.errors import forbidden, not_found
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.scheduling import service
from app.modules.scheduling.schemas import (
    AvailabilityOut,
    ClosureCreate,
    ConfirmIn,
    ConsultationType,
    ExceptionCreate,
    ExceptionOut,
    ReservationOut,
    ReserveIn,
    ScheduleCreate,
    ScheduleOut,
    ScheduleUpdate,
)
from app.modules.tenants.models import Clinic
from app.modules.tenants.service import get_clinic

router = APIRouter(tags=["scheduling"])


@router.get("/doctors/{doctor_id}/schedules", response_model=list[ScheduleOut])
def list_schedules(
    doctor_id: uuid.UUID,
    clinic_id: uuid.UUID | None = None,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.list_schedules(db, service.read_doctor(db, p, doctor_id), clinic_id)


@router.post("/doctors/{doctor_id}/schedules", response_model=ScheduleOut, status_code=201)
def create_schedule(
    doctor_id: uuid.UUID,
    data: ScheduleCreate,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.create_schedule(db, p, service.manage_doctor(db, p, doctor_id), data)


@router.patch("/doctors/{doctor_id}/schedules/{schedule_id}", response_model=ScheduleOut)
def update_schedule(
    doctor_id: uuid.UUID,
    schedule_id: uuid.UUID,
    data: ScheduleUpdate,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.update_schedule(db, p, service.manage_doctor(db, p, doctor_id), schedule_id, data)


@router.get("/doctors/{doctor_id}/exceptions", response_model=list[ExceptionOut])
def list_exceptions(
    doctor_id: uuid.UUID,
    clinic_id: uuid.UUID | None = None,
    from_date: date | None = None,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.list_exceptions(db, service.read_doctor(db, p, doctor_id), clinic_id, from_date)


@router.post("/doctors/{doctor_id}/exceptions", response_model=ExceptionOut, status_code=201)
def create_exception(
    doctor_id: uuid.UUID,
    data: ExceptionCreate,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.create_exception(db, p, service.manage_doctor(db, p, doctor_id), data)


@router.delete("/doctors/{doctor_id}/exceptions/{exception_id}", status_code=204)
def delete_exception(
    doctor_id: uuid.UUID,
    exception_id: uuid.UUID,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    doctor = service.manage_doctor(db, p, doctor_id)
    service.delete_exception(db, p, doctor.tenant_id, exception_id, doctor=doctor)
    return Response(status_code=204)


def _closure_clinic(db: Session, p: Principal, clinic_id: uuid.UUID, perm: Perm) -> Clinic:
    if p.tenant_id is None:
        raise forbidden("A tenant context is required")
    clinic = get_clinic(db, p.tenant_id, clinic_id)
    if not p.can(Perm.SCHEDULE_READ, clinic_id):
        raise not_found("Clinic")
    if not p.can(perm, clinic_id):
        raise forbidden()
    return clinic


@router.get("/clinics/{clinic_id}/closures", response_model=list[ExceptionOut])
def list_closures(
    clinic_id: uuid.UUID,
    from_date: date | None = None,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.list_closures(db, _closure_clinic(db, p, clinic_id, Perm.SCHEDULE_READ), from_date)


@router.post("/clinics/{clinic_id}/closures", response_model=ExceptionOut, status_code=201)
def create_closure(
    clinic_id: uuid.UUID,
    data: ClosureCreate,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.create_closure(db, p, _closure_clinic(db, p, clinic_id, Perm.SCHEDULE_MANAGE), data)


@router.delete("/clinics/{clinic_id}/closures/{exception_id}", status_code=204)
def delete_closure(
    clinic_id: uuid.UUID,
    exception_id: uuid.UUID,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    clinic = _closure_clinic(db, p, clinic_id, Perm.SCHEDULE_MANAGE)
    service.delete_exception(db, p, clinic.tenant_id, exception_id, clinic=clinic)
    return Response(status_code=204)


@router.get("/doctors/{doctor_id}/availability", response_model=AvailabilityOut)
def availability(
    doctor_id: uuid.UUID,
    clinic_id: uuid.UUID,
    from_date: date,
    to_date: date | None = None,
    consultation_type: ConsultationType = "in_person",
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    doctor = service.read_doctor(db, p, doctor_id)
    if not p.can(Perm.SCHEDULE_READ, clinic_id) and doctor.user_id != p.user.id:
        raise not_found("Clinic")
    tz, slots = service.availability(
        db, doctor, clinic_id, from_date, to_date or from_date, consultation_type
    )
    db.commit()  # persists lazily expired holds
    return AvailabilityOut(
        doctor_id=doctor.id,
        clinic_id=clinic_id,
        timezone=tz,
        consultation_type=consultation_type,
        slots=slots,
        has_working_hours=service.has_working_hours(db, doctor.id, clinic_id),
    )


@router.post("/reservations", response_model=ReservationOut, status_code=201)
def hold(
    data: ReserveIn,
    p: Principal = Depends(require_perm(Perm.BOOKING_RESERVE)),
    db: Session = Depends(get_db),
):
    return service.hold(db, p, data)


@router.get("/reservations", response_model=list[ReservationOut])
def list_reservations(
    clinic_id: uuid.UUID | None = None,
    doctor_id: uuid.UUID | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    needs_attention: bool | None = None,
    p: Principal = Depends(require_perm(Perm.BOOKING_RESERVE)),
    db: Session = Depends(get_db),
):
    return service.list_reservations(db, p, clinic_id, doctor_id, from_date, to_date, needs_attention)


@router.post("/reservations/{reservation_id}/confirm", response_model=ReservationOut)
def confirm(
    reservation_id: uuid.UUID,
    data: ConfirmIn | None = None,
    p: Principal = Depends(require_perm(Perm.BOOKING_RESERVE)),
    db: Session = Depends(get_db),
):
    return service.confirm(db, p, reservation_id, data.patient_id if data else None)


@router.post("/reservations/{reservation_id}/release", response_model=ReservationOut)
def release(
    reservation_id: uuid.UUID,
    p: Principal = Depends(require_perm(Perm.BOOKING_RESERVE)),
    db: Session = Depends(get_db),
):
    return service.release(db, p, reservation_id)
