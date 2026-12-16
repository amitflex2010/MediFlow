"""Consultation documentation, vitals and clinical items (allergies, conditions, medications).

Rules enforced here and, for the important ones, again by database triggers:
* Only the treating doctor documents, through their own appointment, while it is in consultation.
* A consultation is editable (with optimistic version checks) until finalised; then it is frozen.
  Changes after that are addenda: dated, attributed, with a reason. Every save keeps a full snapshot.
* Finalising needs a chief complaint and exactly one primary diagnosis; it can also complete the appointment.
* Vitals are append-only. Units are validated and converted; the units originally entered are kept.
* Receptionists, admins and patients have no clinical write or read permission here.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, true
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.appointments import service as appts
from app.modules.appointments.models import Appointment
from app.modules.audit import service as audit
from app.modules.consultations.models import (
    ClinicalItem,
    Consultation,
    ConsultationAddendum,
    ConsultationDiagnosis,
    ConsultationRevision,
    Diagnosis,
    Vitals,
)
from app.modules.consultations.schemas import (
    AddendumIn,
    AddendumOut,
    ConsultationOut,
    ConsultationSave,
    DiagnosisIn,
    DiagnosisLine,
    DiagnosisOut,
    FinalizeIn,
    ItemIn,
    ItemOut,
    ItemResolve,
    RevisionOut,
    VitalsIn,
    VitalsOut,
)
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.identity.models import User
from app.modules.patients.models import Patient
from app.modules.records import service as records
from app.modules.tenants.models import Clinic

TEXT_FIELDS = (
    "chief_complaint",
    "symptoms",
    "symptom_duration",
    "history",
    "examination",
    "assessment",
    "plan",
    "notes",
)
WORKING = ("checked_in", "waiting", "in_consultation")  # vitals can be taken from arrival onwards


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------- access ----------------


def _doctor(db: Session, p: Principal, write: bool) -> DoctorProfile:
    need = Perm.CLINICAL_WRITE if write else Perm.CLINICAL_READ
    if p.tenant_id is None or not p.can(need):
        raise forbidden("Clinical documentation is for the treating doctor")
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == p.user.id))
    if doctor is None:
        raise forbidden("Clinical documentation is for the treating doctor")
    return doctor


def _appointment(db: Session, p: Principal, doctor: DoctorProfile, appointment_id: uuid.UUID) -> Appointment:
    a = db.scalar(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.doctor_id == doctor.id,
            Appointment.tenant_id == p.tenant_id,
        )
    )
    if a is None:
        raise not_found("Appointment")
    active = db.scalar(
        select(DoctorClinic.id).where(
            DoctorClinic.doctor_id == doctor.id,
            DoctorClinic.clinic_id == a.clinic_id,
            DoctorClinic.status == "active",
        )
    )
    if active is None:
        raise forbidden("You are no longer associated with this clinic")
    return a


def _consultation(db: Session, appointment_id: uuid.UUID, lock: bool = False) -> Consultation | None:
    q = select(Consultation).where(Consultation.appointment_id == appointment_id)
    if lock:
        q = q.with_for_update()
    return db.scalar(q)


def one_at_a_time(db: Session, appointment_id: uuid.UUID) -> None:
    """Holds the visit until commit, so a second request sees what the first one created."""
    db.execute(select(Appointment.id).where(Appointment.id == appointment_id).with_for_update(key_share=True))


def _require_in_consultation(a: Appointment) -> None:
    if a.status != "in_consultation":
        raise AppError(409, "not_in_consultation", "Start the consultation on the appointment first")


# ---------------- rendering ----------------


def _snapshot(db: Session, c: Consultation) -> dict[str, Any]:
    dx = db.scalars(select(ConsultationDiagnosis).where(ConsultationDiagnosis.consultation_id == c.id)).all()
    return {
        "status": c.status,
        "version": c.version,
        **{f: getattr(c, f) for f in TEXT_FIELDS},
        "medications_reviewed_at": c.medications_reviewed_at.isoformat()
        if c.medications_reviewed_at
        else None,
        "diagnoses": [
            {"code": d.code, "label": d.label, "is_primary": d.is_primary, "note": d.note} for d in dx
        ],
    }


def _revise(db: Session, c: Consultation, user: User, kind: str, extra: dict[str, Any] | None = None) -> None:
    n = db.scalar(
        select(func.count())
        .select_from(ConsultationRevision)
        .where(ConsultationRevision.consultation_id == c.id)
    )
    snap = _snapshot(db, c)
    if extra:
        snap["addendum"] = extra
    db.add(
        ConsultationRevision(
            consultation_id=c.id,
            revision=(n or 0) + 1,
            kind=kind,
            author_user_id=user.id,
            snapshot=snap,
        )
    )


def _render(db: Session, c: Consultation, appt: Appointment) -> ConsultationOut:
    clinic = db.get(Clinic, c.clinic_id)
    patient = db.get(Patient, c.patient_id)
    doctor_name = db.scalar(
        select(User.full_name)
        .join(DoctorProfile, DoctorProfile.user_id == User.id)
        .where(DoctorProfile.id == c.doctor_id)
    )
    assert clinic is not None and patient is not None
    dx = db.scalars(
        select(ConsultationDiagnosis)
        .where(ConsultationDiagnosis.consultation_id == c.id)
        .order_by(ConsultationDiagnosis.is_primary.desc(), ConsultationDiagnosis.label)
    ).all()
    adds = db.execute(
        select(ConsultationAddendum, User.full_name)
        .join(User, User.id == ConsultationAddendum.author_user_id)
        .where(ConsultationAddendum.consultation_id == c.id)
        .order_by(ConsultationAddendum.created_at)
    ).all()
    revs = db.execute(
        select(ConsultationRevision, User.full_name)
        .join(User, User.id == ConsultationRevision.author_user_id)
        .where(ConsultationRevision.consultation_id == c.id)
        .order_by(ConsultationRevision.revision)
    ).all()
    finalized = c.status == "finalized"
    return ConsultationOut(
        id=c.id,
        appointment_id=appt.id,
        appointment_reference=appt.reference,
        appointment_status=appt.status,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        patient_id=patient.id,
        patient_name=f"{patient.first_name} {patient.last_name or ''}".strip(),
        doctor_id=c.doctor_id,
        doctor_name=doctor_name or "",
        status=c.status,  # type: ignore[arg-type]
        version=c.version,
        started_at=c.started_at,
        updated_at=c.updated_at,
        finalized_at=c.finalized_at,
        medications_reviewed_at=c.medications_reviewed_at,
        diagnoses=[DiagnosisLine.model_validate(d, from_attributes=True) for d in dx],
        addenda=[
            AddendumOut(
                id=a.id,
                reason=a.reason,
                text=a.text,
                author_user_id=a.author_user_id,
                author_name=name,
                created_at=a.created_at,
            )
            for a, name in adds
        ],
        revisions=[
            RevisionOut(revision=r.revision, kind=r.kind, author_name=name, created_at=r.created_at)
            for r, name in revs
        ],
        editable=not finalized and appt.status == "in_consultation",
        can_add_addendum=finalized,
        **{f: getattr(c, f) for f in TEXT_FIELDS},
    )


# ---------------- consultation lifecycle ----------------


def start(db: Session, p: Principal, appointment_id: uuid.UUID) -> ConsultationOut:
    """Opens (or returns) the consultation for an appointment that is in consultation."""
    doctor = _doctor(db, p, write=True)
    a = _appointment(db, p, doctor, appointment_id)
    one_at_a_time(db, a.id)
    c = _consultation(db, a.id)
    if c is None:
        _require_in_consultation(a)
        c = Consultation(
            tenant_id=a.tenant_id,
            clinic_id=a.clinic_id,
            appointment_id=a.id,
            patient_id=a.patient_id,
            doctor_id=doctor.id,
            chief_complaint=a.reason,  # pre-filled from booking; the doctor confirms or edits
            symptoms=a.symptoms,
            updated_at=_now(),
        )
        db.add(c)
        db.flush()
        _revise(db, c, p.user, "save")
        audit.record(
            db,
            action="consultation.start",
            resource_type="consultation",
            resource_id=c.id,
            actor_user_id=p.user.id,
            tenant_id=a.tenant_id,
            details={"appointment_id": str(a.id), "clinic_id": str(a.clinic_id)},
        )
        db.commit()
    return _render(db, c, a)


def get(db: Session, p: Principal, appointment_id: uuid.UUID) -> ConsultationOut:
    doctor = _doctor(db, p, write=False)
    a = _appointment(db, p, doctor, appointment_id)
    c = _consultation(db, a.id)
    if c is None:
        raise not_found("Consultation")
    audit.record(
        db,
        action="consultation.view",
        resource_type="consultation",
        resource_id=c.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"clinic_id": str(a.clinic_id)},
    )
    db.commit()
    return _render(db, c, a)


def _lock_editable(
    db: Session, p: Principal, appointment_id: uuid.UUID, version: int
) -> tuple[Consultation, Appointment]:
    doctor = _doctor(db, p, write=True)
    a = _appointment(db, p, doctor, appointment_id)
    c = _consultation(db, a.id, lock=True)
    if c is None:
        raise not_found("Consultation")
    if c.status == "finalized":
        raise AppError(
            409, "consultation_finalized", "This consultation is finalized; add an addendum instead"
        )
    _require_in_consultation(a)
    if c.version != version:
        raise AppError(
            409,
            "stale_version",
            "This consultation was changed elsewhere; reload it before saving",
            {"current": c.version},
        )
    return c, a


def _set_diagnoses(db: Session, c: Consultation, lines: list[DiagnosisIn]) -> None:
    if sum(1 for line in lines if line.is_primary) > 1:
        raise AppError(422, "validation_error", "Only one diagnosis can be primary")
    db.query(ConsultationDiagnosis).filter(ConsultationDiagnosis.consultation_id == c.id).delete()
    db.flush()
    seen: set[str] = set()
    for line in lines:
        code = None
        label = line.label or ""
        if line.diagnosis_id is not None:
            d = db.scalar(
                select(Diagnosis).where(Diagnosis.id == line.diagnosis_id, Diagnosis.active.is_(True))
            )
            if d is None:
                raise AppError(422, "validation_error", "Unknown diagnosis")
            code, label = d.code, d.name
        key = (code or label).lower()
        if key in seen:
            raise AppError(422, "validation_error", f"{label} is listed twice")
        seen.add(key)
        db.add(
            ConsultationDiagnosis(
                consultation_id=c.id,
                diagnosis_id=line.diagnosis_id,
                code=code,
                label=label,
                is_primary=line.is_primary,
                note=line.note,
            )
        )
    db.flush()


def editable_text(
    db: Session, p: Principal, appointment_id: uuid.UUID, version: int
) -> dict[str, str | None]:
    """What the form holds now, locked until the caller saves. Refuses what `save` would refuse."""
    c, _ = _lock_editable(db, p, appointment_id, version)
    return {k: getattr(c, k) for k in TEXT_FIELDS}


def save(db: Session, p: Principal, appointment_id: uuid.UUID, data: ConsultationSave) -> ConsultationOut:
    c, a = _lock_editable(db, p, appointment_id, data.version)
    changes = data.model_dump(exclude_unset=True, include=set(TEXT_FIELDS))
    for k, v in changes.items():
        setattr(c, k, v.strip() if isinstance(v, str) and v.strip() else None)
    if data.diagnoses is not None:
        _set_diagnoses(db, c, data.diagnoses)
    if data.medications_reviewed is not None:
        c.medications_reviewed_at = _now() if data.medications_reviewed else None
    if c.status == "draft":
        c.status = "in_progress"
    c.version += 1
    c.updated_at = _now()
    db.flush()
    _revise(db, c, p.user, "save")
    db.commit()
    return _render(db, c, a)


def finalize(db: Session, p: Principal, appointment_id: uuid.UUID, data: FinalizeIn) -> ConsultationOut:
    c, a = _lock_editable(db, p, appointment_id, data.version)
    dx = db.scalars(select(ConsultationDiagnosis).where(ConsultationDiagnosis.consultation_id == c.id)).all()
    missing = []
    if not (c.chief_complaint or "").strip():
        missing.append("chief complaint")
    if not dx:
        missing.append("at least one diagnosis")
    elif not any(d.is_primary for d in dx):
        missing.append("a primary diagnosis")
    if missing:
        raise AppError(
            422, "incomplete_consultation", f"To finalize, add: {', '.join(missing)}", {"missing": missing}
        )
    c.status = "finalized"
    c.finalized_at = _now()
    c.finalized_by = p.user.id
    c.version += 1
    c.updated_at = c.finalized_at
    db.flush()
    _revise(db, c, p.user, "finalize")
    audit.record(
        db,
        action="consultation.finalize",
        resource_type="consultation",
        resource_id=c.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"appointment_id": str(a.id), "completed_appointment": data.complete_appointment},
    )
    if data.complete_appointment:
        appts.change_status(db, p, a.id, "completed", None)  # commits both changes together
    else:
        db.commit()
    db.refresh(a)
    return _render(db, c, a)


def add_addendum(db: Session, p: Principal, appointment_id: uuid.UUID, data: AddendumIn) -> ConsultationOut:
    doctor = _doctor(db, p, write=True)
    a = _appointment(db, p, doctor, appointment_id)
    c = _consultation(db, a.id)
    if c is None:
        raise not_found("Consultation")
    if c.status != "finalized":
        raise AppError(409, "not_finalized", "Edit the consultation directly until it is finalized")
    row = ConsultationAddendum(
        consultation_id=c.id, author_user_id=p.user.id, reason=data.reason.strip(), text=data.text.strip()
    )
    db.add(row)
    db.flush()
    _revise(db, c, p.user, "addendum", {"reason": row.reason, "text": row.text})
    audit.record(
        db,
        action="consultation.addendum",
        resource_type="consultation",
        resource_id=c.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"addendum_id": str(row.id), "reason": row.reason},
    )
    db.commit()
    return _render(db, c, a)


def search_diagnoses(db: Session, p: Principal, q: str, limit: int = 20) -> list[DiagnosisOut]:
    _doctor(db, p, write=False)
    term = q.strip()
    if not term:
        return []
    like = f"%{term}%"
    rows = db.scalars(
        select(Diagnosis)
        .where(Diagnosis.active.is_(True), or_(Diagnosis.name.ilike(like), Diagnosis.code.ilike(f"{term}%")))
        .order_by(Diagnosis.code)
        .limit(min(limit, 50))
    )
    return [DiagnosisOut.model_validate(d, from_attributes=True) for d in rows]


# ---------------- vitals ----------------


def record_vitals(db: Session, p: Principal, appointment_id: uuid.UUID, data: VitalsIn) -> VitalsOut:
    doctor = _doctor(db, p, write=True)
    a = _appointment(db, p, doctor, appointment_id)
    if a.status not in WORKING:
        raise AppError(409, "vitals_unavailable", "Vitals can be recorded once the patient has arrived")
    now = _now()
    measured = data.measured_at or now
    if measured > now + timedelta(minutes=5):  # not in the future (small clock skew allowed)
        raise AppError(422, "validation_error", "The measurement time cannot be in the future")
    entered: dict[str, dict[str, float | str]] = {}
    temp_c = height_cm = weight_kg = None
    if data.temperature is not None:
        entered["temperature"] = {"value": data.temperature, "unit": data.temperature_unit}
        temp_c = (
            data.temperature if data.temperature_unit == "C" else round((data.temperature - 32) * 5 / 9, 1)
        )
    if data.height is not None:
        entered["height"] = {"value": data.height, "unit": data.height_unit}
        height_cm = data.height if data.height_unit == "cm" else round(data.height * 2.54, 1)
    if data.weight is not None:
        entered["weight"] = {"value": data.weight, "unit": data.weight_unit}
        weight_kg = data.weight if data.weight_unit == "kg" else round(data.weight * 0.45359237, 1)
    bmi = None
    if height_cm and weight_kg:
        bmi = round(weight_kg / ((height_cm / 100) ** 2), 1)
    c = _consultation(db, a.id)
    row = Vitals(
        tenant_id=a.tenant_id,
        clinic_id=a.clinic_id,
        patient_id=a.patient_id,
        appointment_id=a.id,
        consultation_id=c.id if c else None,
        recorded_by=p.user.id,
        measured_at=measured,
        source=data.source,
        bp_systolic=data.bp_systolic,
        bp_diastolic=data.bp_diastolic,
        pulse=data.pulse,
        temperature_c=temp_c,
        height_cm=height_cm,
        weight_kg=weight_kg,
        bmi=bmi,
        respiratory_rate=data.respiratory_rate,
        spo2=data.spo2,
        entered=entered,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        action="vitals.record",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"vitals_id": str(row.id), "clinic_id": str(a.clinic_id)},
    )
    db.commit()
    return _vitals_out(db, row, via_consent=False)


UNITS = {
    "bp": "mmHg",
    "pulse": "beats/min",
    "temperature": "°C",
    "height": "cm",
    "weight": "kg",
    "bmi": "kg/m²",
    "respiratory_rate": "breaths/min",
    "spo2": "%",
}


def _vitals_out(db: Session, v: Vitals, via_consent: bool) -> VitalsOut:
    clinic = db.get(Clinic, v.clinic_id)
    by = db.scalar(select(User.full_name).where(User.id == v.recorded_by))
    assert clinic is not None
    return VitalsOut(
        id=v.id,
        measured_at=v.measured_at,
        source=v.source,
        recorded_by_name=by,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        consultation_id=v.consultation_id,
        bp_systolic=v.bp_systolic,
        bp_diastolic=v.bp_diastolic,
        pulse=v.pulse,
        temperature_c=v.temperature_c,
        height_cm=v.height_cm,
        weight_kg=v.weight_kg,
        bmi=v.bmi,
        respiratory_rate=v.respiratory_rate,
        spo2=v.spo2,
        units=UNITS,
        entered=v.entered or {},
        via_consent=via_consent,
    )


def _visible(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID, model: Any):
    """Rows the clinic may see: its own, plus other clinics' of the types the patient shares."""
    shared = records.shared_types(db, patient_id, clinic_id)
    own = model.clinic_id == clinic_id
    if model is ClinicalItem:
        kinds = [k for k, t in records.TYPE_OF_KIND.items() if t in shared]
        visible = or_(own, model.kind.in_(kinds))
    else:
        visible = or_(own, true()) if "vitals" in shared else own
    return select(model).where(model.patient_id == patient_id, visible)


