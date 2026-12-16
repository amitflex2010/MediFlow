import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.errors import AppError, not_found
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.audit import service as audit
from app.modules.notifications import service, staff
from app.modules.notifications.models import Notification, NotificationPreference, NotificationTemplate
from app.modules.notifications.templates import EVENTS, unknown_fields
from app.modules.patients.models import ClinicRegistration, Patient
from app.modules.tenants.models import Clinic

router = APIRouter(tags=["notifications"])
me = Depends(get_principal)  # everyone has an inbox; every query is limited to their own rows
admin = Depends(require_perm(Perm.NOTIFY_MANAGE))


class InboxItem(BaseModel):
    id: uuid.UUID
    subject: str
    body: str
    link: str | None
    created_at: datetime
    read: bool


class Preferences(BaseModel):
    email_enabled: bool


class LogRow(BaseModel):
    id: uuid.UUID
    event: str
    patient_name: str
    destination: str
    status: str
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None


class TemplateOut(BaseModel):
    event: str
    label: str
    subject: str
    body: str
    fields: list[str]
    custom: bool


class TemplateIn(BaseModel):
    clinic_id: uuid.UUID
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=2000)


class SettingsOut(BaseModel):
    no_show_followup: bool
    new_registrations: bool
    daily_summary: bool
    failed_alert: bool


class SettingsIn(BaseModel):
    """Only what is given changes."""

    clinic_id: uuid.UUID
    no_show_followup: bool | None = None
    new_registrations: bool | None = None
    daily_summary: bool | None = None
    failed_alert: bool | None = None


class AnnouncementIn(BaseModel):
    clinic_id: uuid.UUID
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=10, max_length=2000)
    idempotency_key: str = Field(min_length=8, max_length=64)


class AnnouncementOut(BaseModel):
    patients: int
    messages: int


# ---------------- the patient's inbox ----------------


def _mine(p: Principal):
    return (Notification.user_id == p.user.id, Notification.channel == "in_app")


@router.get("/me/notifications", response_model=list[InboxItem])
def inbox(p: Principal = me, db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Notification).where(*_mine(p)).order_by(Notification.created_at.desc()).limit(100)
    )
    return [
        InboxItem(
            id=n.id,
            subject=n.subject,
            body=n.body,
            link=n.link,
            created_at=n.created_at,
            read=n.read_at is not None,
        )
        for n in rows
    ]


@router.get("/me/notifications/unread")
def unread(p: Principal = me, db: Session = Depends(get_db)) -> dict[str, int]:
    stmt = select(func.count()).select_from(Notification).where(*_mine(p), Notification.read_at.is_(None))
    return {"count": db.scalar(stmt) or 0}


@router.post("/me/notifications/read", status_code=204)
def mark_read(id: uuid.UUID | None = None, p: Principal = me, db: Session = Depends(get_db)) -> None:
    """One message, or everything when no id is given."""
    stmt = update(Notification).where(*_mine(p), Notification.read_at.is_(None)).values(read_at=func.now())
    db.execute(
        stmt.where(Notification.id == id) if id else stmt, execution_options={"synchronize_session": False}
    )
    db.commit()


@router.get("/me/notification-preferences", response_model=Preferences)
def get_preferences(p: Principal = me, db: Session = Depends(get_db)):
    return Preferences(email_enabled=service.email_enabled(db, p.user.id))


@router.put("/me/notification-preferences", response_model=Preferences)
def save_preferences(data: Preferences, p: Principal = me, db: Session = Depends(get_db)):
    row = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == p.user.id))
    if row is None:
        row = NotificationPreference(user_id=p.user.id)
        db.add(row)
    row.email_enabled = data.email_enabled
    if not data.email_enabled:  # also stop what is already queued
        db.execute(
            update(Notification)
            .where(
                Notification.user_id == p.user.id,
                Notification.channel == "email",
                Notification.status == "pending",
            )
            .values(status="cancelled")
        )
    db.commit()
    return data


# ---------------- clinic admin ----------------


def _clinic(db: Session, p: Principal, clinic_id: uuid.UUID) -> Clinic:
    clinic = db.get(Clinic, clinic_id)
    if clinic is None or clinic.tenant_id != p.tenant_id or not p.can(Perm.NOTIFY_MANAGE, clinic.id):
        raise not_found("Clinic")
    return clinic


def _log(db: Session, p: Principal, action: str, clinic: Clinic, details: dict) -> None:
    audit.record(
        db,
        action=action,
        resource_type="clinic",
        resource_id=clinic.id,
        actor_user_id=p.user.id,
        tenant_id=clinic.tenant_id,
        details=details,
    )


@router.get("/notifications", response_model=list[LogRow])
def delivery_log(
    clinic_id: uuid.UUID,
    status: str | None = Query(None, pattern="^(pending|sent|failed|cancelled)$"),
    p: Principal = admin,
    db: Session = Depends(get_db),
):
    _clinic(db, p, clinic_id)
    stmt = (
        select(Notification, Patient)
        .outerjoin(Patient, Patient.id == Notification.patient_id)
        .where(Notification.clinic_id == clinic_id, Notification.channel == "email")
    )
    if status:
        stmt = stmt.where(Notification.status == status)
    rows = db.execute(stmt.order_by(Notification.created_at.desc()).limit(200))
    return [
        LogRow(
            id=n.id,
            event=n.event,
            patient_name=" ".join(x for x in (patient.first_name, patient.last_name) if x)
            if patient
            else "Staff",
            destination=n.destination or "",
            status=n.status,
            attempts=n.attempts,
            last_error=n.last_error,
            created_at=n.created_at,
            sent_at=n.sent_at,
        )
        for n, patient in rows
    ]


