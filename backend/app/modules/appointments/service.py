import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Date, and_, cast, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.config import get_settings
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.appointments.models import Appointment, AppointmentStatusHistory
from app.modules.appointments.schemas import (
    AppointmentDetail,
    AppointmentOut,
    BookIn,
    DiscoverClinic,
    DiscoverDoctor,
    DiscoverFilters,
    FilterClinic,
    HistoryOut,
    Policy,
    RescheduleIn,
)
from app.modules.audit import service as audit
from app.modules.consultations.models import Consultation
from app.modules.doctors.models import DoctorClinic, DoctorProfile, DoctorSpecialization, Specialization
from app.modules.identity.models import User
from app.modules.notifications import service as notify
from app.modules.patients import service as patients
from app.modules.patients.models import ClinicRegistration, Patient
from app.modules.scheduling import service as scheduling
from app.modules.scheduling.models import SlotReservation
from app.modules.tenants.models import Clinic, Tenant

LIVE = ("requested", "confirmed", "checked_in", "waiting", "in_consultation")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("confirmed", "cancelled"),
    "confirmed": ("checked_in", "cancelled", "no_show"),
    "checked_in": ("waiting", "in_consultation", "cancelled", "confirmed"),  # confirmed = reverse check-in
    "waiting": ("in_consultation", "cancelled", "confirmed"),
    "in_consultation": ("completed",),
    "completed": (),
    "cancelled": (),
    "no_show": (),
}
DOCTOR_TARGETS = ("in_consultation", "completed", "no_show")
QUEUE_STATUSES = ("checked_in", "waiting", "in_consultation")
ARRIVAL_GRACE_MINUTES = 15
REF_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"


def _now() -> datetime:
    return datetime.now(UTC)


def queue_state(a: Appointment) -> str | None:
    if a.status == "in_consultation":
        return "in_consultation"
    if a.status in ("checked_in", "waiting"):
        return "called" if a.called_at else "waiting"
    return None


def arrival_label(offset: int | None) -> str | None:
    if offset is None:
        return None
    if offset <= -ARRIVAL_GRACE_MINUTES:
        return "early"
    return "late" if offset >= ARRIVAL_GRACE_MINUTES else "on_time"


def enter_queue(db: Session, a: Appointment, clinic: Clinic, now: datetime) -> None:
    """Gives the next queue number for this doctor, clinic and local day. Safe under concurrent check-ins."""
    day = now.astimezone(ZoneInfo(clinic.timezone)).date()
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"queue:{clinic.id}:{a.doctor_id}:{day}"},
    )
    last = db.scalar(
        select(func.coalesce(func.max(Appointment.queue_number), 0)).where(
            Appointment.clinic_id == clinic.id,
            Appointment.doctor_id == a.doctor_id,
            Appointment.queue_day == day,
        )
    )
    a.queue_number, a.queue_day, a.called_at = (last or 0) + 1, day, None
    a.arrival_offset_minutes = round((now - a.start_at).total_seconds() / 60)
    a.checked_in_at = now


def leave_queue(a: Appointment) -> None:
    a.queue_number = a.queue_day = a.called_at = a.arrival_offset_minutes = a.checked_in_at = None
    a.priority, a.priority_reason, a.priority_by = False, None, None


def _reference() -> str:
    pick = lambda n: "".join(secrets.choice(REF_ALPHABET) for _ in range(n))  # noqa: E731
    return f"MF-{pick(4)}-{pick(4)}"


# ---------------- policy ----------------


def policy(clinic: Clinic) -> Policy:
    """Defaults from settings; a clinic may override under settings['booking']."""
    s, b = get_settings(), (clinic.settings or {}).get("booking", {})

    def num(key: str, default: int, lo: int, hi: int) -> int:
        try:
            return min(max(int(b.get(key, default)), lo), hi)
        except (TypeError, ValueError):
            return default

    return Policy(
        window_days=num("window_days", s.booking_window_days, 1, 365),
        min_notice_minutes=num("min_notice_minutes", s.min_notice_minutes, 0, 14 * 24 * 60),
        cancel_cutoff_minutes=num("cancel_cutoff_minutes", s.cancel_cutoff_minutes, 0, 14 * 24 * 60),
        slot_hold_minutes=s.slot_hold_minutes,
    )


# ---------------- who is asking ----------------


