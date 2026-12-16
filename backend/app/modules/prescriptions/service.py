"""Medicine catalogue and prescriptions.

Rules (the important ones are repeated by database triggers):
* Only a verified doctor, active at the clinic with the prescribe permission, drafts or issues,
  and only for their own consultation.
* Lifecycle: draft -> reviewed -> issued. Any edit sends a reviewed prescription back to draft.
  Issuing needs the consultation to be finalized and, when a recorded allergy matches a medicine
  name, an explicit acknowledgement. The name match is a prompt, not a clinical check.
* An issued prescription is frozen. Amending creates a new draft revision that supersedes the old
  one when issued. Every revision, and the exact issued content (snapshot + SHA-256), is kept.
* The PDF is drawn from the snapshot, so it always equals what was issued.
* Patients reach only prescriptions of profiles they own (themselves or dependants), once issued.
"""

import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import REF_ALPHABET
from app.modules.audit import service as audit
from app.modules.consultations.models import ClinicalItem, Consultation
from app.modules.consultations.service import one_at_a_time
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.identity.models import User
from app.modules.notifications import service as notify
from app.modules.patients import service as patients
from app.modules.patients.models import ClinicRegistration, Patient
from app.modules.prescriptions import pdf
from app.modules.prescriptions.models import Medicine, Prescription, PrescriptionEvent, PrescriptionItem
from app.modules.prescriptions.schemas import (
    AmendIn,
    EventOut,
    IssueIn,
    ItemIn,
    ItemOut,
    MedicineIn,
    MedicineOut,
    PrescriptionOut,
    PrescriptionSave,
    PrescriptionSummary,
    Warning_,
)
from app.modules.records import service as records
from app.modules.tenants.models import Clinic, Tenant

OPEN = ("draft", "reviewed")
MAX_ITEMS = 30


def _now() -> datetime:
    return datetime.now(UTC)


def _reference() -> str:
    pick = "".join(secrets.choice(REF_ALPHABET) for _ in range(8))
    return f"RX-{pick[:4]}-{pick[4:]}"


# ---------------- medicine catalogue ----------------


def _display(m: Medicine) -> str:
    base = " ".join(x for x in (m.generic_name, m.strength, (m.dosage_form or "").lower() or None) if x)
    return f"{base} ({m.brand_name})" if m.brand_name else base


def _med_out(m: Medicine) -> MedicineOut:
    return MedicineOut(
        id=m.id,
        generic_name=m.generic_name,
        brand_name=m.brand_name,
        strength=m.strength,
        dosage_form=m.dosage_form,
        route=m.route,
        active=m.active,
        scope="platform" if m.tenant_id is None else "clinic",
        display=_display(m),
    )


def search_medicines(db: Session, p: Principal, q: str, include_inactive: bool = False) -> list[MedicineOut]:
    manager = p.can(Perm.MEDICINE_MANAGE)
    if not (manager or p.can(Perm.CLINICAL_READ)):
        raise forbidden()
    query = select(Medicine).where(or_(Medicine.tenant_id.is_(None), Medicine.tenant_id == p.tenant_id))
    if not (include_inactive and manager):
        query = query.where(Medicine.active.is_(True))
    term = q.strip()
    if term:
        like = f"%{term}%"
        query = query.where(or_(Medicine.generic_name.ilike(like), Medicine.brand_name.ilike(like)))
    elif not manager:
        return []
    rows = db.scalars(query.order_by(Medicine.generic_name, Medicine.strength).limit(50))
    return [_med_out(m) for m in rows]


