import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.config import get_settings
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.audit import service as audit
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.doctors.service import can_view, get_doctor
from app.modules.patients.models import ClinicRegistration
from app.modules.scheduling import engine
from app.modules.scheduling.engine import Exception_, Rule, hhmm, parse_hhmm
from app.modules.scheduling.models import DoctorSchedule, ScheduleException, SlotReservation
from app.modules.scheduling.schemas import (
    ClosureCreate,
    ExceptionCreate,
    ExceptionOut,
    ReserveIn,
    ScheduleCreate,
    ScheduleOut,
    ScheduleUpdate,
    SlotOut,
    TimeRange,
)
from app.modules.tenants.models import Clinic
from app.modules.tenants.schemas import DAYS
from app.modules.tenants.service import get_clinic

MAX_RANGE_DAYS = 31
ACTIVE = ("held", "booked")


def _now() -> datetime:
    return datetime.now(UTC)


def _need_tenant(p: Principal) -> uuid.UUID:
    if p.tenant_id is None:
        raise forbidden("A tenant context is required")
    return p.tenant_id


# ---------------- access ----------------


def manage_doctor(db: Session, p: Principal, doctor_id: uuid.UUID) -> DoctorProfile:
    """Admins manage any doctor of the tenant; a doctor manages only their own schedule."""
    doctor = get_doctor(db, _need_tenant(p), doctor_id)
    if p.is_tenant_wide(Perm.SCHEDULE_MANAGE):
        return doctor
    if doctor.user_id == p.user.id and p.can(Perm.SCHEDULE_SELF):
        return doctor
    raise forbidden() if can_view(db, p, doctor) else not_found("Doctor")


def read_doctor(db: Session, p: Principal, doctor_id: uuid.UUID) -> DoctorProfile:
    doctor = get_doctor(db, _need_tenant(p), doctor_id)
    if doctor.user_id == p.user.id and p.can(Perm.SCHEDULE_SELF):
        return doctor
    if not p.can(Perm.SCHEDULE_READ) or not can_view(db, p, doctor):
        raise not_found("Doctor")
    return doctor


def _assoc_row(db: Session, doctor_id: uuid.UUID, clinic_id: uuid.UUID) -> DoctorClinic | None:
    return db.scalar(
        select(DoctorClinic).where(DoctorClinic.doctor_id == doctor_id, DoctorClinic.clinic_id == clinic_id)
    )


def _active_assoc(db: Session, doctor: DoctorProfile, clinic_id: uuid.UUID) -> DoctorClinic:
    a = _assoc_row(db, doctor.id, clinic_id)
    if a is None or a.status != "active":
        raise AppError(422, "doctor_not_at_clinic", "The doctor is not active at this clinic")
    return a


def _no_type_mismatch(types: set[str], assoc: DoctorClinic | None) -> None:
    offered = set(assoc.consultation_types) if assoc else {"in_person"}
    if not types <= offered:
        raise AppError(
            422, "consultation_type_not_offered", "The doctor does not offer that consultation type here"
        )


# ---------------- loading for the engine ----------------


def _tz(clinic: Clinic) -> ZoneInfo:
    return ZoneInfo(clinic.timezone)


def _rule(s: DoctorSchedule, default_slot: int) -> Rule:
    return Rule(
        day_of_week=s.day_of_week,
        start=s.start_minute,
        end=s.end_minute,
        slot_minutes=s.slot_duration_minutes or default_slot,
        buffer_minutes=s.buffer_minutes,
        types=frozenset(s.consultation_types),
        breaks=tuple((parse_hhmm(b["start"]), parse_hhmm(b["end"])) for b in s.breaks),
        effective_from=s.effective_from,
        effective_to=s.effective_to,
    )


def _exc(e: ScheduleException) -> Exception_:
    return Exception_(
        kind=e.kind,
        start_date=e.start_date,
        end_date=e.end_date,
        start=e.start_minute,
        end=e.end_minute,
        windows=tuple((parse_hhmm(w["start"]), parse_hhmm(w["end"])) for w in e.windows),
    )