def _is_patient(p: Principal) -> bool:
    return p.can(Perm.APPOINTMENT_SELF)


def _own_doctor_id(db: Session, p: Principal) -> uuid.UUID | None:
    return db.scalar(select(DoctorProfile.id).where(DoctorProfile.user_id == p.user.id))


def _visible(db: Session, p: Principal):
    """SQL condition limiting appointments to those the caller may see."""
    if _is_patient(p):
        return Appointment.patient_id.in_(select(Patient.id).where(Patient.owner_user_id == p.user.id))
    if p.tenant_id is None or not p.can(Perm.APPOINTMENT_READ):
        raise forbidden()
    parts = []
    scope = p.accessible_clinic_ids(Perm.APPOINTMENT_MANAGE)
    if scope is None:
        parts.append(Appointment.tenant_id == p.tenant_id)
    elif scope:
        parts.append(and_(Appointment.tenant_id == p.tenant_id, Appointment.clinic_id.in_(scope)))
    if p.can(Perm.APPOINTMENT_CONSULT):
        doctor_id = _own_doctor_id(db, p)
        if doctor_id:
            parts.append(Appointment.doctor_id == doctor_id)
    return or_(*parts) if parts else Appointment.id.is_(None)


def _select():
    return (
        select(
            Appointment,
            Clinic.name,
            Clinic.timezone,
            User.full_name,
            Patient.first_name,
            Patient.last_name,
            SlotReservation.needs_attention,
        )
        .join(Clinic, Clinic.id == Appointment.clinic_id)
        .join(DoctorProfile, DoctorProfile.id == Appointment.doctor_id)
        .join(User, User.id == DoctorProfile.user_id)
        .join(Patient, Patient.id == Appointment.patient_id)
        .outerjoin(SlotReservation, SlotReservation.id == Appointment.reservation_id)
    )


# ---------------- presentation ----------------


def _actions(db: Session, p: Principal, a: Appointment, clinic: Clinic) -> list[str]:
    out: list[str] = []
    if _is_patient(p):
        if a.status in ("requested", "confirmed") and a.start_at > _now():
            cutoff_ok = a.status == "requested" or a.start_at - _now() >= timedelta(
                minutes=policy(clinic).cancel_cutoff_minutes
            )
            if cutoff_ok:
                out += ["cancelled", "reschedule"]
        return out
    nxt = TRANSITIONS[a.status]
    if p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id):
        out += list(nxt)
        if a.status in ("requested", "confirmed"):
            out.append("reschedule")
    elif p.can(Perm.APPOINTMENT_CONSULT) and a.doctor_id == _own_doctor_id(db, p):
        out += [s for s in nxt if s in DOCTOR_TARGETS and not (s == "no_show" and a.start_at > _now())]
    if a.status in ("checked_in", "waiting"):
        mine = p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id) or (
            p.can(Perm.APPOINTMENT_CONSULT) and a.doctor_id == _own_doctor_id(db, p)
        )
        if mine:
            out.append("uncall" if a.called_at else "call")
            if p.can(Perm.QUEUE_PRIORITY, a.clinic_id):
                out.append("deprioritize" if a.priority else "prioritize")
    return out


def _render(db: Session, p: Principal, row: Any) -> AppointmentOut:
    a, clinic_name, tz, doctor_name, first, last, attention = row
    clinic = db.get(Clinic, a.clinic_id)
    assert clinic is not None
    return AppointmentOut(
        id=a.id,
        reference=a.reference,
        status=a.status,
        source=a.source,
        walk_in=a.walk_in,
        clinic_id=a.clinic_id,
        clinic_name=clinic_name,
        timezone=tz,
        doctor_id=a.doctor_id,
        doctor_name=doctor_name,
        patient_id=a.patient_id,
        patient_name=f"{first} {last or ''}".strip(),
        start_at=a.start_at,
        end_at=a.end_at,
        consultation_type=a.consultation_type,
        reason=a.reason,
        symptoms=a.symptoms,
        needs_attention=bool(attention),
        reschedule_count=a.reschedule_count,
        cancelled_reason=a.cancelled_reason,
        checked_in_at=a.checked_in_at,
        queue_number=a.queue_number if a.status in QUEUE_STATUSES else None,
        queue_state=queue_state(a),
        priority=a.priority and a.status in QUEUE_STATUSES,
        priority_reason=a.priority_reason if a.status in QUEUE_STATUSES else None,
        arrival=arrival_label(a.arrival_offset_minutes),
        actions=_actions(db, p, a, clinic),
    )