def create_medicine(db: Session, p: Principal, data: MedicineIn) -> MedicineOut:
    if not p.can(Perm.MEDICINE_MANAGE):
        raise forbidden()
    dup = db.scalar(
        select(Medicine.id).where(
            Medicine.tenant_id.is_(None) if p.tenant_id is None else Medicine.tenant_id == p.tenant_id,
            func.lower(Medicine.generic_name) == data.generic_name.strip().lower(),
            func.lower(func.coalesce(Medicine.brand_name, "")) == (data.brand_name or "").strip().lower(),
            func.lower(func.coalesce(Medicine.strength, "")) == (data.strength or "").strip().lower(),
            func.lower(func.coalesce(Medicine.dosage_form, "")) == (data.dosage_form or "").strip().lower(),
        )
    )
    if dup:
        raise AppError(409, "duplicate", "This medicine is already in the catalogue")
    m = Medicine(
        tenant_id=p.tenant_id,
        **{k: (v.strip() if isinstance(v, str) else v) for k, v in data.model_dump().items()},
    )
    db.add(m)
    db.flush()
    audit.record(
        db,
        action="medicine.create",
        resource_type="medicine",
        resource_id=m.id,
        actor_user_id=p.user.id,
        tenant_id=p.tenant_id,
        details={"name": m.generic_name},
    )
    db.commit()
    return _med_out(m)


def set_medicine_active(db: Session, p: Principal, medicine_id: uuid.UUID, active: bool) -> MedicineOut:
    if not p.can(Perm.MEDICINE_MANAGE):
        raise forbidden()
    m = db.scalar(
        select(Medicine).where(
            Medicine.id == medicine_id,
            Medicine.tenant_id.is_(None) if p.tenant_id is None else Medicine.tenant_id == p.tenant_id,
        )
    )
    if m is None:  # a clinic admin cannot change the platform list; a super admin cannot reach clinic lists
        raise not_found("Medicine")
    if m.active != active:
        m.active = active
        audit.record(
            db,
            action="medicine.activate" if active else "medicine.deactivate",
            resource_type="medicine",
            resource_id=m.id,
            actor_user_id=p.user.id,
            tenant_id=p.tenant_id,
            details={"name": m.generic_name},
        )
        db.commit()
    return _med_out(m)


# ---------------- access ----------------


def _doctor(db: Session, p: Principal) -> DoctorProfile:
    if p.tenant_id is None or not p.can(Perm.PRESCRIBE):
        raise forbidden("Prescriptions are written by the treating doctor")
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == p.user.id))
    if doctor is None:
        raise forbidden("Prescriptions are written by the treating doctor")
    return doctor


def _require_authorized(db: Session, doctor: DoctorProfile, clinic_id: uuid.UUID) -> None:
    if doctor.verification_status != "verified" or not doctor.registration_number:
        raise forbidden("Only a verified doctor with a registration number can prescribe")
    active = db.scalar(
        select(DoctorClinic.id).where(
            DoctorClinic.doctor_id == doctor.id,
            DoctorClinic.clinic_id == clinic_id,
            DoctorClinic.status == "active",
        )
    )
    if active is None:
        raise forbidden("You are no longer associated with this clinic")


def _own_appointment(
    db: Session, p: Principal, doctor: DoctorProfile, appointment_id: uuid.UUID
) -> Appointment:
    a = db.scalar(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.doctor_id == doctor.id,
            Appointment.tenant_id == p.tenant_id,
        )
    )
    if a is None:
        raise not_found("Appointment")
    return a


def _own_rx(
    db: Session, p: Principal, rx_id: uuid.UUID, lock: bool = False
) -> tuple[Prescription, DoctorProfile]:
    doctor = _doctor(db, p)
    q = select(Prescription).where(
        Prescription.id == rx_id, Prescription.doctor_id == doctor.id, Prescription.tenant_id == p.tenant_id
    )
    if lock:
        q = q.with_for_update()
    rx = db.scalar(q)
    if rx is None:
        raise not_found("Prescription")  # someone else's prescription looks the same as a missing one
    return rx, doctor


# ---------------- rendering ----------------


def _event(
    db: Session, rx: Prescription, kind: str, user: User | None, details: dict[str, Any] | None = None
) -> None:
    db.add(
        PrescriptionEvent(
            prescription_id=rx.id, kind=kind, actor_user_id=user.id if user else None, details=details or {}
        )
    )


def _items(db: Session, rx: Prescription) -> list[PrescriptionItem]:
    return list(
        db.scalars(
            select(PrescriptionItem)
            .where(PrescriptionItem.prescription_id == rx.id)
            .order_by(PrescriptionItem.position)
        )
    )