def _audit_read(db: Session, p: Principal, a: Appointment, what: str, rows: list[Any]) -> None:
    audit.record(
        db,
        action="records.view",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={
            "what": what,
            "clinic_id": str(a.clinic_id),
            "consent_used": any(r.clinic_id != a.clinic_id for r in rows),
        },
    )
    db.commit()


def treating_appointment(db: Session, p: Principal, appointment_id: uuid.UUID) -> Appointment:
    """The visit, if this doctor may read its patient's records."""
    return _appointment(db, p, _doctor(db, p, write=False), appointment_id)


def list_vitals(db: Session, p: Principal, appointment_id: uuid.UUID) -> list[VitalsOut]:
    doctor = _doctor(db, p, write=False)
    a = _appointment(db, p, doctor, appointment_id)
    rows = list(
        db.scalars(
            _visible(db, a.patient_id, a.clinic_id, Vitals).order_by(Vitals.measured_at.desc()).limit(50)
        )
    )
    out = [_vitals_out(db, v, v.clinic_id != a.clinic_id) for v in rows]
    _audit_read(db, p, a, "vitals", rows)
    return out


# ---------------- allergies, conditions, medications ----------------


def _item_out(db: Session, i: ClinicalItem, via_consent: bool) -> ItemOut:
    clinic = db.get(Clinic, i.clinic_id)
    by = db.scalar(select(User.full_name).where(User.id == i.recorded_by))
    assert clinic is not None
    return ItemOut(
        id=i.id,
        kind=i.kind,  # type: ignore[arg-type]
        name=i.name,
        detail=i.detail,
        status=i.status,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        recorded_by_name=by,
        created_at=i.created_at,
        resolved_at=i.resolved_at,
        resolution=i.resolution,
        via_consent=via_consent,
    )


