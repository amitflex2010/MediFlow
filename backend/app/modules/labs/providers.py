"""Lab and diagnostic reports as chart entries."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.identity.models import User
from app.modules.labs.models import Report, ReportResult
from app.modules.records.schemas import Author, ChartEntry, Source
from app.modules.tenants.models import Clinic, Tenant

SOURCE_LABEL = {
    "clinic": "uploaded by the clinic",
    "external_lab": "external lab",
    "patient": "uploaded by the patient",
}


def reports(db: Session, patient_id: uuid.UUID) -> list[tuple[uuid.UUID, ChartEntry]]:
    rows = db.execute(
        select(Report, Clinic, Tenant.name, User.full_name)
        .join(Clinic, Clinic.id == Report.clinic_id)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .join(User, User.id == Report.uploaded_by)
        .where(Report.patient_id == patient_id, Report.error_marked_at.is_(None))
        .order_by(Report.report_date.desc())
        .limit(200)
    ).all()
    out = []
    for r, clinic, org, name in rows:
        abnormal = db.scalar(
            select(func.count())
            .select_from(ReportResult)
            .where(
                ReportResult.report_id == r.id,
                ReportResult.voided_at.is_(None),
                ReportResult.flag.in_(("low", "high", "abnormal")),
            )
        )
        summary = SOURCE_LABEL[r.source] + (f" · {r.lab_name}" if r.lab_name else "")
        if abnormal:
            summary += f" · {abnormal} value(s) outside range"
        out.append(
            (
                clinic.id,
                ChartEntry(
                    id=r.id,
                    kind="report",
                    occurred_at=r.created_at,
                    title=f"{r.title} ({r.report_date.isoformat()})",
                    summary=summary,
                    source=Source(type="clinic", label=clinic.name, clinic_id=clinic.id, organisation=org),
                    author=Author(user_id=r.uploaded_by, name=name),
                    via_consent=False,
                ),
            )
        )
    return out
