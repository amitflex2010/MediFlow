"""Test catalogue, lab orders, report files, structured results and doctor review.

Access rules:
* Only the treating doctor orders tests (from their own consultation), records results and reviews.
* A doctor sees a report held by a clinic only if they are treating the patient there, or are treating
  them at a clinic the patient has consented to share with.
* Patients see their own and their dependants' reports (not the doctor's review notes).
* The front desk may upload a report but cannot read any report, its results or its file.
* Files are reached only through authorised endpoints; storage keys never leave the server.
* Uploaded files and results are never altered or deleted (database triggers): mistakes are marked.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.core.storage import get_storage, validate_upload
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import REF_ALPHABET
from app.modules.audit import service as audit
from app.modules.consultations.models import Consultation
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.identity.models import User
from app.modules.labs.models import (
    LabOrder,
    LabOrderEvent,
    LabOrderItem,
    LabTest,
    LabTestParameter,
    Report,
    ReportResult,
    ReportReview,
)
from app.modules.labs.schemas import (
    OrderEventOut,
    OrderIn,
    OrderItemOut,
    OrderOut,
    OrderStatusIn,
    ParameterOut,
    PatientOrder,
    ReportOut,
    ResultOut,
    ResultsIn,
    ReviewIn,
    ReviewOut,
    TestIn,
    TestOut,
    UploadAck,
)
from app.modules.notifications import service as notify
from app.modules.patients import service as patients
from app.modules.patients.models import ClinicRegistration, Patient
from app.modules.records import service as records
from app.modules.tenants.models import Clinic

FILE_TYPES = {"application/pdf", "image/jpeg", "image/png"}
NEXT: dict[str, tuple[str, ...]] = {
    "requested": ("collected", "processing", "completed", "cancelled"),
    "collected": ("processing", "completed", "cancelled"),
    "processing": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}


def _now() -> datetime:
    return datetime.now(UTC)


def _name(p: Patient) -> str:
    return f"{p.first_name} {p.last_name or ''}".strip()


def _user_name(db: Session, user_id: uuid.UUID) -> str | None:
    return db.scalar(select(User.full_name).where(User.id == user_id))


# ---------------- catalogue ----------------


def _scope(p: Principal):
    return or_(LabTest.tenant_id.is_(None), LabTest.tenant_id == p.tenant_id)


def _own_scope(p: Principal):
    return LabTest.tenant_id.is_(None) if p.tenant_id is None else LabTest.tenant_id == p.tenant_id


def _test_out(db: Session, t: LabTest) -> TestOut:
    params = db.scalars(
        select(LabTestParameter).where(LabTestParameter.test_id == t.id).order_by(LabTestParameter.position)
    )
    return TestOut(
        id=t.id,
        name=t.name,
        category=t.category,
        kind=t.kind,  # type: ignore[arg-type]
        description=t.description,
        sample_type=t.sample_type,
        active=t.active,
        scope="platform" if t.tenant_id is None else "clinic",
        parameters=[ParameterOut.model_validate(x, from_attributes=True) for x in params],
    )


def search_tests(db: Session, p: Principal, q: str, include_inactive: bool) -> list[TestOut]:
    manager = p.can(Perm.LAB_CATALOGUE)
    if not (manager or p.can(Perm.CLINICAL_READ)):
        raise forbidden()
    query = select(LabTest).where(_scope(p))
    if not (include_inactive and manager):
        query = query.where(LabTest.active.is_(True))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(LabTest.name.ilike(like), LabTest.category.ilike(like)))
    return [_test_out(db, t) for t in db.scalars(query.order_by(LabTest.category, LabTest.name).limit(100))]


def create_test(db: Session, p: Principal, data: TestIn) -> TestOut:
    if not p.can(Perm.LAB_CATALOGUE):
        raise forbidden()
    name = data.name.strip()
    if db.scalar(select(LabTest.id).where(_own_scope(p), func.lower(LabTest.name) == name.lower())):
        raise AppError(409, "duplicate", "A test with this name already exists")
    t = LabTest(
        tenant_id=p.tenant_id,
        name=name,
        category=data.category.strip(),
        kind=data.kind,
        description=data.description,
        sample_type=data.sample_type,
    )
    db.add(t)
    db.flush()
    for n, x in enumerate(data.parameters, 1):
        db.add(LabTestParameter(test_id=t.id, position=n, **x.model_dump()))
    audit.record(
        db,
        action="lab_test.create",
        resource_type="lab_test",
        resource_id=t.id,
        actor_user_id=p.user.id,
        tenant_id=p.tenant_id,
        details={"name": name},
    )
    db.commit()
    return _test_out(db, t)


def set_test_active(db: Session, p: Principal, test_id: uuid.UUID, active: bool) -> TestOut:
    if not p.can(Perm.LAB_CATALOGUE):
        raise forbidden()
    t = db.scalar(select(LabTest).where(LabTest.id == test_id, _own_scope(p)))
    if t is None:
        raise not_found("Test")
    if t.active != active:
        t.active = active
        audit.record(
            db,
            action="lab_test.activate" if active else "lab_test.deactivate",
            resource_type="lab_test",
            resource_id=t.id,
            actor_user_id=p.user.id,
            tenant_id=p.tenant_id,
            details={"name": t.name},
        )
        db.commit()
    return _test_out(db, t)


# ---------------- access ----------------


def _doctor(db: Session, p: Principal) -> DoctorProfile:
    if p.tenant_id is None or not p.can(Perm.LAB_ORDER):
        raise forbidden("This is for the treating doctor")
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == p.user.id))
    if doctor is None:
        raise forbidden("This is for the treating doctor")
    return doctor


def _treating_clinics(db: Session, doctor: DoctorProfile, patient_id: uuid.UUID) -> set[uuid.UUID]:
    """Clinics where this doctor is active and has a live or completed appointment with the patient."""
    return set(
        db.scalars(
            select(Appointment.clinic_id)
            .join(
                DoctorClinic,
                (DoctorClinic.doctor_id == Appointment.doctor_id)
                & (DoctorClinic.clinic_id == Appointment.clinic_id)
                & (DoctorClinic.status == "active"),
            )
            .where(
                Appointment.doctor_id == doctor.id,
                Appointment.patient_id == patient_id,
                Appointment.status.in_(records.OPEN_STATUSES),
            )
        )
    )


def _record_type(r: Report) -> str:
    return "documents" if r.source == "patient" else "reports"


def _doctor_report(
    db: Session, p: Principal, report_id: uuid.UUID, lock: bool = False
) -> tuple[Report, DoctorProfile, uuid.UUID, bool]:
    """The report if this doctor may see it, and the clinic they see it from when that relies on consent."""
    doctor = _doctor(db, p)
    q = select(Report).where(Report.id == report_id)
    if lock:
        q = q.with_for_update()
    r = db.scalar(q)
    if r is not None and r.withdrawn_at is None:
        clinics = _treating_clinics(db, doctor, r.patient_id)
        if r.clinic_id in clinics:
            return r, doctor, r.clinic_id, False
        for c in clinics:
            if _record_type(r) in records.shared_types(db, r.patient_id, c):
                return r, doctor, c, True
    raise not_found("Report")  # not yours to know about


def _appointment(db: Session, p: Principal, doctor: DoctorProfile, appointment_id: uuid.UUID) -> Appointment:
    a = db.scalar(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.doctor_id == doctor.id,
            Appointment.tenant_id == p.tenant_id,
        )
    )
    if a is None or a.status not in records.OPEN_STATUSES:
        raise not_found("Appointment")
    if a.clinic_id not in _treating_clinics(db, doctor, a.patient_id):
        raise forbidden("You are no longer associated with this clinic")
    return a


# ---------------- orders ----------------


def _order_out(db: Session, o: LabOrder, doctor: DoctorProfile | None) -> OrderOut:
    clinic = db.get(Clinic, o.clinic_id)
    assert clinic is not None
    items = db.scalars(
        select(LabOrderItem).where(LabOrderItem.order_id == o.id).order_by(LabOrderItem.position)
    )
    events = db.execute(
        select(LabOrderEvent, User.full_name)
        .join(User, User.id == LabOrderEvent.actor_user_id)
        .where(LabOrderEvent.order_id == o.id)
        .order_by(LabOrderEvent.created_at)
    ).all()
    doctor_name = db.scalar(
        select(User.full_name)
        .join(DoctorProfile, DoctorProfile.user_id == User.id)
        .where(DoctorProfile.id == o.doctor_id)
    )
    count = db.scalar(
        select(func.count())
        .select_from(Report)
        .where(Report.order_id == o.id, Report.error_marked_at.is_(None), Report.withdrawn_at.is_(None))
    )
    mine = doctor is not None and doctor.id == o.doctor_id
    return OrderOut(
        id=o.id,
        reference=o.reference,
        status=o.status,  # type: ignore[arg-type]
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        patient_id=o.patient_id,
        appointment_id=o.appointment_id,
        consultation_id=o.consultation_id,
        doctor_name=doctor_name or "",
        items=[OrderItemOut.model_validate(i, from_attributes=True) for i in items],
        notes=o.notes,
        external_provider=o.external_provider,
        external_reference=o.external_reference,
        cancel_reason=o.cancel_reason,
        created_at=o.created_at,
        report_count=count or 0,
        next_statuses=list(NEXT[o.status]) if mine else [],
        history=[
            OrderEventOut(status=e.status, actor_name=n, note=e.note, created_at=e.created_at)
            for e, n in events
        ],
    )


def create_order(db: Session, p: Principal, appointment_id: uuid.UUID, data: OrderIn) -> OrderOut:
    doctor = _doctor(db, p)
    a = _appointment(db, p, doctor, appointment_id)
    if a.status not in ("in_consultation", "completed"):
        raise AppError(409, "not_in_consultation", "Tests are ordered during or after the consultation")
    c = db.scalar(select(Consultation).where(Consultation.appointment_id == a.id))
    if c is None:
        raise AppError(409, "no_consultation", "Open the consultation first; an order belongs to it")
    lines: list[dict[str, Any]] = []
    for tid in dict.fromkeys(data.test_ids):
        t = db.scalar(select(LabTest).where(LabTest.id == tid, LabTest.active.is_(True), _scope(p)))
        if t is None:
            raise AppError(422, "validation_error", "That test is not available in the catalogue")
        lines.append(
            {
                "test_id": t.id,
                "name": t.name,
                "category": t.category,
                "kind": t.kind,
                "sample_type": t.sample_type,
            }
        )
    lines += [{"name": x.name.strip(), "kind": x.kind} for x in data.custom]
    if len({line["name"].lower() for line in lines}) != len(lines):
        raise AppError(422, "validation_error", "A test is listed twice")
    ref = "".join(secrets.choice(REF_ALPHABET) for _ in range(8))
    order = LabOrder(
        tenant_id=a.tenant_id,
        clinic_id=a.clinic_id,
        consultation_id=c.id,
        appointment_id=a.id,
        patient_id=a.patient_id,
        doctor_id=doctor.id,
        reference=f"LAB-{ref[:4]}-{ref[4:]}",
        notes=data.notes,
        external_provider=data.external_provider,
    )
    db.add(order)
    db.flush()
    for n, line in enumerate(lines, 1):
        db.add(LabOrderItem(order_id=order.id, position=n, **line))
    db.add(LabOrderEvent(order_id=order.id, status="requested", actor_user_id=p.user.id))
    audit.record(
        db,
        action="lab_order.create",
        resource_type="lab_order",
        resource_id=order.id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"reference": order.reference, "patient_id": str(a.patient_id), "tests": len(lines)},
    )
    db.commit()
    return _order_out(db, order, doctor)


def list_orders(db: Session, p: Principal, appointment_id: uuid.UUID) -> list[OrderOut]:
    doctor = _doctor(db, p)
    a = _appointment(db, p, doctor, appointment_id)
    q = select(LabOrder).where(LabOrder.patient_id == a.patient_id)
    if "reports" not in records.shared_types(db, a.patient_id, a.clinic_id):
        q = q.where(LabOrder.clinic_id == a.clinic_id)
    rows = db.scalars(q.order_by(LabOrder.created_at.desc()).limit(100))
    out = [_order_out(db, o, doctor) for o in rows]
    audit.record(
        db,
        action="records.view",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"what": "lab orders", "clinic_id": str(a.clinic_id)},
    )
    db.commit()
    return out


def set_order_status(db: Session, p: Principal, order_id: uuid.UUID, data: OrderStatusIn) -> OrderOut:
    doctor = _doctor(db, p)
    o = db.scalar(
        select(LabOrder).where(LabOrder.id == order_id, LabOrder.doctor_id == doctor.id).with_for_update()
    )
    if o is None or o.clinic_id not in _treating_clinics(db, doctor, o.patient_id):
        raise not_found("Order")
    if data.status not in NEXT[o.status]:
        raise AppError(409, "invalid_transition", f"An order cannot go from {o.status} to {data.status}")
    if data.status == "cancelled":
        if not data.note or len(data.note.strip()) < 3:
            raise AppError(422, "reason_required", "Say why the order is cancelled")
        o.cancel_reason = data.note.strip()
    old, o.status, o.updated_at = o.status, data.status, _now()
    if data.external_provider is not None:
        o.external_provider = data.external_provider or None
    if data.external_reference is not None:
        o.external_reference = data.external_reference or None
    db.add(LabOrderEvent(order_id=o.id, status=data.status, actor_user_id=p.user.id, note=data.note))
    audit.record(
        db,
        action="lab_order.status",
        resource_type="lab_order",
        resource_id=o.id,
        actor_user_id=p.user.id,
        tenant_id=o.tenant_id,
        details={"from": old, "to": data.status},
    )
    db.commit()
    return _order_out(db, o, doctor)


# ---------------- uploading ----------------


def _store(
    db: Session,
    *,
    actor: User,
    tenant_id: uuid.UUID,
    clinic_id: uuid.UUID,
    patient_id: uuid.UUID,
    order_id: uuid.UUID | None,
    title: str,
    report_date: date,
    source: str,
    lab_name: str | None,
    filename: str | None,
    declared: str | None,
    data: bytes,
    category: str | None = None,
    description: str | None = None,
) -> Report:
    title = title.strip()
    if not 2 <= len(title) <= 200:
        raise AppError(422, "validation_error", "Give the report a title of 2 to 200 characters")
    clinic = db.get(Clinic, clinic_id)
    assert clinic is not None
    if report_date > _now().astimezone(ZoneInfo(clinic.timezone)).date():  # the clinic's today
        raise AppError(422, "validation_error", "The report date cannot be in the future")
    ctype = validate_upload(data, declared, FILE_TYPES)
    digest = hashlib.sha256(data).hexdigest()
    duplicate = select(Report.id).where(
        Report.patient_id == patient_id,
        Report.clinic_id == clinic_id,
        Report.sha256 == digest,
        Report.error_marked_at.is_(None),
        Report.withdrawn_at.is_(None),
    )
    if db.scalar(duplicate):
        raise AppError(409, "duplicate_report", "This file has already been uploaded for this patient")
    if order_id is not None:
        order = db.get(LabOrder, order_id)
        if order is None or order.patient_id != patient_id or order.clinic_id != clinic_id:
            raise not_found("Order")
        if order.status == "cancelled":
            raise AppError(409, "order_cancelled", "That order was cancelled")
    safe = "".join(ch for ch in (filename or "report") if ch.isprintable() and ch not in '\\/"')[-150:]
    storage = get_storage()
    key = storage.put(data)
    try:
        r = Report(
            tenant_id=tenant_id,
            clinic_id=clinic_id,
            patient_id=patient_id,
            order_id=order_id,
            title=title,
            report_date=report_date,
            source=source,
            category=(category or "other") if source == "patient" else None,
            description=(description or "").strip() or None,
            lab_name=(lab_name or "").strip()[:200] or None,
            storage_key=key,
            filename=safe or "report",
            content_type=ctype,
            size_bytes=len(data),
            sha256=digest,
            uploaded_by=actor.id,
        )
        db.add(r)
        db.flush()
        audit.record(
            db,
            action="report.upload",
            resource_type="report",
            resource_id=r.id,
            actor_user_id=actor.id,
            tenant_id=tenant_id,
            details={
                "patient_id": str(patient_id),
                "source": source,
                "size": len(data),
                "sha256": digest[:16],
            },
        )
        if source != "patient":
            notify.emit(db, "report_ready", clinic_id=clinic_id, patient_id=patient_id, key=r.id)
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(key)  # never leave a file without its record
        raise
    return r


def _staff_source(meta: dict[str, Any]) -> None:
    """Only patients create patient documents: they can later edit or withdraw them."""
    if meta["source"] == "patient":
        raise AppError(422, "validation_error", "Choose the clinic or an external lab as the source")


def doctor_upload(db: Session, p: Principal, appointment_id: uuid.UUID, **meta: Any) -> ReportOut:
    _staff_source(meta)
    doctor = _doctor(db, p)
    a = _appointment(db, p, doctor, appointment_id)
    r = _store(
        db, actor=p.user, tenant_id=a.tenant_id, clinic_id=a.clinic_id, patient_id=a.patient_id, **meta
    )
    return report_out(db, r, doctor_view=True, via_consent=False)


def staff_upload(
    db: Session, p: Principal, clinic_id: uuid.UUID, patient_id: uuid.UUID, **meta: Any
) -> UploadAck:
    if not p.can(Perm.REPORT_UPLOAD, clinic_id):
        raise forbidden()
    _staff_source(meta)
    clinic = db.scalar(select(Clinic).where(Clinic.id == clinic_id, Clinic.tenant_id == p.tenant_id))
    registered = clinic and db.scalar(
        select(ClinicRegistration.id).where(
            ClinicRegistration.clinic_id == clinic_id, ClinicRegistration.patient_id == patient_id
        )
    )
    if clinic is None or not registered:
        raise not_found("Patient")
    meta["order_id"] = None  # the front desk has no view of orders
    r = _store(
        db, actor=p.user, tenant_id=clinic.tenant_id, clinic_id=clinic_id, patient_id=patient_id, **meta
    )
    return UploadAck(id=r.id, title=r.title, report_date=r.report_date)


def patient_upload(
    db: Session, user: User, patient_id: uuid.UUID, clinic_id: uuid.UUID, **meta: Any
) -> ReportOut:
    patient = patients.get_records(db, user, patient_id)
    clinic = db.scalar(
        select(Clinic)
        .join(ClinicRegistration, ClinicRegistration.clinic_id == Clinic.id)
        .where(Clinic.id == clinic_id, ClinicRegistration.patient_id == patient.id)
    )
    if clinic is None:
        raise not_found("Clinic")  # patients share reports with clinics they are registered at
    meta["source"] = "patient"
    meta["order_id"] = None
    r = _store(db, actor=user, tenant_id=clinic.tenant_id, clinic_id=clinic.id, patient_id=patient.id, **meta)
    return report_out(db, r, doctor_view=False, via_consent=False)


# ---------------- reading, results, review ----------------


def _result_out(x: ReportResult, r: Report) -> ResultOut:
    return ResultOut(
        id=x.id,
        name=x.name,
        value=x.value,
        value_number=x.value_number,
        unit=x.unit,
        ref_low=x.ref_low,
        ref_high=x.ref_high,
        ref_text=x.ref_text,
        flag=x.flag,  # type: ignore[arg-type]
        flag_source=x.flag_source,
        result_date=r.report_date,
        source=r.source,  # type: ignore[arg-type]
        voided=x.voided_at is not None,
        void_reason=x.void_reason,
    )


def report_out(db: Session, r: Report, *, doctor_view: bool, via_consent: bool) -> ReportOut:
    clinic = db.get(Clinic, r.clinic_id)
    patient = db.get(Patient, r.patient_id)
    assert clinic is not None and patient is not None
    order = db.get(LabOrder, r.order_id) if r.order_id else None
    results = db.scalars(
        select(ReportResult)
        .where(ReportResult.report_id == r.id)
        .order_by(ReportResult.created_at, ReportResult.name)
    )
    reviews = db.execute(
        select(ReportReview, User.full_name)
        .join(User, User.id == ReportReview.doctor_user_id)
        .where(ReportReview.report_id == r.id)
        .order_by(ReportReview.created_at)
    ).all()
    notes = [
        ReviewOut(
            note=v.note,
            doctor_name=n,
            follow_up_consultation_id=v.follow_up_consultation_id,
            created_at=v.created_at,
        )
        for v, n in reviews
    ]
    return ReportOut(
        id=r.id,
        title=r.title,
        report_date=r.report_date,
        source=r.source,  # type: ignore[arg-type]
        lab_name=r.lab_name,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        patient_id=patient.id,
        patient_name=_name(patient),
        order_id=r.order_id,
        order_reference=order.reference if order else None,
        filename=r.filename,
        content_type=r.content_type,
        size_bytes=r.size_bytes,
        uploaded_by_name=_user_name(db, r.uploaded_by),
        created_at=r.created_at,
        reviewed=bool(reviews),
        entered_in_error=r.error_marked_at is not None,
        error_reason=r.error_reason,
        via_consent=via_consent,
        results=[_result_out(x, r) for x in results if doctor_view or x.voided_at is None],
        reviews=notes if doctor_view else [],
        category=r.category,
        description=r.description,
    )


def list_for_appointment(db: Session, p: Principal, appointment_id: uuid.UUID) -> list[ReportOut]:
    doctor = _doctor(db, p)
    a = _appointment(db, p, doctor, appointment_id)
    shared = records.shared_types(db, a.patient_id, a.clinic_id)
    visible = [Report.clinic_id == a.clinic_id]
    if "reports" in shared:
        visible.append(Report.source != "patient")
    if "documents" in shared:
        visible.append(Report.source == "patient")
    q = select(Report).where(Report.patient_id == a.patient_id, Report.withdrawn_at.is_(None), or_(*visible))
    rows = db.scalars(q.order_by(Report.report_date.desc(), Report.created_at.desc()).limit(100))
    out = [report_out(db, r, doctor_view=True, via_consent=r.clinic_id != a.clinic_id) for r in rows]
    audit.record(
        db,
        action="report.list",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={
            "clinic_id": str(a.clinic_id),
            "reports": len(out),
            "consent_used": any(x.via_consent for x in out),
        },
    )
    db.commit()
    return out


def inbox(db: Session, p: Principal, unreviewed_only: bool) -> list[ReportOut]:
    """Reports for this doctor: from their own orders, or uploaded where they are treating the patient."""
    doctor = _doctor(db, p)
    active_clinics = select(DoctorClinic.clinic_id).where(
        DoctorClinic.doctor_id == doctor.id, DoctorClinic.status == "active"
    )
    treating = (
        select(Appointment.id)
        .where(
            Appointment.doctor_id == doctor.id,
            Appointment.patient_id == Report.patient_id,
            Appointment.clinic_id == Report.clinic_id,
            Appointment.status.in_(records.OPEN_STATUSES),
        )
        .exists()
    )
    my_orders = select(LabOrder.id).where(LabOrder.doctor_id == doctor.id)
    q = (
        select(Report)
        .where(
            Report.error_marked_at.is_(None),
            Report.withdrawn_at.is_(None),
            Report.clinic_id.in_(active_clinics),
            or_(Report.order_id.in_(my_orders), treating),
        )
        .order_by(Report.created_at.desc())
        .limit(100)
    )
    if unreviewed_only:
        q = q.where(~select(ReportReview.id).where(ReportReview.report_id == Report.id).exists())
    rows = list(db.scalars(q))
    out = [report_out(db, r, doctor_view=True, via_consent=False) for r in rows]
    for r in rows:
        _audit_report(db, r, p.user.id, "report.view", {"via": "inbox", "clinic_id": str(r.clinic_id)})
    db.commit()
    return out


def _audit_report(db: Session, r: Report, user_id: uuid.UUID, action: str, details: dict[str, Any]) -> None:
    audit.record(
        db,
        action=action,
        resource_type="report",
        resource_id=r.id,
        actor_user_id=user_id,
        tenant_id=r.tenant_id,
        details={"patient_id": str(r.patient_id), **details},
    )


def readable_report(db: Session, p: Principal, report_id: uuid.UUID) -> tuple[Report, uuid.UUID]:
    """The report if this doctor may see it, and the clinic they see it from."""
    r, _, viewer, _ = _doctor_report(db, p, report_id)
    return r, viewer


def get_report(db: Session, p: Principal, report_id: uuid.UUID) -> ReportOut:
    r, _, viewer, consent = _doctor_report(db, p, report_id)
    _audit_report(db, r, p.user.id, "report.view", {"clinic_id": str(viewer), "consent_used": consent})
    db.commit()
    return report_out(db, r, doctor_view=True, via_consent=consent)


def _file(db: Session, r: Report, user_id: uuid.UUID, details: dict[str, Any]) -> tuple[bytes, str, str]:
    data = get_storage().get(r.storage_key)
    if hashlib.sha256(data).hexdigest() != r.sha256:
        raise AppError(500, "file_corrupted", "The stored file does not match its record")
    _audit_report(db, r, user_id, "report.download", details)
    db.commit()
    return data, r.content_type, r.filename


def doctor_file(db: Session, p: Principal, report_id: uuid.UUID) -> tuple[bytes, str, str]:
    r, _, viewer, consent = _doctor_report(db, p, report_id)
    return _file(db, r, p.user.id, {"by": "doctor", "clinic_id": str(viewer), "consent_used": consent})


def add_results(db: Session, p: Principal, report_id: uuid.UUID, data: ResultsIn) -> ReportOut:
    r, _, _, consent = _doctor_report(db, p, report_id, lock=True)
    if r.error_marked_at is not None:
        raise AppError(409, "entered_in_error", "This report was marked as entered in error")
    for line in data.results:
        name, unit, low, high, ref = line.name, line.unit, line.ref_low, line.ref_high, line.ref_text
        if line.parameter_id is not None:
            param = db.scalar(
                select(LabTestParameter)
                .join(LabTest, LabTest.id == LabTestParameter.test_id)
                .where(LabTestParameter.id == line.parameter_id, _scope(p))
            )
            if param is None:
                raise AppError(422, "validation_error", "Unknown test value")
            name = name or param.name
            unit = unit or param.unit
            if low is None and high is None and ref is None:
                low, high, ref = param.ref_low, param.ref_high, param.ref_text
        try:
            number: float | None = float(line.value.replace(",", "").strip())
        except ValueError:
            number = None
        flag: str | None = line.flag
        flag_source = "lab" if flag else None
        if flag is None and number is not None and (low is not None or high is not None):
            flag = "normal"
            if low is not None and number < low:
                flag = "low"
            elif high is not None and number > high:
                flag = "high"
            flag_source = "rule"
        db.add(
            ReportResult(
                report_id=r.id,
                name=(name or "").strip(),
                value=line.value.strip(),
                value_number=number,
                unit=unit,
                ref_low=low,
                ref_high=high,
                ref_text=ref,
                flag=flag,
                flag_source=flag_source,
                entered_by=p.user.id,
            )
        )
    _audit_report(db, r, p.user.id, "report.results", {"count": len(data.results)})
    db.commit()
    return report_out(db, r, doctor_view=True, via_consent=consent)


def void_result(db: Session, p: Principal, result_id: uuid.UUID, reason: str) -> ReportOut:
    x = db.get(ReportResult, result_id)
    if x is None:
        raise not_found("Result")
    r, _, _, consent = _doctor_report(db, p, x.report_id, lock=True)
    if x.voided_at is not None:
        raise AppError(409, "already_voided", "This result was already voided")
    x.voided_at, x.voided_by, x.void_reason = _now(), p.user.id, reason.strip()
    _audit_report(db, r, p.user.id, "report.result_void", {"result_id": str(x.id), "reason": x.void_reason})
    db.commit()
    return report_out(db, r, doctor_view=True, via_consent=consent)


def review(db: Session, p: Principal, report_id: uuid.UUID, data: ReviewIn) -> ReportOut:
    r, doctor, _, consent = _doctor_report(db, p, report_id, lock=True)
    if r.error_marked_at is not None:
        raise AppError(409, "entered_in_error", "This report was marked as entered in error")
    if data.follow_up_consultation_id is not None:
        c = db.get(Consultation, data.follow_up_consultation_id)
        if c is None or c.patient_id != r.patient_id or c.doctor_id != doctor.id:
            raise AppError(422, "validation_error", "Link a consultation of yours with this patient")
    db.add(
        ReportReview(
            report_id=r.id,
            doctor_user_id=p.user.id,
            note=data.note.strip(),
            follow_up_consultation_id=data.follow_up_consultation_id,
        )
    )
    _audit_report(db, r, p.user.id, "report.review", {})
    db.commit()
    return report_out(db, r, doctor_view=True, via_consent=consent)


def mark_error(db: Session, p: Principal, report_id: uuid.UUID, reason: str) -> ReportOut:
    r, doctor, _, consent = _doctor_report(db, p, report_id, lock=True)
    if r.clinic_id not in _treating_clinics(db, doctor, r.patient_id):
        raise forbidden("Only the clinic that holds a report can mark it")
    if r.error_marked_at is not None:
        raise AppError(409, "entered_in_error", "Already marked")
    r.error_marked_at, r.error_marked_by, r.error_reason = _now(), p.user.id, reason.strip()
    _audit_report(db, r, p.user.id, "report.entered_in_error", {"reason": r.error_reason})
    db.commit()
    return report_out(db, r, doctor_view=True, via_consent=consent)


# ---------------- patient ----------------


def patient_reports(db: Session, user: User, patient_id: uuid.UUID) -> list[ReportOut]:
    patient = patients.get_records(db, user, patient_id)
    rows = db.scalars(
        select(Report)
        .where(
            Report.patient_id == patient.id,
            Report.error_marked_at.is_(None),
            Report.withdrawn_at.is_(None),
        )
        .order_by(Report.report_date.desc(), Report.created_at.desc())
        .limit(200)
    )
    return [report_out(db, r, doctor_view=False, via_consent=False) for r in rows]


def patient_orders(db: Session, user: User, patient_id: uuid.UUID) -> list[PatientOrder]:
    patient = patients.get_records(db, user, patient_id)
    orders = db.scalars(
        select(LabOrder)
        .where(LabOrder.patient_id == patient.id)
        .order_by(LabOrder.created_at.desc())
        .limit(200)
    )
    out = []
    for o in orders:
        full = _order_out(db, o, None)
        out.append(
            PatientOrder(
                id=o.id,
                reference=o.reference,
                status=full.status,
                clinic_name=full.clinic_name,
                doctor_name=full.doctor_name,
                tests=[i.name for i in full.items],
                created_at=o.created_at,
            )
        )
    return out


def patient_file(db: Session, user: User, report_id: uuid.UUID) -> tuple[bytes, str, str]:
    r = db.scalar(
        select(Report)
        .join(Patient, Patient.id == Report.patient_id)
        .where(
            Report.id == report_id,
            Patient.owner_user_id == user.id,
            Report.error_marked_at.is_(None),
            Report.withdrawn_at.is_(None),
        )
    )
    if r is None:
        raise not_found("Report")
    patients.get_records(db, user, r.patient_id)
    return _file(db, r, user.id, {"by": "patient"})
