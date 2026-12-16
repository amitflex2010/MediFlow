"""The patient assistant. A model may sort a question into topics; the app writes every word of the answer."""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.ai import context, prompts, providers
from app.modules.ai.models import AiClinicSetting, AiConsent
from app.modules.ai.schemas import (
    AssistantIn,
    AssistantOut,
    AssistantReply,
    AssistantStatus,
    Topic,
    TopicAnswer,
)
from app.modules.audit import service as audit
from app.modules.audit.models import AuditEvent
from app.modules.identity.models import User
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.records import dashboard
from app.modules.records.schemas import DashboardAppointment, DashboardOut

log = logging.getLogger(__name__)

HOURLY_LIMIT = 20
ACTION = "ai.assistant"
URGENT = (
    "If this is an emergency, or you might hurt yourself, call your local emergency number (112 in India) "
    "or go to the nearest hospital now. Do not wait for an appointment."
)
MEDICAL = (
    "I can't answer questions about symptoms, medicines, doses or what a result means. "
    "A doctor needs to do that."
)
CLOSED = "This person is now an adult, so their medical records are no longer shown here."


def _typed_blocker(db: Session, patient: Patient) -> tuple[str, str] | None:
    """Why typed questions are not possible for this profile, or None."""
    if providers.get_provider() is None:
        return "ai_unavailable", "Typed questions are not set up. Choose a topic instead."
    allowed = db.scalar(
        select(AiConsent.id)
        .join(AiClinicSetting, AiClinicSetting.clinic_id == AiConsent.clinic_id)
        .where(AiConsent.patient_id == patient.id, AiConsent.granted, AiClinicSetting.enabled)
        .limit(1)
    )
    if allowed is None or not patients.records_open(patient):  # a parent's yes ends at 18
        return (
            "ai_consent_missing",
            "To type questions, allow AI assistance for a clinic under Record sharing. "
            "The topics work without it.",
        )
    return None


def status(db: Session, user: User, patient_id: uuid.UUID) -> AssistantStatus:
    patient = patients.get_own(db, user, patient_id)
    blocker = _typed_blocker(db, patient)
    return AssistantStatus(typed_questions=blocker is None, reason=blocker[1] if blocker else None)


def _classify(db: Session, user: User, patient: Patient, question: str) -> list[Topic]:
    if blocker := _typed_blocker(db, patient):
        code, message = blocker
        raise AppError(503 if code == "ai_unavailable" else 409, code, message)
    provider = providers.get_provider()
    assert provider is not None
    db.execute(select(User.id).where(User.id == user.id).with_for_update())  # one count at a time
    since = datetime.now(UTC) - timedelta(hours=1)
    asked = db.scalar(
        select(func.count())
        .select_from(AuditEvent)
        .where(
            AuditEvent.actor_user_id == user.id, AuditEvent.action == ACTION, AuditEvent.created_at > since
        )
    )
    if (asked or 0) >= HOURLY_LIMIT:
        raise AppError(429, "too_many_questions", "Too many questions for now. Choose a topic instead.")
    for profile in patients.list_own(db, user):  # family names are identifiers too
        question = context.redact(question, profile)
    audit.record(db, action=ACTION, resource_type="patient", resource_id=patient.id, actor_user_id=user.id)
    db.commit()  # counted even if the call fails, and nothing stays locked while it runs
    try:
        reply = provider.ask(prompts.ASSISTANT, f"<data>\n{question}\n</data>", None, TopicAnswer)
    except providers.ProviderError as e:
        log.info("ai assistant outcome=failed error=%s", e.code)
        raise AppError(
            502, "ai_failed", "The question could not be read just now. Choose a topic instead."
        ) from e
    topics = TopicAnswer.model_validate(reply.answer.model_dump()).topics
    log.info(
        "ai assistant outcome=ok topics=%s in=%s out=%s",
        ",".join(topics),
        reply.input_tokens,
        reply.output_tokens,
    )
    return topics


def _when(a: DashboardAppointment) -> str:
    local = a.start_at.astimezone(ZoneInfo(a.timezone))
    waiting = " (waiting for the clinic to confirm)" if a.status == "requested" else ""
    return f"{local:%d %b %Y, %I:%M %p} with {a.doctor_name}, {a.clinic_name}{waiting}"


def _reply(db: Session, user: User, patient: Patient, home: DashboardOut, topic: Topic) -> AssistantReply:
    if topic == "urgent":
        return AssistantReply(topic=topic, text=URGENT)
    if topic == "medical":
        return AssistantReply(topic=topic, text=MEDICAL, link="/book")
    if topic == "appointment":
        items = [_when(a) for a in home.upcoming]
        items += [
            f"Follow-up due {f.due:%d %b %Y} with {f.doctor_name}, {f.clinic_name} (not yet booked)"
            for f in home.follow_ups
        ]
        text = "Your coming appointments:" if home.upcoming else "You have no coming appointment."
        return AssistantReply(topic=topic, text=text, items=items, link="/my/appointments")
    if topic == "bill":
        items = [a.text for a in home.actions if a.link == "/my/bills"]
        text = "Bills still to pay:" if items else "You have no bill waiting to be paid."
        return AssistantReply(topic=topic, text=text, items=items, link="/my/bills")
    if topic in ("prescription", "report"):
        link = "/my/prescriptions" if topic == "prescription" else "/my/reports"
        if not home.records_open:
            return AssistantReply(topic=topic, text=CLOSED)
        found = home.prescriptions if topic == "prescription" else home.reports
        items = [f"{r.title}, {r.at:%d %b %Y}, {r.clinic_name}" for r in found]
        if topic == "report":
            items += [a.text for a in home.actions if a.link == "/my/reports"]
        name = "prescriptions" if topic == "prescription" else "reports"
        text = f"Your latest {name}:" if items else f"There are no {name} here yet."
        return AssistantReply(topic=topic, text=text, items=items, link=link)
    phones = [f"{c.name}: {c.phone}" for c, _ in patients.own_clinics(db, user, patient.id) if c.phone]
    return AssistantReply(
        topic="other",
        text="I can help with appointments, prescriptions, reports and bills. "
        "For anything else, please contact your clinic.",
        items=phones,
    )


def ask(db: Session, user: User, patient_id: uuid.UUID, data: AssistantIn) -> AssistantOut:
    patient = patients.get_own(db, user, patient_id)
    topics = [data.topic] if data.topic else _classify(db, user, patient, data.question or "")
    ordered = sorted(dict.fromkeys(topics), key=lambda t: (t != "urgent", t != "medical"))
    if len(ordered) > 1:
        ordered = [t for t in ordered if t != "other"]
    home = dashboard.for_patient(db, user, patient.id)
    return AssistantOut(
        for_name=f"{patient.first_name} {patient.last_name or ''}".strip(),
        replies=[_reply(db, user, patient, home, t) for t in ordered[:3] or ["other"]],
    )