def _detail(db: Session, p: Principal, row: Any) -> AppointmentDetail:
    out = _render(db, p, row)
    hist = db.scalars(
        select(AppointmentStatusHistory)
        .where(AppointmentStatusHistory.appointment_id == out.id)
        .order_by(AppointmentStatusHistory.created_at, AppointmentStatusHistory.id)
    )
    return AppointmentDetail(
        **out.model_dump(),
        history=[
            HistoryOut(
                from_status=h.from_status,
                to_status=h.to_status,
                event=h.event,
                actor_user_id=h.actor_user_id,
                reason=h.reason,
                detail=h.detail,
                created_at=h.created_at,
            )
            for h in hist
        ],
    )


def _load(db: Session, p: Principal, appointment_id: uuid.UUID, lock: bool = False) -> Any:
    q = _select().where(Appointment.id == appointment_id, _visible(db, p))
    if lock:  # serialises concurrent changes (e.g. a double-clicked check-in)
        q = q.with_for_update(of=Appointment)
    row = db.execute(q).first()
    if row is None:
        raise not_found("Appointment")
    return row


def get(db: Session, p: Principal, appointment_id: uuid.UUID) -> AppointmentDetail:
    return _detail(db, p, _load(db, p, appointment_id))


def list_appointments(
    db: Session,
    p: Principal,
    *,
    clinic_id: uuid.UUID | None,
    doctor_id: uuid.UUID | None,
    patient_id: uuid.UUID | None,
    statuses: list[str] | None,
    consultation_type: str | None,
    from_date: date | None,
    to_date: date | None,
    when: str | None,
    limit: int,
    offset: int,
) -> list[AppointmentOut]:
    q = _select().where(_visible(db, p))
    if clinic_id:
        q = q.where(Appointment.clinic_id == clinic_id)
    if doctor_id:
        q = q.where(Appointment.doctor_id == doctor_id)
    if patient_id:
        q = q.where(Appointment.patient_id == patient_id)
    if statuses:
        q = q.where(Appointment.status.in_(statuses))
    if consultation_type:
        q = q.where(Appointment.consultation_type == consultation_type)
    local_day = cast(
        func.timezone(Clinic.timezone, Appointment.start_at), Date
    )  # the clinic's own calendar day
    if from_date:
        q = q.where(local_day >= from_date)
    if to_date:
        q = q.where(local_day <= to_date)
    now = _now()
    if when == "upcoming":
        q = q.where(Appointment.end_at > now, Appointment.status.in_(LIVE)).order_by(Appointment.start_at)
    elif when == "past":
        q = q.where(or_(Appointment.end_at <= now, Appointment.status.notin_(LIVE))).order_by(
            Appointment.start_at.desc()
        )
    else:
        q = q.order_by(Appointment.start_at)
    return [_render(db, p, r) for r in db.execute(q.limit(limit).offset(offset))]


# ---------------- booking ----------------


def _history(
    db: Session,
    a: Appointment,
    actor: uuid.UUID | None,
    to: str,
    frm: str | None,
    *,
    event: str = "status",
    reason: str | None = None,
    detail: str | None = None,
) -> None:
    db.add(
        AppointmentStatusHistory(
            appointment_id=a.id,
            tenant_id=a.tenant_id,
            from_status=frm,
            to_status=to,
            event=event,
            actor_user_id=actor,
            reason=reason,
            detail=detail,
        )
    )


def _check_time_rules(
    pol: Policy, start: datetime, end: datetime, *, patient_rules: bool, walk_in: bool, now: datetime
) -> None:
    if walk_in:
        if end <= now or start > now + timedelta(hours=12):
            raise AppError(422, "invalid_walk_in", "A walk-in must be for the current slot")
        return
    if start <= now:
        raise AppError(422, "slot_in_past", "That time has already passed")
    if start > now + timedelta(days=pol.window_days):
        raise AppError(
            422,
            "outside_booking_window",
            f"Appointments can be booked up to {pol.window_days} days ahead",
        )
    if patient_rules and start < now + timedelta(minutes=pol.min_notice_minutes):
        raise AppError(
            422,
            "insufficient_notice",
            f"Appointments need at least {pol.min_notice_minutes} minutes notice",
        )


