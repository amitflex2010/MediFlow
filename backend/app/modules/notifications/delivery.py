"""The worker's work: schedule what is due, then send what is pending."""

import logging
import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.appointments.models import Appointment
from app.modules.notifications import service, staff
from app.modules.notifications.models import Notification
from app.modules.prescriptions.models import Prescription
from app.modules.tenants.models import Clinic

log = logging.getLogger(__name__)

REMINDER_LEAD = timedelta(hours=24)
RETRY_MINUTES = (1, 5, 30, 120, 720)
FOLLOW_UP_HOUR = 9


class Transport(Protocol):
    def send(self, to: str, from_name: str, subject: str, body: str, message_id: str) -> None: ...


def _header(value: str) -> str:
    return " ".join(value.split())


class SmtpTransport:
    def send(self, to: str, from_name: str, subject: str, body: str, message_id: str) -> None:
        s = get_settings()
        if not s.smtp_host:
            raise RuntimeError("Email is not configured (SMTP_HOST is empty)")
        msg = EmailMessage()
        msg["From"] = formataddr((_header(from_name), s.smtp_from))
        msg["To"] = to
        msg["Subject"] = _header(subject)
        msg["Message-ID"] = f"<{message_id}@mediflow>"
        msg.set_content(body)
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_starttls:
                smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)


def schedule_reminders(db: Session, now: datetime) -> None:
    due = db.scalars(
        select(Appointment).where(
            Appointment.status == "confirmed",
            Appointment.start_at > now,
            Appointment.start_at <= now + REMINDER_LEAD,
            # booked or moved inside the last day: that message is reminder enough
            Appointment.updated_at <= Appointment.start_at - REMINDER_LEAD,
        )
    ).all()
    for a in due:
        service.emit_visit(db, "reminder", a, key=f"{a.id}:{a.start_at.isoformat()}")
    db.commit()


def schedule_follow_ups(db: Session, now: datetime) -> None:
    rows = db.execute(
        select(Prescription, Clinic)
        .join(Clinic, Clinic.id == Prescription.clinic_id)
        .where(
            Prescription.status == "issued",
            Prescription.follow_up_date.between(now.date(), now.date() + timedelta(days=2)),
        )
    ).all()
    for rx, clinic in rows:
        local = now.astimezone(ZoneInfo(clinic.timezone))
        if rx.follow_up_date != local.date() + timedelta(days=1) or local.hour < FOLLOW_UP_HOUR:
            continue
        booked = db.scalar(
            select(Appointment.id)
            .where(
                Appointment.patient_id == rx.patient_id,
                Appointment.doctor_id == rx.doctor_id,
                Appointment.status.in_(("requested", "confirmed")),
                Appointment.start_at > now,
            )
            .limit(1)
        )
        if booked is None:
            service.emit(
                db,
                "follow_up_due",
                clinic_id=rx.clinic_id,
                patient_id=rx.patient_id,
                key=f"{rx.series_id}:{rx.follow_up_date}",
                when=f"{rx.follow_up_date.day} {rx.follow_up_date:%b %Y}",
            )
    db.commit()


def _stale(db: Session, m: Notification) -> bool:
    if m.event != "reminder":
        return False
    a = db.get(Appointment, m.appointment_id)
    return a is None or a.status != "confirmed" or a.start_at != m.event_at


def send_due(db: Session, transport: Transport, now: datetime, limit: int = 50) -> int:
    """Sends pending messages one transaction at a time; several workers can run side by side.
    Delivery is at least once: a crash between sending and committing sends again."""
    sent = 0
    for _ in range(limit):
        m = db.scalar(
            select(Notification)
            .where(Notification.status == "pending", Notification.next_attempt_at <= now)
            .order_by(Notification.next_attempt_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if m is None:
            break
        if _stale(db, m):
            m.status = "cancelled"
            db.commit()
            continue
        clinic = db.get(Clinic, m.clinic_id)
        assert clinic is not None and m.destination is not None
        m.attempts += 1
        try:
            transport.send(m.destination, clinic.name, m.subject, m.body, str(m.id))
        except Exception as e:
            log.warning("notification %s attempt %d failed: %s", m.id, m.attempts, type(e).__name__)
            m.last_error = f"{type(e).__name__}: {e}"[:300]
            if m.attempts > len(RETRY_MINUTES):
                m.status, m.failed_at = "failed", now
            else:
                m.next_attempt_at = now + timedelta(minutes=RETRY_MINUTES[m.attempts - 1])
        else:
            m.status, m.sent_at, m.last_error = "sent", now, None
            sent += 1
        db.commit()
    db.commit()
    return sent


def tick(db: Session, transport: Transport, now: datetime | None = None) -> int:
    at = now or datetime.now(UTC)
    schedule_reminders(db, at)
    schedule_follow_ups(db, at)
    staff.schedule(db, at)
    return send_due(db, transport, now or datetime.now(UTC))  # includes what was just scheduled