def _clinic_hours(clinic: Clinic) -> dict[int, list[engine.Interval]] | None:
    hours = clinic.operating_hours or {}
    if not hours:
        return None  # nothing configured: the clinic does not restrict the doctor
    return {
        i: [(parse_hhmm(x["open"]), parse_hhmm(x["close"])) for x in hours.get(day, [])]
        for i, day in enumerate(DAYS)
    }


def _schedules(db: Session, doctor_id: uuid.UUID, clinic_id: uuid.UUID) -> list[DoctorSchedule]:
    return list(
        db.scalars(
            select(DoctorSchedule).where(
                DoctorSchedule.doctor_id == doctor_id,
                DoctorSchedule.clinic_id == clinic_id,
                DoctorSchedule.status == "active",
            )
        )
    )


def _exceptions(
    db: Session, doctor: DoctorProfile, clinic_id: uuid.UUID, lo: date, hi: date
) -> list[ScheduleException]:
    return list(
        db.scalars(
            select(ScheduleException).where(
                ScheduleException.tenant_id == doctor.tenant_id,
                ScheduleException.end_date >= lo,
                ScheduleException.start_date <= hi,
                or_(ScheduleException.doctor_id == doctor.id, ScheduleException.doctor_id.is_(None)),
                or_(ScheduleException.clinic_id.is_(None), ScheduleException.clinic_id == clinic_id),
            )
        )
    )


def _to_utc(tz: ZoneInfo, d: date, minute: int) -> datetime:
    return (datetime.combine(d, time(0), tzinfo=tz) + timedelta(minutes=minute)).astimezone(UTC)


def _local(tz: ZoneInfo, moment: datetime) -> tuple[date, int]:
    loc = moment.astimezone(tz)
    return loc.date(), loc.hour * 60 + loc.minute


def expire_holds(db: Session, doctor_id: uuid.UUID | None = None) -> None:
    q = update(SlotReservation).where(SlotReservation.status == "held", SlotReservation.held_until <= _now())
    if doctor_id is not None:
        q = q.where(SlotReservation.doctor_id == doctor_id)
    db.execute(q.values(status="expired"))


def _audit(db: Session, p: Principal, action: str, rtype: str, rid: object, tenant_id: uuid.UUID, **d: Any):
    audit.record(
        db,
        action=action,
        resource_type=rtype,
        resource_id=rid,
        actor_user_id=p.user.id,
        tenant_id=tenant_id,
        details=d,
    )


# ---------------- schedules ----------------


def render_schedule(s: DoctorSchedule) -> ScheduleOut:
    return ScheduleOut(
        id=s.id,
        doctor_id=s.doctor_id,
        clinic_id=s.clinic_id,
        day_of_week=s.day_of_week,
        start=hhmm(s.start_minute),
        end=hhmm(s.end_minute),
        slot_duration_minutes=s.slot_duration_minutes,
        buffer_minutes=s.buffer_minutes,
        consultation_types=list(s.consultation_types),
        breaks=[TimeRange(**b) for b in s.breaks],
        effective_from=s.effective_from,
        effective_to=s.effective_to,
        status=s.status,
    )


def list_schedules(db: Session, doctor: DoctorProfile, clinic_id: uuid.UUID | None) -> list[ScheduleOut]:
    q = select(DoctorSchedule).where(DoctorSchedule.doctor_id == doctor.id)
    if clinic_id:
        q = q.where(DoctorSchedule.clinic_id == clinic_id)
    q = q.order_by(DoctorSchedule.day_of_week, DoctorSchedule.start_minute)
    return [render_schedule(s) for s in db.scalars(q)]


def _flush_schedule(db: Session, row: DoctorSchedule) -> None:
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        if "ex_doctor_schedule_overlap" in str(e.orig):
            raise AppError(
                409,
                "schedule_overlap",
                "This overlaps another working period of the doctor (possibly at another clinic)",
            ) from e
        raise


