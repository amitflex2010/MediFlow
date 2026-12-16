"""Gates, requests and decisions.

Access is always the access the matching screen uses (chart, consultation, report); this module adds the
clinic switch and the patient's consent on top, and never writes clinical data except through the normal
services after a doctor accepts.
"""

import logging
import re
import time
import uuid
from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.ai import context, prompts, providers
from app.modules.ai.models import AiClinicSetting, AiConsent, AiOutput
from app.modules.ai.schemas import (
    AcceptIn,
    ClinicSettingIn,
    ClinicSettingOut,
    ConsentChoice,
    ConsentIn,
    ExtractionAnswer,
    NoteAnswer,
    NoteFields,
    OutputOut,
    Status,
    SummaryAnswer,
)
from app.modules.appointments.models import Appointment
from app.modules.audit import service as audit
from app.modules.consultations import service as consultations
from app.modules.consultations.schemas import ConsultationSave
from app.modules.identity.models import User
from app.modules.labs import service as labs
from app.modules.labs.models import Report
from app.modules.labs.schemas import ResultIn, ResultsIn
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.records import service as records
from app.modules.tenants import service as tenants
from app.modules.tenants.models import Clinic

log = logging.getLogger("mediflow.ai")


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------- switches ----------------


def _enabled(db: Session, clinic_id: uuid.UUID) -> bool:
    return bool(db.scalar(select(AiClinicSetting.enabled).where(AiClinicSetting.clinic_id == clinic_id)))


