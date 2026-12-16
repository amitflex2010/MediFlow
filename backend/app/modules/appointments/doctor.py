"""The doctor's own working day: today's list, who is waiting, who is in the room, what is coming."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import localtime
from app.api.deps import Principal
from app.core.errors import forbidden
from app.core.permissions import Perm
from app.modules.appointments import service as appts
from app.modules.appointments.models import Appointment
from app.modules.appointments.queue import _local_start_day, _today_in_clinic
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.records.schemas import DoctorAppt, DoctorDashboard
from app.modules.records.service import OPEN_STATUSES
from app.modules.tenants.models import Clinic

QUEUE_ONLY = ("call", "uncall", "prioritize", "deprioritize")  # handled on the queue screen


def _row(db: Session, p: Principal, row: Any) -> DoctorAppt:
    a: Appointment = row[0]
    clinic = db.get(Clinic, a.clinic_id)
    assert clinic is not None
    return DoctorAppt(
        id=a.id,
        reference=a.reference,
        status=a.status,
        start_at=a.start_at,
        end_at=a.end_at,
        timezone=row[2],
        clinic_id=a.clinic_id,
        clinic_name=row[1],
        patient_id=a.patient_id,
        patient_name=f"{row[4]} {row[5] or ''}".strip(),
        consultation_type=a.consultation_type,
        reason=a.reason,
        queue_number=a.queue_number if a.status in appts.QUEUE_STATUSES else None,
        queue_state=appts.queue_state(a),
        priority=a.priority and a.status in appts.QUEUE_STATUSES,
        arrival=appts.arrival_label(a.arrival_offset_minutes),
        chart_available=a.status in OPEN_STATUSES,
        actions=[x for x in appts._actions(db, p, a, clinic) if x not in QUEUE_ONLY],
    )


def dashboard(
    db: Session, p: Principal, clinic_id: uuid.UUID | None, day: date | None, statuses: list[str] | None
) -> DoctorDashboard:
    if p.tenant_id is None or not p.can(Perm.APPOINTMENT_CONSULT):
        raise forbidden("This workspace is for doctors")
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == p.user.id))
    if doctor is None:
        raise forbidden("This workspace is for doctors")
    base = appts._select().where(Appointment.doctor_id == doctor.id, Appointment.tenant_id == p.tenant_id)
    if clinic_id:
        base = base.where(Appointment.clinic_id == clinic_id)
    on_day = _local_start_day() == (day if day else _today_in_clinic())
    todays = [_row(db, p, r) for r in db.execute(base.where(on_day).order_by(Appointment.start_at))]
    totals: dict[str, int] = {s: 0 for s in appts.TRANSITIONS}
    totals["total"] = len(todays)
    for a in todays:
        totals[a.status] += 1
    in_room = [a for a in todays if a.status == "in_consultation"]
    waiting = sorted(
        (a for a in todays if a.status in ("checked_in", "waiting")),
        key=lambda a: (not a.priority, a.queue_number or 0),
    )
    now = datetime.now(UTC)
    upcoming_q = (
        base.where(Appointment.status.in_(("requested", "confirmed")), Appointment.start_at > now)
        .order_by(Appointment.start_at)
        .limit(10)
    )
    day_q = (
        select(_today_in_clinic())
        .join(DoctorClinic, DoctorClinic.clinic_id == Clinic.id)
        .where(DoctorClinic.doctor_id == doctor.id, DoctorClinic.status == "active")
        .order_by(DoctorClinic.created_at)
        .limit(1)
    )
    if clinic_id:
        day_q = day_q.where(Clinic.id == clinic_id)
    shown_day = day or db.scalar(day_q)
    shown_day = shown_day or localtime.today()
    return DoctorDashboard(
        day=shown_day,
        totals=totals,
        appointments=[a for a in todays if not statuses or a.status in statuses],
        in_consultation=in_room,
        waiting=waiting,
        upcoming=[_row(db, p, r) for r in db.execute(upcoming_q)],
    )
