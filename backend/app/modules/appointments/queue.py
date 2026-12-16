"""Front-desk operations: the doctor-wise queue, the daily dashboard and operational notes."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import Date, and_, cast, func, select, text
from sqlalchemy.orm import Session

from app import localtime
from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.appointments import service as appts
from app.modules.appointments.models import Appointment, AppointmentNote
from app.modules.appointments.schemas import (
    AppointmentDetail,
    AppointmentOut,
    DoctorDay,
    DoctorQueue,
    FrontDeskOut,
    NoteOut,
    QueueItem,
    QueueOut,
)
from app.modules.audit import service as audit
from app.modules.identity.models import User
from app.modules.notifications import service as notify
from app.modules.tenants.models import Clinic

QUEUED = ("checked_in", "waiting")


def _today_in_clinic():
    """The clinic's own calendar day, computed by the database."""
    return cast(func.timezone(Clinic.timezone, func.now()), Date)


def _local_start_day():
    return cast(func.timezone(Clinic.timezone, Appointment.start_at), Date)


def _item(a: Appointment, patient_name: str, position: int | None, now: datetime) -> QueueItem:
    assert a.queue_number is not None
    waited = None
    if a.checked_in_at and a.status in QUEUED:
        waited = max(0, int((now - a.checked_in_at).total_seconds() // 60))
    return QueueItem(
        appointment_id=a.id,
        reference=a.reference,
        queue_number=a.queue_number,
        position=position,
        patient_name=patient_name,
        status=a.status,
        state=appts.queue_state(a) or "waiting",
        priority=a.priority,
        priority_reason=a.priority_reason,
        arrived_at=a.checked_in_at,
        scheduled_start=a.start_at,
        arrival=appts.arrival_label(a.arrival_offset_minutes),
        waited_minutes=waited,
        walk_in=a.walk_in,
    )


def queue_view(
    db: Session, p: Principal, clinic_id: uuid.UUID | None, doctor_id: uuid.UUID | None
) -> QueueOut:
    """Today's queue per doctor, in calling order: priority first, then arrival order."""
    now = datetime.now(UTC)
    base = appts._select().where(appts._visible(db, p), _local_start_day() == _today_in_clinic())
    if clinic_id:
        base = base.where(Appointment.clinic_id == clinic_id)
    if doctor_id:
        base = base.where(Appointment.doctor_id == doctor_id)
    groups: dict[tuple[uuid.UUID, uuid.UUID], DoctorQueue] = {}
    rows = db.execute(base.order_by(Appointment.priority.desc(), Appointment.queue_number)).all()
    day = db.scalar(select(_today_in_clinic()).limit(1)) or localtime.today()
    for a, clinic_name, _tz, doctor_name, first, last, _attn in rows:
        key = (a.clinic_id, a.doctor_id)
        g = groups.setdefault(
            key,
            DoctorQueue(
                doctor_id=a.doctor_id,
                doctor_name=doctor_name,
                clinic_id=a.clinic_id,
                clinic_name=clinic_name,
                in_consultation=[],
                waiting=[],
                completed_today=0,
                still_expected=0,
            ),
        )
        name = f"{first} {last or ''}".strip()
        if a.status == "completed":
            g.completed_today += 1
        elif a.status in ("confirmed", "requested"):  # late patients stay expected until marked no-show
            g.still_expected += 1
        elif a.status == "in_consultation" and a.queue_number:
            g.in_consultation.append(_item(a, name, None, now))
        elif a.status in QUEUED and a.queue_number:
            g.waiting.append(_item(a, name, len(g.waiting) + 1, now))
    return QueueOut(day=day, doctors=sorted(groups.values(), key=lambda g: (g.clinic_name, g.doctor_name)))


# ---------------- queue actions ----------------


def _may_work_queue(db: Session, p: Principal, a: Appointment) -> bool:
    if p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id):
        return True
    return p.can(Perm.APPOINTMENT_CONSULT) and a.doctor_id == appts._own_doctor_id(db, p)


def _history(db: Session, a: Appointment, p: Principal, event: str, reason: str | None, detail: str) -> None:
    appts._history(db, a, p.user.id, a.status, a.status, event=event, reason=reason, detail=detail)
    audit.record(
        db,
        action=f"queue.{event}",
        resource_type="appointment",
        resource_id=a.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"detail": detail, "reason": reason, "queue_number": a.queue_number},
    )


def queue_action(
    db: Session, p: Principal, appointment_id: uuid.UUID, action: str, reason: str | None
) -> AppointmentDetail:
    if appts._is_patient(p):
        raise forbidden()
    a, _clinic = appts._own(db, p, appointment_id)
    if a.status not in QUEUED:
        raise AppError(409, "not_in_queue", "Only checked-in or waiting patients are in the queue")
    if not _may_work_queue(db, p, a):
        raise forbidden()
    reason = reason.strip() if reason else None
    now = datetime.now(UTC)
    if action == "call":
        if a.called_at is None:
            a.called_at = now
            _history(db, a, p, "queue", reason, "called")
            notify.emit_visit(db, "called", a)
    elif action == "uncall":
        if a.called_at is not None:
            a.called_at = None
            _history(db, a, p, "queue", reason, "call withdrawn")
    else:  # prioritize / deprioritize
        if not p.can(Perm.QUEUE_PRIORITY, a.clinic_id):
            raise forbidden("Only a clinic admin or the doctor can change queue priority")
        if not reason or len(reason) < 3:
            raise AppError(422, "reason_required", "A reason is needed to change priority")
        want = action == "prioritize"
        if a.priority != want:
            a.priority, a.priority_reason = want, reason if want else None
            a.priority_by = p.user.id if want else None
            _history(db, a, p, "priority", reason, "priority set" if want else "priority removed")
    db.commit()
    return appts.get(db, p, a.id)


