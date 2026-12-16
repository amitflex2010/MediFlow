"""Patients correcting or withdrawing their own uploads. The file never changes."""

import uuid
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.audit import service as audit
from app.modules.identity.models import User
from app.modules.labs import service
from app.modules.labs.models import Report, ReportMetadataChange
from app.modules.labs.schemas import DocumentChange, DocumentUpdate, ReportOut
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.tenants.models import Clinic

FIELDS = ("title", "report_date", "category", "description", "lab_name")


def _own_document(db: Session, user: User, report_id: uuid.UUID) -> Report:
    r = db.scalar(
        select(Report)
        .join(Patient, Patient.id == Report.patient_id)
        .where(
            Report.id == report_id,
            Patient.owner_user_id == user.id,
            Report.source == "patient",
            Report.withdrawn_at.is_(None),
            Report.error_marked_at.is_(None),
        )
        .with_for_update(of=Report)
    )
    if r is None:
        raise not_found("Document")
    patients.get_records(db, user, r.patient_id)
    return r


def _snapshot(r: Report) -> dict[str, str | None]:
    values = {f: getattr(r, f) for f in FIELDS}
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in values.items()}


def _audit(db: Session, r: Report, user: User, action: str) -> None:
    audit.record(
        db,
        action=action,
        resource_type="report",
        resource_id=r.id,
        actor_user_id=user.id,
        tenant_id=r.tenant_id,
        details={"patient_id": str(r.patient_id)},
    )


def update(db: Session, user: User, report_id: uuid.UUID, data: DocumentUpdate) -> ReportOut:
    r = _own_document(db, user, report_id)
    clinic = db.get(Clinic, r.clinic_id)
    assert clinic is not None
    if data.report_date > datetime.now(UTC).astimezone(ZoneInfo(clinic.timezone)).date():
        raise AppError(422, "validation_error", "The date cannot be in the future")
    new = {
        "title": data.title.strip(),
        "report_date": data.report_date,
        "category": data.category,
        "description": (data.description or "").strip() or None,
        "lab_name": (data.lab_name or "").strip() or None,
    }
    if any(getattr(r, k) != v for k, v in new.items()):
        db.add(ReportMetadataChange(report_id=r.id, changed_by=user.id, previous=_snapshot(r)))
        for k, v in new.items():
            setattr(r, k, v)
        _audit(db, r, user, "document.update")
        db.commit()
    return service.report_out(db, r, doctor_view=False, via_consent=False)


def withdraw(db: Session, user: User, report_id: uuid.UUID) -> None:
    r = _own_document(db, user, report_id)
    r.withdrawn_at, r.withdrawn_by = datetime.now(UTC), user.id
    _audit(db, r, user, "document.withdraw")
    db.commit()


def history(db: Session, user: User, report_id: uuid.UUID) -> list[DocumentChange]:
    r = _own_document(db, user, report_id)
    rows = db.scalars(
        select(ReportMetadataChange)
        .where(ReportMetadataChange.report_id == r.id)
        .order_by(ReportMetadataChange.created_at.desc())
    )
    return [DocumentChange(changed_at=x.created_at, previous=x.previous) for x in rows]