def _consented(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> bool:
    # A parent's yes ends when the child turns 18: they can no longer see the records or take it back.
    patient = db.get(Patient, patient_id)
    if patient is None or not patients.records_open(patient):
        return False
    return bool(
        db.scalar(
            select(AiConsent.granted).where(
                AiConsent.patient_id == patient_id, AiConsent.clinic_id == clinic_id
            )
        )
    )


def _status(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> Status:
    return Status(
        available=providers.get_provider() is not None,
        clinic_enabled=_enabled(db, clinic_id),
        patient_consented=_consented(db, patient_id, clinic_id),
    )


def _require_ai(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> providers.Provider:
    provider = providers.get_provider()
    if provider is None:
        raise AppError(503, "ai_unavailable", "AI assistance is not set up")
    if not _enabled(db, clinic_id):
        raise AppError(409, "ai_disabled", "AI assistance is switched off for this clinic")
    if not _consented(db, patient_id, clinic_id):
        raise AppError(409, "ai_consent_missing", "The patient has not allowed AI assistance at this clinic")
    return provider


def _clinic(db: Session, p: Principal, clinic_id: uuid.UUID) -> Clinic:
    if p.tenant_id is None:
        raise forbidden("This is for clinic administrators")
    clinic = tenants.get_clinic(db, p.tenant_id, clinic_id)  # 404 outside the organisation
    if not p.can(Perm.CLINIC_READ, clinic.id):
        raise not_found("Clinic")
    if not p.can(Perm.CLINIC_MANAGE, clinic.id):
        raise forbidden("This is for clinic administrators")
    return clinic


def clinic_setting(db: Session, p: Principal, clinic_id: uuid.UUID) -> ClinicSettingOut:
    _clinic(db, p, clinic_id)
    return ClinicSettingOut(
        clinic_id=clinic_id,
        enabled=_enabled(db, clinic_id),
        available=providers.get_provider() is not None,
        agents_enabled=bool(
            db.scalar(select(AiClinicSetting.agents_enabled).where(AiClinicSetting.clinic_id == clinic_id))
        ),
    )


def save_clinic_setting(db: Session, p: Principal, data: ClinicSettingIn) -> ClinicSettingOut:
    clinic = _clinic(db, p, data.clinic_id)
    row = db.scalar(select(AiClinicSetting).where(AiClinicSetting.clinic_id == clinic.id).with_for_update())
    if row is None:
        row = AiClinicSetting(
            tenant_id=clinic.tenant_id, clinic_id=clinic.id, enabled=False, agents_enabled=False
        )
        db.add(row)
    if data.enabled is not None:
        row.enabled = data.enabled
    if data.agents_enabled is not None:
        row.agents_enabled = data.agents_enabled
    row.updated_by, row.updated_at = p.user.id, _now()
    audit.record(
        db,
        action="ai.clinic_setting",
        resource_type="clinic",
        resource_id=clinic.id,
        actor_user_id=p.user.id,
        tenant_id=clinic.tenant_id,
        details=data.model_dump(exclude={"clinic_id"}, exclude_none=True),
    )
    db.commit()
    return clinic_setting(db, p, clinic.id)


def consent_choices(db: Session, user: User, patient_id: uuid.UUID) -> list[ConsentChoice]:
    """The patient's own clinics that use AI or agents, plus any they have allowed before."""
    patient = patients.get_records(db, user, patient_id)
    out = []
    for clinic, _ in patients.own_clinics(db, user, patient.id):
        setting = db.scalar(select(AiClinicSetting).where(AiClinicSetting.clinic_id == clinic.id))
        row = db.scalar(
            select(AiConsent).where(AiConsent.patient_id == patient.id, AiConsent.clinic_id == clinic.id)
        )
        choice = ConsentChoice(
            clinic_id=clinic.id,
            clinic_name=clinic.name,
            granted=bool(row and row.granted),
            ai_offered=bool(setting and setting.enabled),
            agents_granted=bool(row and row.agents_granted),
            agents_offered=bool(setting and setting.agents_enabled),
        )
        if choice.granted or choice.ai_offered or choice.agents_granted or choice.agents_offered:
            out.append(choice)
    return out


def set_consent(
    db: Session, user: User, patient_id: uuid.UUID, clinic_id: uuid.UUID, data: ConsentIn
) -> list[ConsentChoice]:
    patient = patients.get_records(db, user, patient_id)
    clinic = next((c for c, _ in patients.own_clinics(db, user, patient.id) if c.id == clinic_id), None)
    if clinic is None:
        raise not_found("Clinic")
    row = db.scalar(
        select(AiConsent)
        .where(AiConsent.patient_id == patient.id, AiConsent.clinic_id == clinic.id)
        .with_for_update()
    )
    if row is None:
        row = AiConsent(patient_id=patient.id, clinic_id=clinic.id, granted=False, agents_granted=False)
        db.add(row)
    row.updated_by, row.updated_at = user.id, _now()
    if data.granted is not None:
        row.granted = data.granted
    if data.agents is not None:
        row.agents_granted = data.agents
    if data.granted is False:  # undecided drafts go too
        db.execute(
            update(AiOutput)
            .where(
                AiOutput.patient_id == patient.id,
                AiOutput.clinic_id == clinic.id,
                AiOutput.status == "draft",
            )
            .values(status="rejected", content=None, input_note=None, decided_at=_now(), decided_by=user.id)
        )
    for value, name in ((data.granted, "ai.consent"), (data.agents, "ai.agent_consent")):
        if value is not None:
            audit.record(
                db,
                action=f"{name}_{'given' if value else 'withdrawn'}",
                resource_type="patient",
                resource_id=patient.id,
                actor_user_id=user.id,
                tenant_id=clinic.tenant_id,
                details={"clinic_id": str(clinic.id)},
            )
    db.commit()
    return consent_choices(db, user, patient.id)


# ---------------- access ----------------


def _chart(db: Session, p: Principal, appointment_id: uuid.UUID) -> tuple[Appointment, Patient]:
    a = records.require_appointment(db, p, appointment_id)
    patient = db.get(Patient, a.patient_id)
    assert patient is not None
    return a, patient


def _report(db: Session, p: Principal, report_id: uuid.UUID) -> tuple[Report, Patient, uuid.UUID]:
    """The report and the clinic the doctor is seeing it from."""
    r, viewer = labs.readable_report(db, p, report_id)
    if r.error_marked_at is not None:
        raise AppError(409, "entered_in_error", "This report was marked as entered in error")
    patient = db.get(Patient, r.patient_id)
    assert patient is not None
    return r, patient, viewer


def appointment_status(db: Session, p: Principal, appointment_id: uuid.UUID) -> Status:
    a, patient = _chart(db, p, appointment_id)
    return _status(db, patient.id, a.clinic_id)


def report_status(db: Session, p: Principal, report_id: uuid.UUID) -> Status:
    _, patient, viewer = _report(db, p, report_id)
    return _status(db, patient.id, viewer)


# ---------------- asking the model ----------------


def _ask(
    db: Session,
    provider: providers.Provider,
    row: AiOutput,
    instructions: str,
    text: str,
    file: providers.File | None,
    shape,
):
    """One call. The transaction is closed first so a slow model holds nothing open."""
    db.commit()
    started = time.monotonic()
    reply = None
    try:
        reply = provider.ask(instructions, f"<data>\n{text}\n</data>", file, shape)
    except providers.ProviderError as e:
        row.status, row.error_code = "failed", e.code
    row.latency_ms = int((time.monotonic() - started) * 1000)
    if reply is not None:
        row.model = reply.model[:60]
        row.input_tokens, row.output_tokens = reply.input_tokens, reply.output_tokens
    return reply


def _finish(db: Session, p: Principal, row: AiOutput) -> OutputOut:
    db.add(row)
    db.flush()
    audit.record(
        db,
        action=f"ai.{row.kind}",
        resource_type="patient",
        resource_id=row.patient_id,
        actor_user_id=p.user.id,
        tenant_id=row.tenant_id,
        details={"output_id": str(row.id), "clinic_id": str(row.clinic_id), "outcome": row.status},
    )
    db.commit()
    log.info(
        "ai request kind=%s output=%s outcome=%s error=%s ms=%s in=%s out=%s",
        row.kind,
        row.id,
        row.status,
        row.error_code,
        row.latency_ms,
        row.input_tokens,
        row.output_tokens,
    )
    if row.status == "failed":
        raise AppError(
            502,
            "ai_failed",
            "The AI service gave no usable answer. Nothing was changed.",
            {"reason": row.error_code},
        )
    return _out(row)


def _new(p: Principal, provider: providers.Provider, kind: str, version: str, **where) -> AiOutput:
    return AiOutput(
        kind=kind,
        status="draft",
        prompt_version=version,
        model=provider.model[:60],
        requested_by=p.user.id,
        **where,
    )


def _without_refs(text: str, known: dict) -> str:
    """The model cites records as R1, R2. Those numbers mean nothing on screen, so swap in the dates."""
    text = re.sub(r"^\s*R\d+(?:\s*,\s*R\d+)*\s*:\s*", "", text)
    return re.sub(r"\bR\d+\b", lambda m: f"the {known[m[0]].date} record" if m[0] in known else m[0], text)


def summarise(db: Session, p: Principal, appointment_id: uuid.UUID) -> OutputOut:
    a, patient = _chart(db, p, appointment_id)
    provider = _require_ai(db, patient.id, a.clinic_id)
    lines, index, left_out = context.history(db, patient, a.clinic_id)
    record_ids = context.visible_ids(db, patient, a.clinic_id)
    if not index:
        raise AppError(422, "nothing_to_summarise", "There are no records to summarise")
    row = _new(
        p,
        provider,
        "summary",
        prompts.SUMMARY_VERSION,
        tenant_id=a.tenant_id,
        clinic_id=a.clinic_id,
        patient_id=patient.id,
        appointment_id=a.id,
    )
    text = f"{context.about(patient)}\n{lines}"
    reply = _ask(db, provider, row, prompts.SUMMARY, text, None, SummaryAnswer)
    if reply is not None:
        answer = SummaryAnswer.model_validate(reply.answer.model_dump())
        known = {r.ref: r for r in index}
        points, dropped = [], 0
        for point in answer.points:
            refs = [known[s] for s in dict.fromkeys(point.sources) if s in known]
            if not refs:
                dropped += 1  # nothing to check it against
                continue
            points.append(
                {
                    "heading": point.heading,
                    "text": _without_refs(point.text, known),
                    "sources": [asdict(r) for r in refs],
                }
            )
        gaps = [_without_refs(g, known) for g in answer.missing_or_conflicting]
        if left_out:
            gaps.append(f"{left_out} older record(s) were not included in this summary.")
        row.content = {
            "points": points,
            "missing_or_conflicting": gaps,
            "dropped": dropped,
            "record_ids": record_ids,  # everything it was made from, to re-check sharing later
        }
    return _finish(db, p, row)


def draft_note(db: Session, p: Principal, appointment_id: uuid.UUID, notes: str) -> OutputOut:
    consultation = consultations.get(db, p, appointment_id)  # the treating doctor, and one exists
    if consultation.status == "finalized":
        raise AppError(
            409, "consultation_finalized", "This consultation is finalized; add an addendum instead"
        )
    a, patient = _chart(db, p, appointment_id)
    provider = _require_ai(db, patient.id, a.clinic_id)
    row = _new(
        p,
        provider,
        "note_draft",
        prompts.NOTE_VERSION,
        tenant_id=a.tenant_id,
        clinic_id=a.clinic_id,
        patient_id=patient.id,
        appointment_id=a.id,
        input_note=notes,
    )
    text = f"{context.about(patient)}\nRough notes:\n{context.redact(notes, patient)}"
    reply = _ask(db, provider, row, prompts.NOTE, text, None, NoteAnswer)
    if reply is not None:
        row.content = {k: v.strip() for k, v in reply.answer.model_dump().items() if v and v.strip()}
    return _finish(db, p, row)


def extract(db: Session, p: Principal, report_id: uuid.UUID) -> OutputOut:
    r, patient, viewer = _report(db, p, report_id)
    provider = _require_ai(db, patient.id, viewer)
    data, content_type, _ = labs.doctor_file(db, p, report_id)  # audited like any opening of the file
    row = _new(
        p,
        provider,
        "lab_extraction",
        prompts.EXTRACTION_VERSION,
        tenant_id=r.tenant_id,
        clinic_id=viewer,
        patient_id=patient.id,
        report_id=r.id,
    )
    file = providers.File(content_type, data)
    reply = _ask(db, provider, row, prompts.EXTRACTION, "The report is attached.", file, ExtractionAnswer)
    if reply is not None:
        row.content = reply.answer.model_dump()
    return _finish(db, p, row)


# ---------------- reading and deciding ----------------


def _out(row: AiOutput) -> OutputOut:
    return OutputOut(
        id=row.id,
        kind=row.kind,  # type: ignore[arg-type]
        status=row.status,
        model=row.model,
        created_at=row.created_at,
        content=row.content,
        input_note=row.input_note,
    )


def _visible(db: Session, *where) -> list[OutputOut]:
    rows = db.scalars(
        select(AiOutput)
        .where(*where, AiOutput.status.in_(("draft", "accepted")))
        .order_by(AiOutput.created_at.desc())
        .limit(10)
    )
    return [_out(r) for r in rows]


def for_appointment(db: Session, p: Principal, appointment_id: uuid.UUID) -> list[OutputOut]:
    a, patient = _chart(db, p, appointment_id)
    # a summary holds what was shared when it was made: without consent now, show nothing
    if not _consented(db, patient.id, a.clinic_id):
        return []
    visible = context.visible_ids(db, patient, a.clinic_id)
    return [
        o for o in _visible(db, AiOutput.appointment_id == a.id) if _still_shared(o.content, set(visible))
    ]


def _still_shared(content: dict | None, visible: set[str]) -> bool:
    """False once anything a summary was made from may no longer be seen (sharing withdrawn or expired)."""
    return set((content or {}).get("record_ids", [])) <= visible


def for_report(db: Session, p: Principal, report_id: uuid.UUID) -> list[OutputOut]:
    r, patient, viewer = _report(db, p, report_id)
    if not _consented(db, patient.id, viewer):
        return []
    return _visible(db, AiOutput.report_id == r.id, AiOutput.clinic_id == viewer)


def _decidable(db: Session, p: Principal, output_id: uuid.UUID) -> AiOutput:
    """The caller's own draft, while they still have the access it was made with."""
    row = db.scalar(
        select(AiOutput).where(AiOutput.id == output_id, AiOutput.requested_by == p.user.id).with_for_update()
    )
    if row is None:
        raise not_found("Draft")
    if row.report_id is not None:
        _report(db, p, row.report_id)
    else:
        assert row.appointment_id is not None
        a, patient = _chart(db, p, row.appointment_id)
        if not _still_shared(row.content, set(context.visible_ids(db, patient, a.clinic_id))):
            raise not_found("Draft")
    if row.status != "draft":
        raise AppError(409, "already_decided", "This draft was already accepted or discarded")
    return row


def _decide(db: Session, p: Principal, row: AiOutput, status: str) -> None:
    row.status, row.decided_at, row.decided_by = status, _now(), p.user.id
    if status == "rejected":
        row.content, row.input_note = None, None
    audit.record(
        db,
        action=f"ai.draft_{status}",
        resource_type="patient",
        resource_id=row.patient_id,
        actor_user_id=p.user.id,
        tenant_id=row.tenant_id,
        details={"output_id": str(row.id), "kind": row.kind},
    )


def reject(db: Session, p: Principal, output_id: uuid.UUID) -> None:
    _decide(db, p, _decidable(db, p, output_id), "rejected")
    db.commit()


def _merged(db: Session, p: Principal, row: AiOutput, data: AcceptIn) -> ConsultationSave:
    """The chosen text added after what the form already holds, so accepting never loses anything."""
    chosen = (data.fields or NoteFields()).model_dump()
    chosen = {k: v.strip() for k, v in chosen.items() if v and v.strip()}
    if data.version is None or not chosen:
        raise AppError(422, "validation_error", "Choose at least one field to add")
    current = consultations.editable_text(db, p, row.appointment_id, data.version)  # type: ignore[arg-type]
    merged = {}
    for key, value in chosen.items():
        before = current[key]
        merged[key] = f"{before}\n{value}" if before else value
    try:
        return ConsultationSave.model_validate({"version": data.version, **merged})
    except ValueError as e:
        raise AppError(422, "validation_error", "A field would become too long; shorten it") from e


def accept(db: Session, p: Principal, output_id: uuid.UUID, data: AcceptIn) -> OutputOut:
    row = _decidable(db, p, output_id)
    if not _consented(db, row.patient_id, row.clinic_id):
        raise AppError(409, "ai_consent_missing", "The patient has not allowed AI assistance at this clinic")
    # the services below commit; marking first makes the draft and the clinical change one transaction
    if row.kind == "note_draft":
        save = _merged(db, p, row, data)
        _decide(db, p, row, "accepted")
        consultations.save(db, p, row.appointment_id, save)  # type: ignore[arg-type]
    elif row.kind == "lab_extraction":
        lines = data.results or []
        if not lines:
            raise AppError(422, "validation_error", "Choose at least one value to record")
        extracted = (row.content or {}).get("values", [])
        indexes = [line.index for line in lines]
        if len(set(indexes)) != len(indexes) or any(i >= len(extracted) for i in indexes):
            raise AppError(422, "validation_error", "Those values do not match the draft")
        if any(extracted[x.index]["uncertain"] and not x.verified for x in lines):
            raise AppError(
                422, "needs_verification", "Check each uncertain value against the report before recording it"
            )
        results = ResultsIn(results=[ResultIn(**x.model_dump(exclude={"index", "verified"})) for x in lines])
        _decide(db, p, row, "accepted")
        labs.add_results(db, p, row.report_id, results)  # type: ignore[arg-type]
    else:
        _decide(db, p, row, "accepted")  # a summary is only marked as checked
        db.commit()
    db.refresh(row)
    return _out(row)
