"""Who has opened a patient's records, for the patient."""

import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent
from app.modules.identity.models import User
from app.modules.patients import service as patients
from app.modules.records.schemas import AccessEntry
from app.modules.tenants.models import Clinic

ACTIONS = {
    "chart.view": "Opened the patient chart",
    "timeline.view": "Opened the timeline",
    "records.view": "Viewed clinical entries",
    "report.list": "Viewed the list of reports",
    "report.view": "Viewed a report",
    "report.download": "Opened a report file",
    "ai.summary": "Used AI to summarise records",
    "ai.note_draft": "Used AI to draft notes",
    "ai.lab_extraction": "Used AI to read a report",
    "ai.agent_history": "Read records through an AI agent",
}


def history(db: Session, user: User, patient_id: uuid.UUID) -> list[AccessEntry]:
    patient = patients.get_records(db, user, patient_id)
    rows = db.execute(
        select(AuditEvent, User.full_name)
        .join(User, User.id == AuditEvent.actor_user_id)
        .where(
            AuditEvent.action.in_(ACTIONS),
            AuditEvent.actor_user_id != patient.owner_user_id
            if patient.owner_user_id
            else AuditEvent.actor_user_id.is_not(None),
            or_(
                and_(AuditEvent.resource_type == "patient", AuditEvent.resource_id == str(patient.id)),
                and_(
                    AuditEvent.resource_type == "report",
                    AuditEvent.details["patient_id"].astext == str(patient.id),
                ),
            ),
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(200)
    ).all()
    names: dict[str, str | None] = {}
    out = []
    for event, who in rows:
        cid = (event.details or {}).get("clinic_id")
        if cid and cid not in names:
            names[cid] = db.scalar(select(Clinic.name).where(Clinic.id == uuid.UUID(cid)))
        out.append(
            AccessEntry(
                at=event.created_at,
                who=who,
                clinic=names.get(cid) if cid else None,
                action=ACTIONS[event.action],
            )
        )
    return out