def _active_assoc(db: Session, doctor: DoctorProfile, clinic: Clinic) -> DoctorClinic:
    a = db.scalar(
        select(DoctorClinic).where(DoctorClinic.doctor_id == doctor.id, DoctorClinic.clinic_id == clinic.id)
    )
    if a is None or a.status != "active":
        raise AppError(422, "doctor_not_at_clinic", "The doctor is not available at this clinic")
    return a


def book(db: Session, p: Principal, data: BookIn) -> AppointmentDetail:
    patient_side = _is_patient(p)
    if patient_side:
        patient = patients.get_own(db, p.user, data.patient_id)
        clinic = db.scalar(select(Clinic).where(Clinic.id == data.clinic_id, Clinic.status == "active"))
        tenant = db.get(Tenant, clinic.tenant_id) if clinic else None
        if clinic is None or tenant is None or tenant.status != "active":
            raise not_found("Clinic")
        doctor = db.scalar(
            select(DoctorProfile).where(
                DoctorProfile.id == data.doctor_id, DoctorProfile.tenant_id == clinic.tenant_id
            )
        )
        if doctor is None or doctor.verification_status != "verified":
            raise not_found("Doctor")
        source = "patient_portal"
    else:
        if p.tenant_id is None or not p.can(Perm.APPOINTMENT_MANAGE, data.clinic_id):
            raise not_found("Clinic")
        clinic = scheduling.get_clinic(db, p.tenant_id, data.clinic_id)
        doctor = scheduling.get_doctor(db, p.tenant_id, data.doctor_id)
        reg = db.scalar(
            select(ClinicRegistration.id).where(
                ClinicRegistration.clinic_id == clinic.id, ClinicRegistration.patient_id == data.patient_id
            )
        )
        if reg is None:
            raise AppError(422, "patient_not_registered", "The patient is not registered at this clinic")
        patient = db.get(Patient, data.patient_id)  # type: ignore[assignment]
        source = data.source
    assert patient is not None
    assoc = _active_assoc(db, doctor, clinic)
    if data.consultation_type not in assoc.consultation_types:
        raise AppError(
            422, "consultation_type_not_offered", "The doctor does not offer that consultation type"
        )
    start = data.start_at
    if start.tzinfo is None:
        raise AppError(422, "validation_error", "start_at must include a time zone offset")
    start = start.astimezone(UTC)
    walk_in = source == "walk_in"
    now = _now()
    pol = policy(clinic)
    # slot length comes from the generated slot, so check rules against it after reserving
    try:
        row = scheduling.reserve_slot(
            db,
            doctor,
            clinic,
            start,
            data.consultation_type,
            status="booked",
            patient_id=patient.id,
            created_by=p.user.id,
            earliest=start - timedelta(minutes=1) if walk_in else None,
        )
        _check_time_rules(pol, row.start_at, row.end_at, patient_rules=patient_side, walk_in=walk_in, now=now)
    except AppError:
        db.rollback()
        raise
    if patient_side:
        patients.register_at_clinic(db, clinic, patient, source="self", actor_id=p.user.id)
    status = (
        "checked_in"
        if walk_in
        else ("requested" if patient_side and assoc.requires_approval else "confirmed")
    )
    appt = Appointment(
        tenant_id=clinic.tenant_id,
        clinic_id=clinic.id,
        doctor_id=doctor.id,
        patient_id=patient.id,
        reservation_id=row.id,
        reference=_reference(),
        start_at=row.start_at,
        end_at=row.end_at,
        consultation_type=data.consultation_type,
        status=status,
        source=source,
        reason=data.reason,
        symptoms=data.symptoms,
        booked_by=p.user.id,
        walk_in=walk_in,
        checked_in_at=now if walk_in else None,
    )
    db.add(appt)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        if "ex_patient_appointment_overlap" in str(e.orig):
            raise AppError(
                409, "patient_double_booked", "The patient already has an appointment at that time"
            ) from e
        if "appointments_reference_key" in str(e.orig):
            return book(db, p, data)  # astronomically rare reference collision: draw another
        raise
    if walk_in:
        enter_queue(db, appt, clinic, now)
    row.appointment_id = appt.id
    if not walk_in:
        notify.emit_visit(db, "booking_requested" if status == "requested" else "booking_confirmed", appt)
    _history(db, appt, p.user.id, status, None, event="created", detail=f"source={source}")
    audit.record(
        db,
        action="appointment.book",
        resource_type="appointment",
        resource_id=appt.id,
        actor_user_id=p.user.id,
        tenant_id=appt.tenant_id,
        details={"reference": appt.reference, "source": source, "status": status},
    )
    db.commit()
    return get(db, p, appt.id)


