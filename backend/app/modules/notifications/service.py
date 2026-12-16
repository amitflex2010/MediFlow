"""Turning events into messages. Callers commit; a failure here never undoes their work."""

import logging
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.appointments.models import Appointment
from app.modules.doctors.models import DoctorProfile
from app.modules.identity.models import User
from app.modules.notifications.models import Notification, NotificationPreference, NotificationTemplate
from app.modules.notifications.templates import EVENTS, render
from app.modules.patients.models import Patient
from app.modules.patients.service import records_open
from app.modules.tenants.models import Clinic

log = logging.getLogger(__name__)


def when_text(at: datetime, clinic: Clinic) -> str:
    local = at.astimezone(ZoneInfo(clinic.timezone))
    return f"{local:%a} {local.day} {local:%b %Y}, {local:%I:%M %p}".replace(", 0", ", ")


def email_enabled(db: Session, user_id: uuid.UUID) -> bool:
    on = db.scalar(
        select(NotificationPreference.email_enabled).where(NotificationPreference.user_id == user_id)
    )
    return on is not False


def recipients(db: Session, patient: Patient, clinical: bool) -> tuple[uuid.UUID | None, str | None]:
    """(account that sees it in-app, address to email it to)."""
    owner = db.get(User, patient.owner_user_id) if patient.owner_user_id else None
    own = patient.email.lower() if patient.email else None
    if clinical and not records_open(patient):
        return None, own if own and (owner is None or own != owner.email) else None
    if owner is None:
        return None, own
    return owner.id, owner.email if email_enabled(db, owner.id) else None


def deliver(
    db: Session,
    *,
    clinic: Clinic,
    patient: Patient,
    event: str,
    key: str,
    subject: str,
    body: str,
    link: str | None,
    email: bool = True,
    clinical: bool = False,
    appointment_id: uuid.UUID | None = None,
    event_at: datetime | None = None,
) -> int:
    """Stores the in-app and email messages for one event; repeats of the same key are ignored."""
    user_id, address = recipients(db, patient, clinical)
    rows: list[dict[str, Any]] = []
    if user_id:
        rows.append({"channel": "in_app", "user_id": user_id, "status": "sent", "body": body})
    if email and address:
        lines = [body]
        if patient.owner_user_id and link:
            lines.append(f"Sign in to see it: {get_settings().app_url.rstrip('/')}{link}")
        lines.append(clinic.name + (f", {clinic.phone}" if clinic.phone else ""))
        rows.append(
            {
                "channel": "email",
                "user_id": user_id,
                "destination": address,
                "status": "pending",
                "body": "\n\n".join(lines),
            }
        )
    made = 0
    for row in rows:
        stmt = insert(Notification).values(
            tenant_id=clinic.tenant_id,
            clinic_id=clinic.id,
            patient_id=patient.id,
            appointment_id=appointment_id,
            event=event,
            event_at=event_at,
            subject=subject[:200],
            link=link,
            dedupe_key=f"{clinic.id}:{event}:{key}:{patient.id}:{row['channel']}",
            **row,
        )
        new = stmt.on_conflict_do_nothing(constraint="uq_notification_key").returning(Notification.id)
        made += len(db.execute(new).all())
    return made


def wording(db: Session, clinic_id: uuid.UUID, event: str) -> tuple[str, str]:
    own = db.scalar(
        select(NotificationTemplate).where(
            NotificationTemplate.clinic_id == clinic_id, NotificationTemplate.event == event
        )
    )
    return (own.subject, own.body) if own else (EVENTS[event].subject, EVENTS[event].body)


def _emit(
    db: Session,
    event: str,
    *,
    clinic_id: uuid.UUID,
    patient_id: uuid.UUID,
    key: str,
    appointment: Appointment | None,
    values: dict[str, str],
) -> None:
    spec = EVENTS[event]
    clinic = db.get(Clinic, clinic_id)
    patient = db.get(Patient, patient_id)
    assert clinic is not None and patient is not None
    data = {"patient": patient.first_name, "clinic": clinic.name, **values}
    if appointment is not None:
        doctor = db.get(DoctorProfile, appointment.doctor_id)
        assert doctor is not None
        data.update(
            doctor=db.scalar(select(User.full_name).where(User.id == doctor.user_id)) or "the doctor",
            when=when_text(appointment.start_at, clinic),
            reference=appointment.reference,
        )
    subject, body = wording(db, clinic.id, event)
    deliver(
        db,
        clinic=clinic,
        patient=patient,
        event=event,
        key=key,
        subject=render(subject, data),
        body=render(body, data),
        link=spec.link,
        email=spec.email,
        clinical=spec.clinical,
        appointment_id=appointment.id if appointment else None,
        event_at=appointment.start_at if appointment else None,
    )


def emit(
    db: Session,
    event: str,
    *,
    clinic_id: uuid.UUID,
    patient_id: uuid.UUID,
    key: object,
    appointment: Appointment | None = None,
    **values: str,
) -> None:
    """Called inside the event's own transaction. A savepoint keeps any fault here away from it."""
    db.flush()  # the caller's own errors must surface as theirs
    try:
        with db.begin_nested():
            _emit(
                db,
                event,
                clinic_id=clinic_id,
                patient_id=patient_id,
                key=str(key),
                appointment=appointment,
                values=values,
            )
    except Exception:
        log.exception("could not queue %s notification", event)


def emit_visit(db: Session, event: str, a: Appointment, key: object = None) -> None:
    emit(
        db,
        event,
        clinic_id=a.clinic_id,
        patient_id=a.patient_id,
        key=key if key is not None else a.id,
        appointment=a,
    )


def no_show_enabled(clinic: Clinic) -> bool:
    return bool((clinic.settings or {}).get("notifications", {}).get("no_show_followup"))