@router.post("/notifications/{notification_id}/retry", status_code=204)
def retry(notification_id: uuid.UUID, p: Principal = admin, db: Session = Depends(get_db)) -> None:
    n = db.get(Notification, notification_id, with_for_update=True)
    if n is None or n.tenant_id != p.tenant_id or not p.can(Perm.NOTIFY_MANAGE, n.clinic_id):
        raise not_found("Message")
    if n.status != "failed":
        raise AppError(409, "not_failed", "Only a failed message can be sent again")
    n.status, n.attempts, n.next_attempt_at = "pending", 0, datetime.now(UTC)
    _log(db, p, "notification.retry", _clinic(db, p, n.clinic_id), {"message": str(n.id)})
    db.commit()


@router.get("/notification-templates", response_model=list[TemplateOut])
def list_templates(clinic_id: uuid.UUID, p: Principal = admin, db: Session = Depends(get_db)):
    _clinic(db, p, clinic_id)
    own = {
        t.event: t
        for t in db.scalars(select(NotificationTemplate).where(NotificationTemplate.clinic_id == clinic_id))
    }
    return [
        TemplateOut(
            event=key,
            label=e.label,
            subject=own[key].subject if key in own else e.subject,
            body=own[key].body if key in own else e.body,
            fields=list(e.fields),
            custom=key in own,
        )
        for key, e in EVENTS.items()
    ]


def _template(db: Session, clinic_id: uuid.UUID, event: str) -> NotificationTemplate | None:
    return db.scalar(
        select(NotificationTemplate).where(
            NotificationTemplate.clinic_id == clinic_id, NotificationTemplate.event == event
        )
    )


@router.put("/notification-templates/{event}", status_code=204)
def save_template(event: str, data: TemplateIn, p: Principal = admin, db: Session = Depends(get_db)) -> None:
    clinic = _clinic(db, p, data.clinic_id)
    if event not in EVENTS:
        raise not_found("Template")
    unknown = unknown_fields(data.subject + data.body, EVENTS[event].fields)
    if unknown:
        raise AppError(422, "unknown_placeholder", "Unknown placeholder: " + ", ".join(unknown))
    row = _template(db, clinic.id, event)
    if row is None:
        row = NotificationTemplate(clinic_id=clinic.id, event=event)
        db.add(row)
    row.subject, row.body = data.subject.strip(), data.body.strip()
    _log(db, p, "notification.template", clinic, {"event": event})
    db.commit()


@router.delete("/notification-templates/{event}", status_code=204)
def reset_template(
    event: str, clinic_id: uuid.UUID, p: Principal = admin, db: Session = Depends(get_db)
) -> None:
    clinic = _clinic(db, p, clinic_id)
    row = _template(db, clinic.id, event)
    if row is not None:
        db.delete(row)
        _log(db, p, "notification.template_reset", clinic, {"event": event})
        db.commit()


@router.get("/notification-settings", response_model=SettingsOut)
def get_settings(clinic_id: uuid.UUID, p: Principal = admin, db: Session = Depends(get_db)):
    return _settings(db, _clinic(db, p, clinic_id))


@router.put("/notification-settings", response_model=SettingsOut)
def save_settings(data: SettingsIn, p: Principal = admin, db: Session = Depends(get_db)):
    clinic = _clinic(db, p, data.clinic_id)
    changes = data.model_dump(exclude={"clinic_id"}, exclude_none=True)
    if "no_show_followup" in changes:
        old = (clinic.settings or {}).get("notifications", {})
        notifications = {**old, "no_show_followup": changes["no_show_followup"]}
        clinic.settings = {**(clinic.settings or {}), "notifications": notifications}
    for kind in staff.KINDS:
        if kind in changes:
            staff.set_enabled(db, clinic.id, kind, changes[kind], datetime.now(UTC))
    _log(db, p, "notification.settings", clinic, changes)
    db.commit()
    return _settings(db, clinic)


def _settings(db: Session, clinic: Clinic) -> SettingsOut:
    return SettingsOut(no_show_followup=service.no_show_enabled(clinic), **staff.enabled(db, clinic.id))


@router.post("/announcements", response_model=AnnouncementOut, status_code=201)
def announce(data: AnnouncementIn, p: Principal = admin, db: Session = Depends(get_db)):
    """To every patient registered at the clinic. Sending the same key again adds nothing."""
    clinic = _clinic(db, p, data.clinic_id)
    patients = db.scalars(
        select(Patient)
        .join(ClinicRegistration, ClinicRegistration.patient_id == Patient.id)
        .where(ClinicRegistration.clinic_id == clinic.id)
    ).all()
    made = 0
    seen: set[object] = set()
    for patient in patients:
        who = patient.owner_user_id or (patient.email or "").lower() or patient.id
        if who in seen:  # one announcement per family account, not one per member
            continue
        seen.add(who)
        made += service.deliver(
            db,
            clinic=clinic,
            patient=patient,
            event="announcement",
            key=data.idempotency_key,
            subject=data.subject.strip(),
            body=data.body.strip(),
            link=None,
        )
    _log(db, p, "notification.announcement", clinic, {"subject": data.subject[:80], "messages": made})
    db.commit()
    return AnnouncementOut(patients=len(seen), messages=made)