def _item_out(i: PrescriptionItem | dict[str, Any]) -> ItemOut:
    if isinstance(i, dict):
        return ItemOut(**i)
    return ItemOut.model_validate(i, from_attributes=True)


def _patient_name(pt: Patient) -> str:
    return f"{pt.first_name} {pt.last_name or ''}".strip()


def _doctor_name(db: Session, doctor_id: uuid.UUID) -> str:
    return (
        db.scalar(
            select(User.full_name)
            .join(DoctorProfile, DoctorProfile.user_id == User.id)
            .where(DoctorProfile.id == doctor_id)
        )
        or ""
    )


def _display_ref(rx: Prescription) -> str:
    return rx.reference if rx.revision == 1 else f"{rx.reference} (revision {rx.revision})"


def _warnings(db: Session, rx: Prescription, items: list[PrescriptionItem]) -> list[Warning_]:
    out: list[Warning_] = []
    seen: dict[str, str] = {}
    for it in items:
        key = (it.generic_name or it.name).strip().lower()
        if key in seen:
            out.append(Warning_(kind="duplicate", message=f"{it.name} is listed more than once"))
        seen[key] = it.name
    allergies = [
        a.name
        for a in db.scalars(
            records_visible_items(db, rx.patient_id, rx.clinic_id).where(
                ClinicalItem.kind == "allergy", ClinicalItem.status == "active"
            )
        )
    ]
    patient = db.get(Patient, rx.patient_id)
    claimed = ((patient.health_profile or {}).get("known_allergies") or "") if patient else ""
    for it in items:
        text = f"{it.name} {it.generic_name or ''}".lower()
        for allergy in allergies:
            a = allergy.strip().lower()
            if len(a) >= 3 and a in text:
                out.append(
                    Warning_(
                        kind="allergy", message=f"{it.name}: the patient has a recorded allergy to {allergy}"
                    )
                )
        for token in {t.strip().lower() for t in claimed.replace(";", ",").replace("\n", ",").split(",")}:
            if len(token) >= 4 and token in text:
                out.append(
                    Warning_(kind="allergy", message=f"{it.name}: the patient reports an allergy to {token}")
                )
    unique: dict[str, Warning_] = {w.message: w for w in out}
    return list(unique.values())


def records_visible_items(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID):
    q = select(ClinicalItem).where(ClinicalItem.patient_id == patient_id)
    if "allergies" not in records.shared_types(db, patient_id, clinic_id):
        q = q.where(ClinicalItem.clinic_id == clinic_id)
    return q


def _actions(rx: Prescription) -> list[str]:
    return {
        "draft": ["save", "review", "discard"],
        "reviewed": ["save", "issue", "discard"],
        "issued": ["amend", "download"],
        "superseded": ["download"],
        "discarded": [],
    }[rx.status]


def _render(db: Session, rx: Prescription, *, doctor_view: bool = True) -> PrescriptionOut:
    clinic = db.get(Clinic, rx.clinic_id)
    patient = db.get(Patient, rx.patient_id)
    assert clinic is not None and patient is not None
    items = _items(db, rx)
    snap_items = (rx.snapshot or {}).get("items")
    history: list[EventOut] = []
    if doctor_view:
        rows = db.execute(
            select(PrescriptionEvent, Prescription.revision, User.full_name)
            .join(Prescription, Prescription.id == PrescriptionEvent.prescription_id)
            .outerjoin(User, User.id == PrescriptionEvent.actor_user_id)
            .where(Prescription.series_id == rx.series_id)
            .order_by(PrescriptionEvent.created_at)
        ).all()
        history = [
            EventOut(kind=e.kind, revision=rev, actor_name=name, created_at=e.created_at, details=e.details)
            for e, rev, name in rows
        ]
    return PrescriptionOut(
        id=rx.id,
        reference=rx.reference,
        revision=rx.revision,
        display_reference=_display_ref(rx),
        status=rx.status,  # type: ignore[arg-type]
        version=rx.version,
        consultation_id=rx.consultation_id,
        appointment_id=rx.appointment_id,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        patient_id=patient.id,
        patient_name=_patient_name(patient),
        doctor_name=_doctor_name(db, rx.doctor_id),
        items=[_item_out(i) for i in (snap_items if snap_items is not None else items)],
        advice=rx.advice,
        follow_up_note=rx.follow_up_note,
        follow_up_date=rx.follow_up_date,
        created_at=rx.created_at,
        updated_at=rx.updated_at,
        reviewed_at=rx.reviewed_at,
        issued_at=rx.issued_at,
        superseded_at=rx.superseded_at,
        supersedes_id=rx.supersedes_id,
        superseded_by=rx.superseded_by,
        amendment_reason=rx.amendment_reason,
        content_hash=rx.content_hash,
        warnings=_warnings(db, rx, items) if doctor_view and rx.status in OPEN else [],
        actions=_actions(rx) if doctor_view else [],
        history=history,
    )