# ---------------- changing an appointment ----------------


def _own(db: Session, p: Principal, appointment_id: uuid.UUID) -> tuple[Appointment, Clinic]:
    row = _load(db, p, appointment_id, lock=True)
    return row[0], db.get(Clinic, row[0].clinic_id)  # type: ignore[return-value]


def _release_slot(db: Session, a: Appointment) -> None:
    if a.reservation_id:
        r = db.get(SlotReservation, a.reservation_id)
        if r and r.status in ("held", "booked"):
            r.status = "released"
            r.needs_attention = False


def _require_cancel_rights(db: Session, p: Principal, a: Appointment, clinic: Clinic) -> None:
    if _is_patient(p):
        if a.status == "confirmed" and a.start_at - _now() < timedelta(
            minutes=policy(clinic).cancel_cutoff_minutes
        ):
            raise AppError(
                409,
                "change_window_closed",
                f"Changes must be made at least {policy(clinic).cancel_cutoff_minutes} minutes before the "
                "appointment. Please contact the clinic.",
            )
    elif not p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id):
        raise forbidden()


def cancel(db: Session, p: Principal, appointment_id: uuid.UUID, reason: str) -> AppointmentDetail:
    a, clinic = _own(db, p, appointment_id)
    if "cancelled" not in TRANSITIONS[a.status]:
        raise AppError(
            409, "invalid_transition", f"A {a.status.replace('_', ' ')} appointment cannot be cancelled"
        )
    _require_cancel_rights(db, p, a, clinic)
    old = a.status
    a.status, a.cancelled_reason, a.cancelled_by, a.cancelled_at = "cancelled", reason, p.user.id, _now()
    _release_slot(db, a)
    _history(db, a, p.user.id, "cancelled", old, reason=reason)
    notify.emit_visit(db, "cancelled", a)
    audit.record(
        db,
        action="appointment.cancel",
        resource_type="appointment",
        resource_id=a.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"from": old},
    )
    db.commit()
    return get(db, p, a.id)


def change_status(
    db: Session, p: Principal, appointment_id: uuid.UUID, target: str, reason: str | None
) -> AppointmentDetail:
    if target == "cancelled":
        if not reason or len(reason.strip()) < 3:
            raise AppError(422, "reason_required", "A reason is needed to cancel or reject")
        return cancel(db, p, appointment_id, reason.strip())
    if _is_patient(p):
        raise forbidden()
    a, clinic = _own(db, p, appointment_id)
    allowed = TRANSITIONS[a.status]
    if target not in allowed:
        raise AppError(
            409,
            "invalid_transition",
            f"An appointment cannot go from {a.status.replace('_', ' ')} to {target.replace('_', ' ')}",
        )
    if p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id):
        pass
    elif (
        p.can(Perm.APPOINTMENT_CONSULT) and a.doctor_id == _own_doctor_id(db, p) and target in DOCTOR_TARGETS
    ):
        pass
    else:
        raise forbidden()
    now = _now()
    tz = ZoneInfo(clinic.timezone)
    if target == "no_show" and not p.can(Perm.APPOINTMENT_MANAGE, a.clinic_id):
        if not reason or len(reason.strip()) < 3:  # a doctor's no-show is a clinical-ish call: say why
            raise AppError(422, "reason_required", "A reason is needed to record a no-show")
    reversing = target == "confirmed" and a.status in ("checked_in", "waiting")
    if reversing:
        if a.walk_in:
            raise AppError(409, "walk_in_cannot_reverse", "A walk-in has no earlier state; cancel it instead")
        if not reason or len(reason.strip()) < 3:
            raise AppError(422, "reason_required", "A reason is needed to reverse a check-in")
    if target == "in_consultation":
        busy = db.scalar(
            select(Appointment.id).where(
                Appointment.doctor_id == a.doctor_id,
                Appointment.status == "in_consultation",
                Appointment.id != a.id,
            )
        )
        if busy:
            raise AppError(409, "doctor_busy", "Finish the current consultation before starting another")
    if target == "checked_in" and now.astimezone(tz).date() != a.start_at.astimezone(tz).date():
        raise AppError(409, "wrong_day", "Check-in is only possible on the day of the appointment")
    if target == "no_show" and now < a.start_at:
        raise AppError(409, "too_early", "An appointment cannot be a no-show before its start time")
    if target == "completed":
        unfinished = db.scalar(
            select(Consultation.id).where(
                Consultation.appointment_id == a.id, Consultation.status != "finalized"
            )
        )
        if unfinished is not None:
            raise AppError(
                409,
                "consultation_not_finalized",
                "Finalize the consultation before completing the appointment",
            )
    old = a.status
    a.status = target
    if reversing:
        leave_queue(a)
    if target == "checked_in":
        enter_queue(db, a, clinic, now)
    elif target == "in_consultation":
        a.consultation_started_at = now
        a.called_at = a.called_at or now
    elif target == "completed":
        a.completed_at = now
    if target == "no_show":
        _release_slot(db, a)
    _history(db, a, p.user.id, target, old, reason=reason)
    if target == "confirmed" and old == "requested":
        notify.emit_visit(db, "booking_confirmed", a)
    elif target == "checked_in":
        notify.emit_visit(db, "checked_in", a)
    elif target == "no_show" and notify.no_show_enabled(clinic):
        notify.emit_visit(db, "no_show", a)
    audit.record(
        db,
        action="appointment.status",
        resource_type="appointment",
        resource_id=a.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"from": old, "to": target},
    )
    db.commit()
    return get(db, p, a.id)