def create_schedule(db: Session, p: Principal, doctor: DoctorProfile, data: ScheduleCreate) -> ScheduleOut:
    clinic = get_clinic(db, doctor.tenant_id, data.clinic_id)
    assoc = _active_assoc(db, doctor, clinic.id)
    _no_type_mismatch(set(data.consultation_types), assoc)
    row = DoctorSchedule(
        tenant_id=doctor.tenant_id,
        doctor_id=doctor.id,
        clinic_id=clinic.id,
        day_of_week=data.day_of_week,
        start_minute=parse_hhmm(data.start),
        end_minute=parse_hhmm(data.end),
        slot_duration_minutes=data.slot_duration_minutes,
        buffer_minutes=data.buffer_minutes,
        consultation_types=list(data.consultation_types),
        breaks=[b.model_dump() for b in data.breaks],
        effective_from=data.effective_from,
        effective_to=data.effective_to,
        created_by=p.user.id,
    )
    db.add(row)
    _flush_schedule(db, row)
    _audit(db, p, "schedule.create", "doctor", doctor.id, doctor.tenant_id, schedule_id=str(row.id))
    db.commit()
    return render_schedule(row)


def _affected(
    db: Session,
    doctor: DoctorProfile,
    clinic: Clinic,
    rules: list[Rule],
    exceptions: list[Exception_],
    slot: int,
    types: frozenset[str],
) -> list[SlotReservation]:
    """Future held/booked reservations at the clinic that would fall outside the proposed working time."""
    tz, hours, now = _tz(clinic), _clinic_hours(clinic), _now()
    rows = db.scalars(
        select(SlotReservation).where(
            SlotReservation.doctor_id == doctor.id,
            SlotReservation.clinic_id == clinic.id,
            SlotReservation.end_at > now,
            or_(
                SlotReservation.status == "booked",
                and_(SlotReservation.status == "held", SlotReservation.held_until > now),
            ),
        )
    ).all()
    out = []
    for r in rows:
        d, start = _local(tz, r.start_at)
        end = start + int((r.end_at - r.start_at).total_seconds() // 60)
        plan = engine.plan_for_day(d, rules, exceptions, hours, slot, types)
        if not engine.covers(plan, start, end):
            out.append(r)
    return out


def _resolve_impact(affected: list[SlotReservation], force: bool, emergency: bool = False) -> None:
    if not affected:
        return
    if not force and not emergency:
        raise AppError(
            409,
            "schedule_conflict",
            "Existing bookings would fall outside the doctor's working time. "
            "Reschedule them first, or repeat with force=true to flag them for attention.",
            {
                "reservations": [
                    {
                        "id": str(r.id),
                        "start_at": r.start_at.isoformat(),
                        "status": r.status,
                        "patient_id": str(r.patient_id) if r.patient_id else None,
                    }
                    for r in affected
                ]
            },
        )
    for r in affected:
        r.needs_attention = True


def update_schedule(
    db: Session, p: Principal, doctor: DoctorProfile, schedule_id: uuid.UUID, data: ScheduleUpdate
) -> ScheduleOut:
    row = db.scalar(
        select(DoctorSchedule).where(DoctorSchedule.id == schedule_id, DoctorSchedule.doctor_id == doctor.id)
    )
    if row is None:
        raise not_found("Schedule")
    changes = data.model_dump(exclude_unset=True, exclude={"force", "breaks", "consultation_types"})
    start = parse_hhmm(data.start) if data.start else row.start_minute
    end = parse_hhmm(data.end) if data.end else row.end_minute
    breaks = [b.model_dump() for b in data.breaks] if data.breaks is not None else list(row.breaks)
    types = (
        list(data.consultation_types) if data.consultation_types is not None else list(row.consultation_types)
    )
    effective_to = changes.get("effective_to", row.effective_to)
    status = changes.get("status", row.status)
    if start >= end:
        raise AppError(422, "validation_error", "start must be before end")
    if any(not (start <= parse_hhmm(b["start"]) and parse_hhmm(b["end"]) <= end) for b in breaks):
        raise AppError(422, "validation_error", "breaks must lie inside the working hours")
    if effective_to is not None and effective_to < row.effective_from:
        raise AppError(422, "validation_error", "effective_to must not be before effective_from")
    clinic = get_clinic(db, doctor.tenant_id, row.clinic_id)
    assoc = _assoc_row(db, doctor.id, clinic.id)
    slot = assoc.slot_duration_minutes if assoc else 15
    offered = frozenset(assoc.consultation_types) if assoc else frozenset({"in_person"})
    _no_type_mismatch(set(types), assoc)

    # impact on bookings is judged against the schedule as it would be after the change
    proposed = [_rule(s, slot) for s in _schedules(db, doctor.id, clinic.id) if s.id != row.id]
    if status == "active":
        proposed.append(
            Rule(
                row.day_of_week,
                start,
                end,
                changes.get("slot_duration_minutes") or row.slot_duration_minutes or slot,
                changes.get("buffer_minutes", row.buffer_minutes),
                frozenset(types),
                tuple((parse_hhmm(b["start"]), parse_hhmm(b["end"])) for b in breaks),
                row.effective_from,
                effective_to,
            )
        )
    today = _local(_tz(clinic), _now())[0]
    excs = [_exc(e) for e in _exceptions(db, doctor, clinic.id, today, today + timedelta(days=3650))]
    _resolve_impact(_affected(db, doctor, clinic, proposed, excs, slot, offered), data.force)

    row.start_minute, row.end_minute, row.breaks, row.consultation_types = start, end, breaks, types
    for k in ("slot_duration_minutes", "buffer_minutes", "effective_to", "status"):
        if k in changes:
            setattr(row, k, changes[k])
    _flush_schedule(db, row)
    _audit(
        db,
        p,
        "schedule.update",
        "doctor",
        doctor.id,
        doctor.tenant_id,
        schedule_id=str(row.id),
        changes={k: str(v) for k, v in changes.items()},
        forced=data.force,
    )
    db.commit()
    return render_schedule(row)


# ---------------- exceptions, leave and closures ----------------


def render_exception(e: ScheduleException) -> ExceptionOut:
    return ExceptionOut(
        id=e.id,
        kind=e.kind,
        doctor_id=e.doctor_id,
        clinic_id=e.clinic_id,
        start_date=e.start_date,
        end_date=e.end_date,
        start=hhmm(e.start_minute) if e.start_minute is not None else None,
        end=hhmm(e.end_minute) if e.end_minute is not None else None,
        windows=[TimeRange(**w) for w in e.windows],
        reason=e.reason,
    )


def list_exceptions(
    db: Session, doctor: DoctorProfile, clinic_id: uuid.UUID | None, from_date: date | None
) -> list[ExceptionOut]:
    q = select(ScheduleException).where(
        ScheduleException.tenant_id == doctor.tenant_id,
        or_(ScheduleException.doctor_id == doctor.id, ScheduleException.doctor_id.is_(None)),
    )
    if clinic_id:
        q = q.where(or_(ScheduleException.clinic_id.is_(None), ScheduleException.clinic_id == clinic_id))
    if from_date:
        q = q.where(ScheduleException.end_date >= from_date)
    return [render_exception(e) for e in db.scalars(q.order_by(ScheduleException.start_date))]


def _impact_of_new_exception(
    db: Session, doctor: DoctorProfile, clinic_ids: list[uuid.UUID], new: ScheduleException, force: bool
) -> None:
    for cid in clinic_ids:
        clinic = get_clinic(db, doctor.tenant_id, cid)
        assoc = _assoc_row(db, doctor.id, cid)
        slot = assoc.slot_duration_minutes if assoc else 15
        types = frozenset(assoc.consultation_types) if assoc else frozenset({"in_person"})
        rules = [_rule(s, slot) for s in _schedules(db, doctor.id, cid)]
        excs = [_exc(e) for e in _exceptions(db, doctor, cid, new.start_date, new.end_date)] + [_exc(new)]
        affected = [
            r
            for r in _affected(db, doctor, clinic, rules, excs, slot, types)
            if new.start_date <= _local(_tz(clinic), r.start_at)[0] <= new.end_date
        ]
        _resolve_impact(affected, force, emergency=new.kind == "emergency")


def create_exception(db: Session, p: Principal, doctor: DoctorProfile, data: ExceptionCreate) -> ExceptionOut:
    assert data.end_date is not None
    if data.clinic_id is not None:
        get_clinic(db, doctor.tenant_id, data.clinic_id)
        _active_assoc(db, doctor, data.clinic_id)
    row = ScheduleException(
        tenant_id=doctor.tenant_id,
        doctor_id=doctor.id,
        clinic_id=data.clinic_id,
        kind=data.kind,
        start_date=data.start_date,
        end_date=data.end_date,
        start_minute=parse_hhmm(data.start) if data.start else None,
        end_minute=parse_hhmm(data.end) if data.end else None,
        windows=[w.model_dump() for w in data.windows],
        reason=data.reason,
        created_by=p.user.id,
    )
    if data.kind != "override":
        cids = (
            [data.clinic_id]
            if data.clinic_id
            else list(
                db.scalars(
                    select(DoctorClinic.clinic_id).where(
                        DoctorClinic.doctor_id == doctor.id, DoctorClinic.status == "active"
                    )
                )
            )
        )
        _impact_of_new_exception(db, doctor, cids, row, data.force)
    db.add(row)
    db.flush()
    _audit(
        db,
        p,
        f"schedule.{data.kind}",
        "doctor",
        doctor.id,
        doctor.tenant_id,
        exception_id=str(row.id),
        start=str(data.start_date),
        end=str(data.end_date),
    )
    db.commit()
    return render_exception(row)


def delete_exception(
    db: Session,
    p: Principal,
    tenant_id: uuid.UUID,
    exception_id: uuid.UUID,
    doctor: DoctorProfile | None = None,
    clinic: Clinic | None = None,
) -> None:
    q = select(ScheduleException).where(
        ScheduleException.id == exception_id, ScheduleException.tenant_id == tenant_id
    )
    if doctor is not None:
        q = q.where(ScheduleException.doctor_id == doctor.id)
    if clinic is not None:
        q = q.where(ScheduleException.clinic_id == clinic.id, ScheduleException.kind == "holiday")
    row = db.scalar(q)
    if row is None:
        raise not_found("Exception")
    owner = doctor or clinic
    db.delete(row)
    _audit(
        db,
        p,
        "schedule.exception_removed",
        "doctor" if doctor else "clinic",
        owner.id if owner else None,
        tenant_id,
        exception_id=str(exception_id),
        kind=row.kind,
    )
    db.commit()


def list_closures(db: Session, clinic: Clinic, from_date: date | None) -> list[ExceptionOut]:
    q = select(ScheduleException).where(
        ScheduleException.tenant_id == clinic.tenant_id,
        ScheduleException.kind == "holiday",
        ScheduleException.clinic_id == clinic.id,
    )
    if from_date:
        q = q.where(ScheduleException.end_date >= from_date)
    return [render_exception(e) for e in db.scalars(q.order_by(ScheduleException.start_date))]


def create_closure(db: Session, p: Principal, clinic: Clinic, data: ClosureCreate) -> ExceptionOut:
    assert data.end_date is not None
    row = ScheduleException(
        tenant_id=clinic.tenant_id,
        doctor_id=None,
        clinic_id=clinic.id,
        kind="holiday",
        start_date=data.start_date,
        end_date=data.end_date,
        start_minute=parse_hhmm(data.start) if data.start else None,
        end_minute=parse_hhmm(data.end) if data.end else None,
        windows=[],
        reason=data.reason,
        created_by=p.user.id,
    )
    doctors = db.scalars(
        select(DoctorProfile)
        .join(DoctorClinic, DoctorClinic.doctor_id == DoctorProfile.id)
        .where(DoctorClinic.clinic_id == clinic.id, DoctorClinic.status == "active")
    ).all()
    for doctor in doctors:
        _impact_of_new_exception(db, doctor, [clinic.id], row, data.force)
    db.add(row)
    db.flush()
    _audit(
        db,
        p,
        "clinic.closure",
        "clinic",
        clinic.id,
        clinic.tenant_id,
        exception_id=str(row.id),
        start=str(data.start_date),
        end=str(data.end_date),
    )
    db.commit()
    return render_exception(row)


# ---------------- availability ----------------


def has_working_hours(db: Session, doctor_id: uuid.UUID, clinic_id: uuid.UUID) -> bool:
    """Whether any weekly hours are current or still to come, to explain an empty list of slots."""
    clinic = db.get_one(Clinic, clinic_id)
    today = _now().astimezone(_tz(clinic)).date()
    return any(
        s.effective_to is None or s.effective_to >= today for s in _schedules(db, doctor_id, clinic_id)
    )


def availability(
    db: Session,
    doctor: DoctorProfile,
    clinic_id: uuid.UUID,
    lo: date,
    hi: date,
    ctype: str,
    earliest: datetime | None = None,
) -> tuple[str, list[SlotOut]]:
    """Open slots. `earliest` is the earliest slot *start* allowed (default: now)."""
    if hi < lo or (hi - lo).days >= MAX_RANGE_DAYS:
        raise AppError(422, "invalid_range", f"Choose a range of at most {MAX_RANGE_DAYS} days")
    clinic = get_clinic(db, doctor.tenant_id, clinic_id)
    assoc = _assoc_row(db, doctor.id, clinic.id)
    if assoc is None or assoc.status != "active" or ctype not in assoc.consultation_types:
        return clinic.timezone, []
    tz = _tz(clinic)
    expire_holds(db, doctor.id)
    rules = [_rule(s, assoc.slot_duration_minutes) for s in _schedules(db, doctor.id, clinic.id)]
    excs = [_exc(e) for e in _exceptions(db, doctor, clinic.id, lo, hi)]
    hours, types = _clinic_hours(clinic), frozenset(assoc.consultation_types)
    busy = list(
        db.scalars(
            select(SlotReservation).where(
                SlotReservation.doctor_id == doctor.id,  # across ALL of the doctor's clinics
                SlotReservation.status.in_(ACTIVE),
                SlotReservation.end_at > _to_utc(tz, lo, 0),
                SlotReservation.start_at < _to_utc(tz, hi + timedelta(days=1), 0),
            )
        )
    )
    now = earliest or _now()
    out: list[SlotOut] = []
    for d in engine.daterange(lo, hi):
        plan = engine.plan_for_day(d, rules, excs, hours, assoc.slot_duration_minutes, types)
        for s, e in engine.slots_for_day(plan, ctype):
            a, b = _to_utc(tz, d, s), _to_utc(tz, d, e)
            if (
                a < now
                or (earliest is None and a == now)
                or any(r.start_at < b and a < r.end_at for r in busy)
            ):
                continue
            out.append(
                SlotOut(
                    start_at=a,
                    end_at=b,
                    local_date=d,
                    local_start=hhmm(s),
                    local_end=hhmm(e),
                    consultation_type=ctype,
                )
            )
    return clinic.timezone, out


# ---------------- reservations ----------------


def render_reservation(r: SlotReservation) -> dict[str, Any]:
    return {
        "id": r.id,
        "doctor_id": r.doctor_id,
        "clinic_id": r.clinic_id,
        "patient_id": r.patient_id,
        "start_at": r.start_at,
        "end_at": r.end_at,
        "consultation_type": r.consultation_type,
        "status": r.status,
        "held_until": r.held_until,
        "needs_attention": r.needs_attention,
    }


def _patient_at_clinic(db: Session, clinic_id: uuid.UUID, patient_id: uuid.UUID) -> None:
    ok = db.scalar(
        select(ClinicRegistration.id).where(
            ClinicRegistration.clinic_id == clinic_id, ClinicRegistration.patient_id == patient_id
        )
    )
    if ok is None:
        raise AppError(422, "patient_not_registered", "The patient is not registered at this clinic")


def reserve_slot(
    db: Session,
    doctor: DoctorProfile,
    clinic: Clinic,
    start_at: datetime,
    ctype: str,
    *,
    status: str,
    patient_id: uuid.UUID | None,
    created_by: uuid.UUID | None,
    earliest: datetime | None = None,
) -> SlotReservation:
    """Reserves one generated slot. Raises 409 if it is not offered or was just taken.

    The caller commits. On a lost race the session is rolled back.
    """
    if start_at.tzinfo is None:
        raise AppError(422, "validation_error", "start_at must include a time zone offset")
    start = start_at.astimezone(UTC)
    day = _local(_tz(clinic), start)[0]
    _, slots = availability(db, doctor, clinic.id, day, day, ctype, earliest)
    match = next((s for s in slots if s.start_at == start), None)
    if match is None:
        raise AppError(409, "slot_unavailable", "That slot is not available")
    row = SlotReservation(
        tenant_id=doctor.tenant_id,
        clinic_id=clinic.id,
        doctor_id=doctor.id,
        start_at=match.start_at,
        end_at=match.end_at,
        consultation_type=ctype,
        status=status,
        held_until=_now() + timedelta(minutes=get_settings().slot_hold_minutes) if status == "held" else None,
        patient_id=patient_id,
        created_by=created_by,
    )
    db.add(row)
    try:
        db.flush()  # the exclusion constraint is the final arbiter between concurrent requests
    except IntegrityError as e:
        db.rollback()
        if "ex_reservation_overlap" in str(e.orig):
            raise AppError(409, "slot_taken", "That slot was just taken") from e
        raise
    return row


def hold(db: Session, p: Principal, data: ReserveIn) -> dict[str, Any]:
    tenant_id = _need_tenant(p)
    if not p.can(Perm.BOOKING_RESERVE, data.clinic_id):
        raise not_found("Clinic")
    doctor = get_doctor(db, tenant_id, data.doctor_id)
    clinic = get_clinic(db, tenant_id, data.clinic_id)
    if data.patient_id:
        _patient_at_clinic(db, clinic.id, data.patient_id)
    try:
        row = reserve_slot(
            db,
            doctor,
            clinic,
            data.start_at,
            data.consultation_type,
            status="held",
            patient_id=data.patient_id,
            created_by=p.user.id,
        )
    except AppError:
        db.commit()  # keep lazily expired holds
        raise
    db.commit()
    return render_reservation(row)


def _get_reservation(db: Session, p: Principal, rid: uuid.UUID) -> SlotReservation:
    r = db.scalar(
        select(SlotReservation).where(SlotReservation.id == rid, SlotReservation.tenant_id == _need_tenant(p))
    )
    if r is None or not p.can(Perm.BOOKING_RESERVE, r.clinic_id):
        raise not_found("Reservation")
    return r


def confirm(db: Session, p: Principal, rid: uuid.UUID, patient_id: uuid.UUID | None) -> dict[str, Any]:
    r = _get_reservation(db, p, rid)
    if r.status == "booked":
        return render_reservation(r)  # idempotent
    if r.status != "held" or (r.held_until and r.held_until <= _now()):
        if r.status == "held":
            r.status = "expired"
            db.commit()
        raise AppError(409, "hold_expired", "The hold is no longer valid; choose the slot again")
    if patient_id:
        _patient_at_clinic(db, r.clinic_id, patient_id)
        r.patient_id = patient_id
    if r.patient_id is None:
        raise AppError(422, "patient_required", "A patient is needed to confirm")
    r.status, r.held_until = "booked", None
    _audit(db, p, "reservation.confirm", "reservation", r.id, r.tenant_id, doctor_id=str(r.doctor_id))
    db.commit()
    return render_reservation(r)


def release(db: Session, p: Principal, rid: uuid.UUID) -> dict[str, Any]:
    r = _get_reservation(db, p, rid)
    if r.status in ACTIVE:
        r.status = "released"
        _audit(db, p, "reservation.release", "reservation", r.id, r.tenant_id)
        db.commit()
    return render_reservation(r)


def list_reservations(
    db: Session,
    p: Principal,
    clinic_id: uuid.UUID | None,
    doctor_id: uuid.UUID | None,
    lo: date | None,
    hi: date | None,
    needs_attention: bool | None,
) -> list[dict[str, Any]]:
    expire_holds(db)
    db.commit()
    q = select(SlotReservation).where(
        SlotReservation.tenant_id == _need_tenant(p), SlotReservation.status.in_(ACTIVE)
    )
    scope = p.accessible_clinic_ids(Perm.BOOKING_RESERVE)
    if scope is not None:
        q = q.where(SlotReservation.clinic_id.in_(scope))
    if clinic_id:
        q = q.where(SlotReservation.clinic_id == clinic_id)
    if doctor_id:
        q = q.where(SlotReservation.doctor_id == doctor_id)
    if lo:
        q = q.where(SlotReservation.end_at >= datetime.combine(lo, time(0), tzinfo=UTC) - timedelta(days=1))
    if hi:
        q = q.where(SlotReservation.start_at <= datetime.combine(hi, time(0), tzinfo=UTC) + timedelta(days=2))
    if needs_attention is not None:
        q = q.where(SlotReservation.needs_attention == needs_attention)
    return [render_reservation(r) for r in db.scalars(q.order_by(SlotReservation.start_at).limit(500))]