# ---------------- doctor: create, edit, review ----------------


def _current(db: Session, consultation_id: uuid.UUID) -> Prescription | None:
    return db.scalar(
        select(Prescription)
        .where(Prescription.consultation_id == consultation_id, Prescription.status.in_((*OPEN, "issued")))
        .order_by(Prescription.revision.desc())
    )


def _open(db: Session, consultation_id: uuid.UUID) -> Prescription | None:
    return db.scalar(
        select(Prescription).where(
            Prescription.consultation_id == consultation_id, Prescription.status.in_(OPEN)
        )
    )


def get_for_appointment(db: Session, p: Principal, appointment_id: uuid.UUID) -> PrescriptionOut:
    doctor = _doctor(db, p)
    a = _own_appointment(db, p, doctor, appointment_id)
    c = db.scalar(select(Consultation).where(Consultation.appointment_id == a.id))
    rx = _current(db, c.id) if c else None
    if rx is None:
        raise not_found("Prescription")
    return _render(db, rx)


def create(db: Session, p: Principal, appointment_id: uuid.UUID) -> PrescriptionOut:
    doctor = _doctor(db, p)
    a = _own_appointment(db, p, doctor, appointment_id)
    _require_authorized(db, doctor, a.clinic_id)
    if a.status not in ("in_consultation", "completed"):
        raise AppError(
            409, "not_in_consultation", "Prescriptions are written during or after the consultation"
        )
    one_at_a_time(db, a.id)
    c = db.scalar(select(Consultation).where(Consultation.appointment_id == a.id))
    if c is None:
        raise AppError(409, "no_consultation", "Open the consultation first; a prescription belongs to it")
    existing = _current(db, c.id)
    if existing is not None and existing.status in OPEN:
        return _render(db, existing)
    if existing is not None:
        raise AppError(
            409,
            "already_issued",
            "A prescription was already issued; amend it instead",
            {"prescription_id": str(existing.id)},
        )
    rid = uuid.uuid4()
    rx = Prescription(
        id=rid,
        series_id=rid,
        tenant_id=a.tenant_id,
        clinic_id=a.clinic_id,
        consultation_id=c.id,
        appointment_id=a.id,
        patient_id=a.patient_id,
        doctor_id=doctor.id,
        reference=_reference(),
    )
    db.add(rx)
    db.flush()
    _event(db, rx, "created", p.user)
    audit.record(
        db,
        action="prescription.create",
        resource_type="prescription",
        resource_id=rx.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"reference": rx.reference, "consultation_id": str(c.id)},
    )
    db.commit()
    return _render(db, rx)


def get(db: Session, p: Principal, rx_id: uuid.UUID) -> PrescriptionOut:
    rx, _ = _own_rx(db, p, rx_id)
    return _render(db, rx)