def reschedule(db: Session, p: Principal, appointment_id: uuid.UUID, data: RescheduleIn) -> AppointmentDetail:
    a, clinic = _own(db, p, appointment_id)
    if a.status not in ("requested", "confirmed"):
        raise AppError(
            409, "invalid_transition", "Only requested or confirmed appointments can be rescheduled"
        )
    _require_cancel_rights(db, p, a, clinic)
    doctor = db.get(DoctorProfile, a.doctor_id)
    assert doctor is not None
    assoc = _active_assoc(db, doctor, clinic)
    ctype = data.consultation_type or a.consultation_type
    if ctype not in assoc.consultation_types:
        raise AppError(
            422, "consultation_type_not_offered", "The doctor does not offer that consultation type"
        )
    old_start = a.start_at
    # free the old slot first so a nearby new slot is not blocked by it; any failure rolls it all back
    _release_slot(db, a)
    db.flush()
    try:
        row = scheduling.reserve_slot(
            db,
            doctor,
            clinic,
            data.start_at,
            ctype,
            status="booked",
            patient_id=a.patient_id,
            created_by=p.user.id,
        )
        _check_time_rules(
            policy(clinic), row.start_at, row.end_at, patient_rules=_is_patient(p), walk_in=False, now=_now()
        )
    except AppError:
        db.rollback()
        raise
    row.appointment_id = a.id
    old_status = a.status
    a.reservation_id, a.start_at, a.end_at, a.consultation_type = row.id, row.start_at, row.end_at, ctype
    a.reschedule_count += 1
    if _is_patient(p) and assoc.requires_approval and a.status == "confirmed":
        a.status = "requested"  # the clinic approves the new time
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        if "ex_patient_appointment_overlap" in str(e.orig):
            raise AppError(
                409, "patient_double_booked", "The patient already has an appointment at that time"
            ) from e
        raise
    _history(
        db,
        a,
        p.user.id,
        a.status,
        old_status,
        event="rescheduled",
        reason=data.reason,
        detail=f"{old_start.isoformat()} -> {a.start_at.isoformat()}",
    )
    notify.emit_visit(db, "rescheduled", a, key=f"{a.id}:{a.reschedule_count}")
    audit.record(
        db,
        action="appointment.reschedule",
        resource_type="appointment",
        resource_id=a.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"from": old_start.isoformat(), "to": a.start_at.isoformat()},
    )
    db.commit()
    return get(db, p, a.id)


# ---------------- discovery (patients) ----------------


def _discoverable(*columns):
    """One row per doctor and clinic that a patient can book."""
    return (
        select(*columns)
        .select_from(DoctorProfile)
        .join(User, User.id == DoctorProfile.user_id)
        .join(DoctorClinic, DoctorClinic.doctor_id == DoctorProfile.id)
        .join(Clinic, Clinic.id == DoctorClinic.clinic_id)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .where(
            DoctorProfile.verification_status == "verified",
            DoctorClinic.status == "active",
            Clinic.status == "active",
            Tenant.status == "active",
            User.status == "active",
        )
    )