def add_item(db: Session, p: Principal, appointment_id: uuid.UUID, data: ItemIn) -> ItemOut:
    doctor = _doctor(db, p, write=True)
    a = _appointment(db, p, doctor, appointment_id)
    if a.status not in (*WORKING, "completed"):
        raise AppError(409, "not_available", "Clinical items can be recorded once the patient has arrived")
    name = data.name.strip()
    dup = db.scalar(
        select(ClinicalItem.id).where(
            ClinicalItem.patient_id == a.patient_id,
            ClinicalItem.clinic_id == a.clinic_id,
            ClinicalItem.kind == data.kind,
            ClinicalItem.status == "active",
            func.lower(ClinicalItem.name) == name.lower(),
        )
    )
    if dup is not None:
        raise AppError(409, "duplicate", f"{name} is already recorded")
    c = _consultation(db, a.id)
    row = ClinicalItem(
        tenant_id=a.tenant_id,
        clinic_id=a.clinic_id,
        patient_id=a.patient_id,
        consultation_id=c.id if c else None,
        kind=data.kind,
        name=name,
        detail=data.detail,
        recorded_by=p.user.id,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        action=f"clinical_item.add.{data.kind}",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"item_id": str(row.id), "clinic_id": str(a.clinic_id)},
    )
    db.commit()
    return _item_out(db, row, False)