def _resolve_item(db: Session, p: Principal, line: ItemIn, position: int) -> PrescriptionItem:
    data: dict[str, Any] = {
        "position": position,
        "dose": line.dose.strip(),
        "frequency": line.frequency.strip(),
        "duration_days": line.duration_days,
        "food": line.food,
        "instructions": line.instructions.strip() if line.instructions else None,
        "start_date": line.start_date,
        "end_date": line.end_date,
        "strength": line.strength,
        "dosage_form": line.dosage_form,
        "route": line.route,
    }
    if line.medicine_id is not None:
        m = db.scalar(
            select(Medicine).where(
                Medicine.id == line.medicine_id,
                Medicine.active.is_(True),
                or_(Medicine.tenant_id.is_(None), Medicine.tenant_id == p.tenant_id),
            )
        )
        if m is None:
            raise AppError(422, "validation_error", "That medicine is not available in the catalogue")
        data.update(
            medicine_id=m.id,
            name=_display(m),
            generic_name=m.generic_name,
            strength=line.strength or m.strength,
            dosage_form=line.dosage_form or m.dosage_form,
            route=line.route or m.route,
        )
    else:
        data.update(medicine_id=None, name=(line.name or "").strip(), generic_name=None)
    return PrescriptionItem(**data)


def save(db: Session, p: Principal, rx_id: uuid.UUID, data: PrescriptionSave) -> PrescriptionOut:
    rx, doctor = _own_rx(db, p, rx_id, lock=True)
    if rx.status not in OPEN:
        raise AppError(
            409, "prescription_locked", "An issued prescription cannot be edited; amend it instead"
        )
    if rx.version != data.version:
        raise AppError(
            409,
            "stale_version",
            "This prescription was changed elsewhere; reload it before saving",
            {"current": rx.version},
        )
    _require_authorized(db, doctor, rx.clinic_id)
    fields = data.model_dump(exclude_unset=True)
    if data.items is not None:
        if len(data.items) > MAX_ITEMS:
            raise AppError(422, "validation_error", f"A prescription can list at most {MAX_ITEMS} medicines")
        db.query(PrescriptionItem).filter(PrescriptionItem.prescription_id == rx.id).delete()
        db.flush()
        for n, line in enumerate(data.items, 1):
            item = _resolve_item(db, p, line, n)
            item.prescription_id = rx.id
            db.add(item)
        db.flush()
    for k in ("advice", "follow_up_note"):
        if k in fields:
            v = fields[k]
            setattr(rx, k, v.strip() if isinstance(v, str) and v.strip() else None)
    if "follow_up_date" in fields:
        rx.follow_up_date = fields["follow_up_date"]
    rx.status = "draft"  # any edit needs a fresh review
    rx.reviewed_at = None
    rx.version += 1
    rx.updated_at = _now()
    db.flush()
    _event(db, rx, "saved", p.user, {"medicines": len(_items(db, rx))})
    db.commit()
    return _render(db, rx)


def review(db: Session, p: Principal, rx_id: uuid.UUID) -> PrescriptionOut:
    rx, doctor = _own_rx(db, p, rx_id, lock=True)
    if rx.status != "draft":
        raise AppError(409, "invalid_transition", "Only a draft can be sent for review")
    _require_authorized(db, doctor, rx.clinic_id)
    items = _items(db, rx)
    if not items and not (rx.advice or "").strip():
        raise AppError(422, "empty_prescription", "Add at least one medicine or some advice before reviewing")
    rx.status = "reviewed"
    rx.reviewed_at = _now()
    rx.version += 1
    rx.updated_at = rx.reviewed_at
    db.flush()
    _event(db, rx, "reviewed", p.user)
    audit.record(
        db,
        action="prescription.review",
        resource_type="prescription",
        resource_id=rx.id,
        actor_user_id=p.user.id,
        tenant_id=rx.tenant_id,
        details={"reference": rx.reference},
    )
    db.commit()
    return _render(db, rx)


def discard(db: Session, p: Principal, rx_id: uuid.UUID) -> PrescriptionOut:
    rx, _ = _own_rx(db, p, rx_id, lock=True)
    if rx.status not in OPEN:
        raise AppError(409, "invalid_transition", "Only an unissued prescription can be discarded")
    rx.status = "discarded"
    rx.updated_at = _now()
    db.flush()
    _event(db, rx, "discarded", p.user)
    audit.record(
        db,
        action="prescription.discard",
        resource_type="prescription",
        resource_id=rx.id,
        actor_user_id=p.user.id,
        tenant_id=rx.tenant_id,
        details={"reference": rx.reference, "revision": rx.revision},
    )
    db.commit()
    return _render(db, rx)