def discover_filters(db: Session) -> DiscoverFilters:
    """Every specialization and clinic a search can be narrowed to."""
    names = db.scalars(
        _discoverable(Specialization.name)
        .join(DoctorSpecialization, DoctorSpecialization.doctor_id == DoctorProfile.id)
        .join(Specialization, Specialization.id == DoctorSpecialization.specialization_id)
        .distinct()
        .order_by(Specialization.name)
    ).all()
    clinics = db.execute(_discoverable(Clinic.id, Clinic.name).distinct().order_by(Clinic.name))
    return DiscoverFilters(
        specializations=list(names), clinics=[FilterClinic(id=i, name=n) for i, n in clinics]
    )


def discover_doctors(
    db: Session,
    *,
    q: str | None,
    specialization_id: uuid.UUID | None,
    clinic_id: uuid.UUID | None,
    city: str | None,
    specialization: str | None = None,
    limit: int = 50,
) -> list[DiscoverDoctor]:
    """Verified doctors with an active association at an active clinic of an active organisation."""
    stmt = _discoverable(DoctorProfile, User.full_name, DoctorClinic, Clinic).order_by(User.full_name)
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(User.full_name.ilike(f"%{esc}%", escape="\\"))
    if clinic_id:
        stmt = stmt.where(Clinic.id == clinic_id)
    if city:
        esc = city.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Clinic.address["city"].astext.ilike(f"%{esc}%", escape="\\"))
    if specialization_id:
        stmt = stmt.where(
            DoctorProfile.id.in_(
                select(DoctorSpecialization.doctor_id).where(
                    DoctorSpecialization.specialization_id == specialization_id
                )
            )
        )
    if specialization:  # by name: organisations may each have their own entry for the same one
        stmt = stmt.where(
            DoctorProfile.id.in_(
                select(DoctorSpecialization.doctor_id)
                .join(Specialization, Specialization.id == DoctorSpecialization.specialization_id)
                .where(Specialization.name == specialization)
            )
        )
    doctors: dict[uuid.UUID, DiscoverDoctor] = {}
    for d, name, assoc, clinic in db.execute(stmt):
        entry = doctors.get(d.id)
        if entry is None:
            if len(doctors) >= limit:
                continue
            specs = db.scalars(
                select(Specialization.name)
                .join(DoctorSpecialization, DoctorSpecialization.specialization_id == Specialization.id)
                .where(DoctorSpecialization.doctor_id == d.id)
            ).all()
            entry = doctors[d.id] = DiscoverDoctor(
                id=d.id,
                full_name=name,
                qualifications=d.qualifications,
                experience_years=d.experience_years,
                bio=d.bio,
                specializations=list(specs),
                clinics=[],
            )
        entry.clinics.append(
            DiscoverClinic(
                clinic_id=clinic.id,
                clinic_name=clinic.name,
                city=(clinic.address or {}).get("city"),
                consultation_fee=assoc.consultation_fee,
                follow_up_fee=assoc.follow_up_fee,
                consultation_types=list(assoc.consultation_types),
                slot_duration_minutes=assoc.slot_duration_minutes,
                requires_approval=assoc.requires_approval,
            )
        )
    return list(doctors.values())


def discover_availability(
    db: Session, doctor_id: uuid.UUID, clinic_id: uuid.UUID, lo: date, hi: date, ctype: str
):
    clinic = db.scalar(select(Clinic).where(Clinic.id == clinic_id, Clinic.status == "active"))
    doctor = db.get(DoctorProfile, doctor_id)
    if clinic is None or doctor is None or doctor.tenant_id != clinic.tenant_id:
        raise not_found("Doctor")
    if doctor.verification_status != "verified":
        raise not_found("Doctor")
    pol = policy(clinic)
    now = _now()
    horizon = (now + timedelta(days=pol.window_days)).astimezone(ZoneInfo(clinic.timezone)).date()
    tz, slots = scheduling.availability(
        db,
        doctor,
        clinic.id,
        lo,
        min(hi, horizon) if hi >= lo else hi,
        ctype,
        earliest=now + timedelta(minutes=pol.min_notice_minutes),
    )
    db.commit()
    return clinic, doctor, tz, slots