def list_items(db: Session, p: Principal, appointment_id: uuid.UUID, include_inactive: bool) -> list[ItemOut]:
    doctor = _doctor(db, p, write=False)
    a = _appointment(db, p, doctor, appointment_id)
    q = _visible(db, a.patient_id, a.clinic_id, ClinicalItem)
    if not include_inactive:
        q = q.where(ClinicalItem.status == "active")
    rows = list(db.scalars(q.order_by(ClinicalItem.kind, ClinicalItem.created_at.desc())))
    out = [_item_out(db, i, i.clinic_id != a.clinic_id) for i in rows]
    _audit_read(db, p, a, "allergies, conditions and medications", rows)
    return out


def resolve_item(
    db: Session, p: Principal, appointment_id: uuid.UUID, item_id: uuid.UUID, data: ItemResolve
) -> ItemOut:
    doctor = _doctor(db, p, write=True)
    a = _appointment(db, p, doctor, appointment_id)
    item = db.scalar(
        select(ClinicalItem)
        .where(
            ClinicalItem.id == item_id,
            ClinicalItem.patient_id == a.patient_id,
            ClinicalItem.clinic_id == a.clinic_id,
        )
        .with_for_update()
    )
    if item is None:  # other clinics' entries cannot be changed from here, even with consent
        raise not_found("Item")
    if item.status != "active":
        raise AppError(409, "already_closed", "This entry is already closed")
    item.status = data.status
    item.resolved_at = _now()
    item.resolved_by = p.user.id
    item.resolution = data.resolution.strip()
    audit.record(
        db,
        action=f"clinical_item.{data.status}",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"item_id": str(item.id), "kind": item.kind, "resolution": item.resolution},
    )
    db.commit()
    return _item_out(db, item, False)