# ---------------- issue and amend ----------------


def _snapshot(
    db: Session, rx: Prescription, doctor: DoctorProfile, items: list[PrescriptionItem], now: datetime
) -> dict[str, Any]:
    clinic = db.get(Clinic, rx.clinic_id)
    tenant = db.get(Tenant, rx.tenant_id)
    patient = db.get(Patient, rx.patient_id)
    c = db.get(Consultation, rx.consultation_id)
    reg = db.scalar(
        select(ClinicRegistration).where(
            ClinicRegistration.clinic_id == rx.clinic_id, ClinicRegistration.patient_id == rx.patient_id
        )
    )
    assert clinic and tenant and patient and c
    addr = clinic.address or {}
    line = ", ".join(str(addr[k]) for k in ("line1", "line2", "city", "state", "postal_code") if addr.get(k))
    prev = db.get(Prescription, rx.supersedes_id) if rx.supersedes_id else None
    return {
        "reference": rx.reference,
        "revision": rx.revision,
        "issued_at": now.isoformat(),
        "consultation_at": c.started_at.isoformat(),
        "clinic": {
            "id": str(clinic.id),
            "name": clinic.name,
            "organisation": tenant.name,
            "address_line": line,
            "phone": clinic.phone,
            "email": clinic.email,
            "timezone": clinic.timezone,
        },
        "doctor": {
            "id": str(doctor.id),
            "name": _doctor_name(db, doctor.id),
            "qualifications": doctor.qualifications or [],
            "registration_council": doctor.registration_council,
            "registration_number": doctor.registration_number,
            "registration_year": doctor.registration_year,
        },
        "patient": {
            "id": str(patient.id),
            "name": _patient_name(patient),
            "age": patients.age_on(patient.date_of_birth),
            "gender": patient.gender,
            "date_of_birth": patient.date_of_birth.isoformat(),
            "patient_number": patient.patient_number,
            "clinic_patient_number": reg.clinic_patient_number if reg else patient.patient_number,
        },
        "items": [
            {
                "position": i.position,
                "medicine_id": str(i.medicine_id) if i.medicine_id else None,
                "name": i.name,
                "generic_name": i.generic_name,
                "strength": i.strength,
                "dosage_form": i.dosage_form,
                "route": i.route,
                "dose": i.dose,
                "frequency": i.frequency,
                "duration_days": i.duration_days,
                "food": i.food,
                "instructions": i.instructions,
                "start_date": i.start_date.isoformat() if i.start_date else None,
                "end_date": i.end_date.isoformat() if i.end_date else None,
            }
            for i in items
        ],
        "advice": rx.advice,
        "follow_up_note": rx.follow_up_note,
        "follow_up_date": rx.follow_up_date.isoformat() if rx.follow_up_date else None,
        "amendment": {"of_revision": prev.revision, "reason": rx.amendment_reason} if prev else None,
        "signature": {
            "method": "electronic issue by the treating doctor",
            "by_user_id": str(rx.issued_by),
            "at": now.isoformat(),
        },
    }


