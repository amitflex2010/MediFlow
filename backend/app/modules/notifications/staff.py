"""Scheduled notices to a clinic's admins and reception: counts only, off until a clinic asks."""

import logging
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.appointments.models import Appointment
from app.modules.identity.models import Membership, User
from app.modules.notifications import service
from app.modules.notifications.models import Notification, StaffNoticeSetting
from app.modules.patients.models import ClinicRegistration
from app.modules.tenants.models import Clinic

log = logging.getLogger(__name__)

KINDS = ("new_registrations", "daily_summary", "failed_alert")
EVERY = timedelta(hours=1)
SETTLE = timedelta(minutes=1)  # leaves time for a transaction that is still committing
SUMMARY_HOUR = 20


def enabled(db: Session, clinic_id: uuid.UUID) -> dict[str, bool]:
    on = set(
        db.scalars(
            select(StaffNoticeSetting.kind).where(
                StaffNoticeSetting.clinic_id == clinic_id, StaffNoticeSetting.enabled
            )
        )
    )
    return {kind: kind in on for kind in KINDS}


def set_enabled(db: Session, clinic_id: uuid.UUID, kind: str, on: bool, now: datetime) -> None:
    row = db.scalar(
        select(StaffNoticeSetting)
        .where(StaffNoticeSetting.clinic_id == clinic_id, StaffNoticeSetting.kind == kind)
        .with_for_update()
    )
    if row is None:
        row = StaffNoticeSetting(clinic_id=clinic_id, kind=kind, enabled=False, covered_until=now)
        db.add(row)
    if on and not row.enabled:
        row.covered_until = now  # what happened while it was off is not reported
    row.enabled = on


def _recipients(db: Session, clinic: Clinic) -> list[tuple[User, str]]:
    rows = db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(
            User.tenant_id == clinic.tenant_id,
            User.status == "active",
            Membership.role.in_(("clinic_admin", "receptionist")),
            or_(Membership.clinic_id == clinic.id, Membership.clinic_id.is_(None)),
        )
    ).all()
    found: dict[uuid.UUID, tuple[User, str]] = {}
    for user, role in rows:
        if user.id not in found or role == "clinic_admin":
            found[user.id] = (user, role)
    return list(found.values())


def _send(db: Session, clinic: Clinic, kind: str, period: str, subject: str, body: str) -> None:
    for user, role in _recipients(db, clinic):
        # only an admin can open the delivery log
        link = "/messages" if kind == "failed_alert" and role == "clinic_admin" else None
        rows = [{"channel": "in_app", "status": "sent", "body": body}]
        if service.email_enabled(db, user.id):
            lines = [body]
            if link:
                lines.append(f"Sign in to see them: {get_settings().app_url.rstrip('/')}{link}")
            lines.append(clinic.name)
            rows.append(
                {
                    "channel": "email",
                    "status": "pending",
                    "destination": user.email,
                    "body": "\n\n".join(lines),
                }
            )
        for row in rows:
            db.execute(
                insert(Notification)
                .values(
                    tenant_id=clinic.tenant_id,
                    clinic_id=clinic.id,
                    user_id=user.id,
                    event=f"staff_{kind}",
                    subject=f"{clinic.name}: {subject}"[:200],
                    link=link,
                    dedupe_key=f"{clinic.id}:{kind}:{period}:{user.id}:{row['channel']}",
                    **row,
                )
                .on_conflict_do_nothing(constraint="uq_notification_key")
            )


def _count(db: Session, model: type, *where: object) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0  # type: ignore[arg-type]


def _registered(db: Session, clinic: Clinic, since: datetime, upto: datetime) -> int:
    at = ClinicRegistration.created_at
    return _count(db, ClinicRegistration, ClinicRegistration.clinic_id == clinic.id, at > since, at <= upto)


def _summary(db: Session, clinic: Clinic, row: StaffNoticeSetting, now: datetime) -> None:
    local = now.astimezone(ZoneInfo(clinic.timezone))
    due = datetime.combine(local.date(), time(SUMMARY_HOUR), local.tzinfo)
    if local < due or row.covered_until >= due:
        return
    start = datetime.combine(local.date(), time(), local.tzinfo)
    by_status: dict[str, int] = {
        status: n
        for status, n in db.execute(
            select(Appointment.status, func.count())
            .where(
                Appointment.clinic_id == clinic.id,
                Appointment.start_at >= start,
                Appointment.start_at < start + timedelta(days=1),
            )
            .group_by(Appointment.status)
        )
    }
    total, new = sum(by_status.values()), _registered(db, clinic, start, now)
    if total or new:
        body = (
            f"Appointments today: {total}\n"
            f"Completed: {by_status.get('completed', 0)}\n"
            f"Did not attend: {by_status.get('no_show', 0)}\n"
            f"Cancelled: {by_status.get('cancelled', 0)}\n"
            f"New patient registrations: {new}"
        )
        day = f"{local.day} {local:%b %Y}"
        _send(db, clinic, "daily_summary", str(local.date()), f"summary for {day}", body)
    row.covered_until = now


def _hourly(db: Session, clinic: Clinic, row: StaffNoticeSetting, now: datetime) -> None:
    if now - row.covered_until < EVERY:
        return
    since, upto = row.covered_until, now - SETTLE
    if row.kind == "new_registrations":
        n = _registered(db, clinic, since, upto)
        subject, body = "new patient registrations", f"New patient registrations: {n}"
    else:
        n = _count(
            db,
            Notification,
            Notification.clinic_id == clinic.id,
            Notification.patient_id.is_not(None),  # never our own notices
            Notification.failed_at > since,
            Notification.failed_at <= upto,
        )
        subject = "emails to patients failed"
        body = f"Emails to patients that could not be delivered: {n}"
    if n:
        _send(db, clinic, row.kind, since.isoformat(), subject, body)
    row.covered_until = upto


def schedule(db: Session, now: datetime) -> None:
    """Each switch runs in its own transaction, so one fault does not hold back the others."""
    due = db.scalars(
        select(StaffNoticeSetting.id)
        .join(Clinic, Clinic.id == StaffNoticeSetting.clinic_id)
        .where(StaffNoticeSetting.enabled, Clinic.status == "active")
    ).all()
    for setting_id in due:
        try:
            row = db.scalar(
                select(StaffNoticeSetting)
                .where(StaffNoticeSetting.id == setting_id, StaffNoticeSetting.enabled)
                .with_for_update(skip_locked=True)  # another worker has it
            )
            if row is not None:
                clinic = db.get(Clinic, row.clinic_id)
                assert clinic is not None
                (_summary if row.kind == "daily_summary" else _hourly)(db, clinic, row, now)
            db.commit()
        except Exception:
            db.rollback()
            log.exception("could not prepare staff notice %s", setting_id)