def call_next(
    db: Session, p: Principal, clinic_id: uuid.UUID, doctor_id: uuid.UUID | None
) -> AppointmentDetail:
    """Calls the first patient in line. If someone has already been called and not started, returns them."""
    if appts._is_patient(p):
        raise forbidden()
    own = appts._own_doctor_id(db, p)
    manager = p.can(Perm.APPOINTMENT_MANAGE, clinic_id)
    if doctor_id is None:
        if own is None or not p.can(Perm.APPOINTMENT_CONSULT):
            raise AppError(422, "doctor_required", "Say which doctor's queue to call from")
        doctor_id = own
    elif not manager and not (p.can(Perm.APPOINTMENT_CONSULT) and doctor_id == own):
        raise forbidden()
    clinic = db.get(Clinic, clinic_id)
    if clinic is None or clinic.tenant_id != p.tenant_id:
        raise not_found("Clinic")
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"call:{clinic_id}:{doctor_id}"}
    )
    today = cast(func.timezone(clinic.timezone, func.now()), Date)
    line = (
        select(Appointment)
        .where(
            Appointment.clinic_id == clinic_id,
            Appointment.doctor_id == doctor_id,
            Appointment.status.in_(QUEUED),
            Appointment.queue_day == today,
        )
        .order_by(Appointment.priority.desc(), Appointment.queue_number)
        .with_for_update()
    )
    waiting = db.scalars(line).all()
    if not waiting:
        raise AppError(404, "queue_empty", "Nobody is waiting")
    called = next((a for a in waiting if a.called_at is not None), None)
    target = called or waiting[0]
    if called is None:
        target.called_at = datetime.now(UTC)
        _history(db, target, p, "queue", None, "called")
        notify.emit_visit(db, "called", target)
    db.commit()
    return appts.get(db, p, target.id)


# ---------------- front-desk dashboard ----------------


def dashboard(db: Session, p: Principal, clinic_id: uuid.UUID | None) -> FrontDeskOut:
    if p.tenant_id is None or not p.can(Perm.APPOINTMENT_MANAGE):
        raise forbidden()
    q = appts._select().where(appts._visible(db, p), _local_start_day() == _today_in_clinic())
    if clinic_id:
        q = q.where(Appointment.clinic_id == clinic_id)
    rows = db.execute(q.order_by(Appointment.start_at)).all()
    now = datetime.now(UTC)
    totals: dict[str, int] = {s: 0 for s in (*appts.TRANSITIONS.keys(),)}
    totals["total"] = 0
    waits: list[float] = []
    walk_ins = 0
    by_doctor: dict[tuple[uuid.UUID, uuid.UUID], DoctorDay] = {}
    upcoming: list[AppointmentOut] = []
    for row in rows:
        a = row[0]
        out = appts._render(db, p, row)
        totals["total"] += 1
        totals[a.status] += 1
        walk_ins += 1 if a.walk_in else 0
        if a.consultation_started_at and a.checked_in_at:
            waits.append((a.consultation_started_at - a.checked_in_at).total_seconds() / 60)
        if a.status in ("requested", "confirmed") and a.start_at > now and len(upcoming) < 10:
            upcoming.append(out)
        g = by_doctor.setdefault(
            (a.clinic_id, a.doctor_id),
            DoctorDay(
                doctor_id=a.doctor_id,
                doctor_name=row[3],
                clinic_name=row[1],
                counts={},
                queue_length=0,
                appointments=[],
            ),
        )
        g.counts[a.status] = g.counts.get(a.status, 0) + 1
        g.queue_length += 1 if a.status in QUEUED else 0
        g.appointments.append(out)
    day = db.scalar(select(_today_in_clinic()).limit(1)) or localtime.today()
    return FrontDeskOut(
        day=day,
        totals=totals,
        walk_ins=walk_ins,
        average_wait_minutes=round(sum(waits) / len(waits)) if waits else None,
        upcoming=upcoming,
        doctors=sorted(by_doctor.values(), key=lambda g: (g.clinic_name, g.doctor_name)),
    )


# ---------------- operational notes ----------------


def add_note(db: Session, p: Principal, appointment_id: uuid.UUID, note: str) -> NoteOut:
    a, _ = appts._own(db, p, appointment_id)
    if appts._is_patient(p) or not p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id):
        raise forbidden()
    row = AppointmentNote(
        appointment_id=a.id, tenant_id=a.tenant_id, author_user_id=p.user.id, note=note.strip()
    )
    db.add(row)
    audit.record(
        db,
        action="appointment.note",
        resource_type="appointment",
        resource_id=a.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={},
    )
    db.commit()
    return NoteOut(
        id=row.id,
        author_user_id=row.author_user_id,
        author_name=p.user.full_name,
        note=row.note,
        created_at=row.created_at,
    )


def list_notes(db: Session, p: Principal, appointment_id: uuid.UUID) -> list[NoteOut]:
    row = appts._load(db, p, appointment_id)
    a: Appointment = row[0]
    if appts._is_patient(p):
        raise forbidden()
    if not (p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id) or _may_work_queue(db, p, a)):
        raise forbidden()
    notes: Any = db.execute(
        select(AppointmentNote, User.full_name)
        .outerjoin(User, User.id == AppointmentNote.author_user_id)
        .where(and_(AppointmentNote.appointment_id == a.id))
        .order_by(AppointmentNote.created_at)
    )
    return [
        NoteOut(
            id=n.id, author_user_id=n.author_user_id, author_name=name, note=n.note, created_at=n.created_at
        )
        for n, name in notes
    ]


__all__ = ["date"]