def _hash(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def issue(db: Session, p: Principal, rx_id: uuid.UUID, data: IssueIn) -> PrescriptionOut:
    rx, doctor = _own_rx(db, p, rx_id, lock=True)
    if rx.status != "reviewed":
        raise AppError(409, "review_required", "Review the prescription before issuing it")
    if rx.version != data.version:
        raise AppError(
            409,
            "stale_version",
            "This prescription was changed elsewhere; reload it before issuing",
            {"current": rx.version},
        )
    _require_authorized(db, doctor, rx.clinic_id)
    c = db.get(Consultation, rx.consultation_id)
    if c is None or c.status != "finalized":
        raise AppError(
            409, "consultation_not_finalized", "Finalize the consultation before issuing its prescription"
        )
    items = _items(db, rx)
    warnings = _warnings(db, rx, items)
    if warnings and not data.acknowledge_warnings:
        raise AppError(
            409,
            "warnings_unacknowledged",
            "Check the warnings and confirm to issue",
            {"warnings": [w.model_dump() for w in warnings]},
        )
    now = _now()
    prev = (
        db.scalar(select(Prescription).where(Prescription.id == rx.supersedes_id).with_for_update())
        if rx.supersedes_id
        else None
    )
    if prev is not None:
        if prev.status != "issued":
            raise AppError(409, "invalid_transition", "The revision being amended is no longer current")
        prev.status = "superseded"
        prev.superseded_at = now
        prev.superseded_by = rx.id
        db.flush()  # free the "one issued per consultation" slot first
        _event(db, prev, "superseded", p.user, {"by_revision": rx.revision})
    rx.issued_by = p.user.id
    snapshot = _snapshot(db, rx, doctor, items, now)
    rx.snapshot = snapshot
    rx.content_hash = _hash(snapshot)
    rx.issued_at = now
    rx.status = "issued"
    rx.version += 1
    rx.updated_at = now
    db.flush()
    _event(
        db,
        rx,
        "issued",
        p.user,
        {"warnings_acknowledged": [w.message for w in warnings], "hash": rx.content_hash[:16]},
    )
    audit.record(
        db,
        action="prescription.issue",
        resource_type="prescription",
        resource_id=rx.id,
        actor_user_id=p.user.id,
        tenant_id=rx.tenant_id,
        details={
            "reference": rx.reference,
            "revision": rx.revision,
            "patient_id": str(rx.patient_id),
            "hash": rx.content_hash[:16],
            "warnings_acknowledged": len(warnings),
        },
    )
    notify.emit(db, "prescription_ready", clinic_id=rx.clinic_id, patient_id=rx.patient_id, key=rx.id)
    db.commit()
    return _render(db, rx)


def amend(db: Session, p: Principal, rx_id: uuid.UUID, data: AmendIn) -> PrescriptionOut:
    rx, doctor = _own_rx(db, p, rx_id, lock=True)
    if rx.status != "issued":
        raise AppError(409, "invalid_transition", "Only the current issued prescription can be amended")
    _require_authorized(db, doctor, rx.clinic_id)
    open_rx = _open(db, rx.consultation_id)
    if open_rx is not None:
        raise AppError(
            409,
            "amendment_in_progress",
            "An amendment is already being drafted",
            {"prescription_id": str(open_rx.id)},
        )
    new = Prescription(
        tenant_id=rx.tenant_id,
        clinic_id=rx.clinic_id,
        consultation_id=rx.consultation_id,
        appointment_id=rx.appointment_id,
        patient_id=rx.patient_id,
        doctor_id=rx.doctor_id,
        reference=rx.reference,
        series_id=rx.series_id,
        revision=rx.revision + 1,
        supersedes_id=rx.id,
        amendment_reason=data.reason.strip(),
        advice=rx.advice,
        follow_up_note=rx.follow_up_note,
        follow_up_date=rx.follow_up_date,
    )
    db.add(new)
    db.flush()
    for i in _items(db, rx):
        db.add(
            PrescriptionItem(
                prescription_id=new.id,
                **{
                    k: getattr(i, k)
                    for k in (
                        "position",
                        "medicine_id",
                        "name",
                        "generic_name",
                        "strength",
                        "dosage_form",
                        "route",
                        "dose",
                        "frequency",
                        "duration_days",
                        "food",
                        "instructions",
                        "start_date",
                        "end_date",
                    )
                },
            )
        )
    db.flush()
    _event(db, new, "amended", p.user, {"reason": new.amendment_reason, "of_revision": rx.revision})
    audit.record(
        db,
        action="prescription.amend",
        resource_type="prescription",
        resource_id=new.id,
        actor_user_id=p.user.id,
        tenant_id=rx.tenant_id,
        details={"reference": rx.reference, "revision": new.revision, "reason": new.amendment_reason},
    )
    db.commit()
    return _render(db, new)


# ---------------- documents ----------------


def _pdf_bytes(db: Session, rx: Prescription) -> bytes:
    assert rx.snapshot is not None and rx.content_hash is not None
    by_rev = None
    if rx.superseded_by:
        newer = db.get(Prescription, rx.superseded_by)
        by_rev = newer.revision if newer else None
    return pdf.render(rx.snapshot, rx.status, rx.content_hash, by_rev)


def doctor_pdf(db: Session, p: Principal, rx_id: uuid.UUID) -> tuple[bytes, str]:
    rx, _ = _own_rx(db, p, rx_id)
    if rx.status not in ("issued", "superseded"):
        raise AppError(409, "not_issued", "The document exists once the prescription is issued")
    audit.record(
        db,
        action="prescription.download",
        resource_type="prescription",
        resource_id=rx.id,
        actor_user_id=p.user.id,
        tenant_id=rx.tenant_id,
        details={"reference": rx.reference, "revision": rx.revision, "by": "doctor"},
    )
    db.commit()
    return _pdf_bytes(db, rx), f"{rx.reference}-r{rx.revision}.pdf"


# ---------------- patient access ----------------


def _patient_rx(db: Session, user: User, rx_id: uuid.UUID) -> Prescription:
    rx = db.scalar(
        select(Prescription)
        .join(Patient, Patient.id == Prescription.patient_id)
        .where(
            Prescription.id == rx_id,
            Patient.owner_user_id == user.id,
            Prescription.status.in_(("issued", "superseded")),
        )
    )
    if rx is None:
        raise not_found("Prescription")
    patients.get_records(db, user, rx.patient_id)
    return rx


def _summary(db: Session, rx: Prescription) -> PrescriptionSummary:
    clinic = db.get(Clinic, rx.clinic_id)
    assert clinic is not None
    meds = [i["name"] for i in (rx.snapshot or {}).get("items", [])]
    return PrescriptionSummary(
        id=rx.id,
        reference=rx.reference,
        display_reference=_display_ref(rx),
        revision=rx.revision,
        status=rx.status,  # type: ignore[arg-type]
        issued_at=rx.issued_at,
        clinic_name=clinic.name,
        doctor_name=_doctor_name(db, rx.doctor_id),
        medicines=meds,
        is_new=rx.status == "issued" and rx.patient_viewed_at is None,
        superseded_by=rx.superseded_by,
    )


def list_for_patient(db: Session, user: User, patient_id: uuid.UUID) -> list[PrescriptionSummary]:
    patient = patients.get_records(db, user, patient_id)
    rows = db.scalars(
        select(Prescription)
        .where(Prescription.patient_id == patient.id, Prescription.status.in_(("issued", "superseded")))
        .order_by(Prescription.issued_at.desc())
        .limit(200)
    )
    return [_summary(db, rx) for rx in rows]


def get_for_patient(db: Session, user: User, rx_id: uuid.UUID) -> PrescriptionOut:
    rx = _patient_rx(db, user, rx_id)
    if rx.status == "issued" and rx.patient_viewed_at is None:
        rx.patient_viewed_at = _now()
        audit.record(
            db,
            action="prescription.view",
            resource_type="prescription",
            resource_id=rx.id,
            actor_user_id=user.id,
            tenant_id=rx.tenant_id,
            details={"reference": rx.reference, "by": "patient"},
        )
        db.commit()
    return _render(db, rx, doctor_view=False)


def patient_pdf(db: Session, user: User, rx_id: uuid.UUID) -> tuple[bytes, str]:
    rx = _patient_rx(db, user, rx_id)
    audit.record(
        db,
        action="prescription.download",
        resource_type="prescription",
        resource_id=rx.id,
        actor_user_id=user.id,
        tenant_id=rx.tenant_id,
        details={"reference": rx.reference, "revision": rx.revision, "by": "patient"},
    )
    db.commit()
    return _pdf_bytes(db, rx), f"{rx.reference}-r{rx.revision}.pdf"
