"""Invoices, payments and refunds. Money rows are never edited: corrections are new, approved records."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.appointments.models import Appointment
from app.modules.audit import service as audit
from app.modules.billing import pdf
from app.modules.billing.models import ZERO, BillingService, Invoice, InvoiceLine, Payment, Refund
from app.modules.billing.schemas import (
    BillableAppointment,
    CancelIn,
    DaySummary,
    DecisionIn,
    InvoiceIn,
    InvoiceOut,
    InvoiceSummary,
    LineOut,
    MethodTotal,
    Options,
    PaymentIn,
    PaymentOut,
    RefundIn,
    RefundOut,
    ServiceIn,
    ServiceOut,
    ServiceUpdate,
    SettingsIn,
    SettingsOut,
)
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.identity.models import User
from app.modules.notifications import service as notify
from app.modules.patients import service as patients
from app.modules.patients.models import ClinicRegistration, Patient
from app.modules.tenants.models import Clinic, Tenant

BILLABLE = ("confirmed", "checked_in", "waiting", "in_consultation", "completed")


def _round(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _now() -> datetime:
    return datetime.now(UTC)


def _name(p: Patient) -> str:
    return f"{p.first_name} {p.last_name or ''}".strip()


def balance_of(i: Invoice) -> Decimal:
    return ZERO if i.cancelled_at else i.total - i.paid + i.reversed


def _held(i: Invoice) -> Decimal:
    return i.paid - i.reversed - i.refunded


def status_of(i: Invoice) -> str:
    if i.cancelled_at:
        return "cancelled"
    if balance_of(i) > 0:
        return "partly_paid" if i.paid - i.reversed > 0 else "unpaid"
    if i.refunded > 0:
        return "refunded" if _held(i) == 0 else "partly_refunded"
    return "paid"


def _clinic(db: Session, p: Principal, clinic_id: uuid.UUID, perm: Perm = Perm.BILLING_MANAGE) -> Clinic:
    clinic = db.get(Clinic, clinic_id)
    if clinic is None or clinic.tenant_id != p.tenant_id or not p.can(Perm.BILLING_MANAGE, clinic.id):
        raise not_found("Clinic")
    if not p.can(perm, clinic.id):
        raise forbidden()
    return clinic


def _invoice(
    db: Session, p: Principal, invoice_id: uuid.UUID, perm: Perm = Perm.BILLING_MANAGE, lock: bool = False
) -> Invoice:
    stmt = select(Invoice).where(Invoice.id == invoice_id, Invoice.tenant_id == p.tenant_id)
    i = db.scalar(stmt.with_for_update() if lock else stmt)
    if i is None or not p.can(Perm.BILLING_MANAGE, i.clinic_id):
        raise not_found("Invoice")
    if not p.can(perm, i.clinic_id):
        raise forbidden()
    return i


def _next_number(db: Session, clinic: Clinic, kind: str, prefix: str) -> str:
    n = db.execute(
        text(
            "INSERT INTO billing_counters (clinic_id, kind, last_value) VALUES (:c, :k, 1) "
            "ON CONFLICT (clinic_id, kind) DO UPDATE "
            "SET last_value = billing_counters.last_value + 1 RETURNING last_value"
        ),
        {"c": clinic.id, "k": kind},
    ).scalar_one()
    return f"{prefix}-{clinic.code}-{n:06d}"


def _log(db: Session, p: Principal, action: str, resource: Any, kind: str, details: dict | None = None):
    audit.record(
        db,
        action=action,
        resource_type=kind,
        resource_id=resource.id,
        actor_user_id=p.user.id,
        tenant_id=resource.tenant_id,
        details=details or {},
    )


# ---------------- settings and price list ----------------


def _settings(clinic: Clinic) -> SettingsOut:
    s = (clinic.settings or {}).get("billing") or {}
    return SettingsOut(allow_partial=bool(s.get("allow_partial")), tax_registration=s.get("tax_registration"))


def get_settings(db: Session, p: Principal, clinic_id: uuid.UUID) -> SettingsOut:
    return _settings(_clinic(db, p, clinic_id))


def save_settings(db: Session, p: Principal, data: SettingsIn) -> SettingsOut:
    clinic = _clinic(db, p, data.clinic_id, Perm.BILLING_ADMIN)
    values = data.model_dump(exclude={"clinic_id"})
    clinic.settings = {**(clinic.settings or {}), "billing": values}
    audit.record(
        db,
        action="billing.settings",
        resource_type="clinic",
        resource_id=clinic.id,
        actor_user_id=p.user.id,
        tenant_id=clinic.tenant_id,
        details=values,
    )
    db.commit()
    return _settings(clinic)


def _service_out(s: BillingService) -> ServiceOut:
    return ServiceOut(id=s.id, name=s.name, price=s.price, tax_rate=s.tax_rate, active=s.active)


def _services(db: Session, clinic_id: uuid.UUID, active_only: bool = False) -> list[ServiceOut]:
    stmt = select(BillingService).where(BillingService.clinic_id == clinic_id)
    if active_only:
        stmt = stmt.where(BillingService.active)
    return [_service_out(s) for s in db.scalars(stmt.order_by(BillingService.name))]


def list_services(db: Session, p: Principal, clinic_id: uuid.UUID) -> list[ServiceOut]:
    return _services(db, _clinic(db, p, clinic_id).id)


def create_service(db: Session, p: Principal, data: ServiceIn) -> ServiceOut:
    clinic = _clinic(db, p, data.clinic_id, Perm.BILLING_ADMIN)
    dup = db.scalar(
        select(BillingService.id).where(
            BillingService.clinic_id == clinic.id, func.lower(BillingService.name) == data.name.lower()
        )
    )
    if dup:
        raise AppError(409, "duplicate_service", "The price list already has this service")
    s = BillingService(tenant_id=clinic.tenant_id, **data.model_dump())
    db.add(s)
    db.flush()
    _log(db, p, "billing.service_create", s, "billing_service", {"price": str(s.price)})
    db.commit()
    return _service_out(s)


def update_service(db: Session, p: Principal, service_id: uuid.UUID, data: ServiceUpdate) -> ServiceOut:
    s = db.get(BillingService, service_id)
    if s is None or s.tenant_id != p.tenant_id or not p.can(Perm.BILLING_MANAGE, s.clinic_id):
        raise not_found("Service")
    if not p.can(Perm.BILLING_ADMIN, s.clinic_id):
        raise forbidden()
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    for k, v in changes.items():
        setattr(s, k, v)
    _log(db, p, "billing.service_update", s, "billing_service", {k: str(v) for k, v in changes.items()})
    db.commit()
    return _service_out(s)


# ---------------- invoices ----------------


def _billable(db: Session, clinic: Clinic, appointment_id: uuid.UUID) -> BillableAppointment:
    row = db.execute(
        select(Appointment, Patient, User.full_name, DoctorClinic)
        .join(Patient, Patient.id == Appointment.patient_id)
        .join(DoctorProfile, DoctorProfile.id == Appointment.doctor_id)
        .join(User, User.id == DoctorProfile.user_id)
        .join(
            DoctorClinic,
            (DoctorClinic.doctor_id == Appointment.doctor_id) & (DoctorClinic.clinic_id == clinic.id),
        )
        .where(Appointment.id == appointment_id, Appointment.clinic_id == clinic.id)
    ).first()
    if row is None:
        raise not_found("Appointment")
    a, patient, doctor, fees = row
    existing = db.scalar(
        select(Invoice.number)
        .join(InvoiceLine, InvoiceLine.invoice_id == Invoice.id)
        .where(
            Invoice.appointment_id == a.id,
            Invoice.cancelled_at.is_(None),
            InvoiceLine.kind == "consultation",
        )
    )
    return BillableAppointment(
        id=a.id,
        reference=a.reference,
        patient_id=patient.id,
        patient_name=_name(patient),
        doctor_name=doctor,
        start_at=a.start_at,
        consultation_fee=fees.consultation_fee,
        follow_up_fee=fees.follow_up_fee,
        invoice_number=existing,
    )


def options(db: Session, p: Principal, clinic_id: uuid.UUID, appointment_id: uuid.UUID | None) -> Options:
    clinic = _clinic(db, p, clinic_id)
    return Options(
        services=_services(db, clinic.id, active_only=True),
        appointment=_billable(db, clinic, appointment_id) if appointment_id else None,
    )


def _snapshot(db: Session, clinic: Clinic, patient: Patient) -> dict[str, Any]:
    address = clinic.address or {}
    tenant = db.get(Tenant, clinic.tenant_id)
    number = db.scalar(
        select(ClinicRegistration.clinic_patient_number).where(
            ClinicRegistration.clinic_id == clinic.id, ClinicRegistration.patient_id == patient.id
        )
    )
    return {
        "clinic": {
            "name": clinic.name,
            # named order: the database does not keep the order the fields were written in
            "address_line": ", ".join(
                str(address[k])
                for k in ("line1", "line2", "city", "state", "postal_code", "country")
                if address.get(k)
            ),
            "phone": clinic.phone,
            "email": clinic.email,
            "organisation": tenant.name if tenant else None,
            "tax_registration": _settings(clinic).tax_registration,
            "timezone": clinic.timezone,
        },
        "patient": {"name": _name(patient), "number": number},
    }


def _line(
    position: int,
    kind: str,
    description: str,
    quantity: int,
    price: Decimal,
    discount: Decimal,
    tax_rate: Decimal = ZERO,
    service_id: uuid.UUID | None = None,
) -> InvoiceLine:
    gross = price * quantity
    if discount > gross:
        raise AppError(422, "discount_too_large", f"The discount on {description} is more than its price")
    tax = _round((gross - discount) * tax_rate / 100)
    return InvoiceLine(
        position=position,
        kind=kind,
        service_id=service_id,
        description=description,
        quantity=quantity,
        unit_price=price,
        discount=discount,
        tax_rate=tax_rate,
        tax=tax,
        amount=gross - discount + tax,
    )


def _invoice_lines(
    db: Session, p: Principal, clinic: Clinic, appt: Appointment | None, data: InvoiceIn
) -> list[InvoiceLine]:
    if data.consultation_discount or any(x.discount for x in data.items):
        if not p.can(Perm.BILLING_ADMIN, clinic.id):
            raise AppError(403, "discount_not_allowed", "Only a clinic admin can give a discount")
        if len((data.discount_reason or "").strip()) < 3:
            raise AppError(422, "discount_reason_required", "Say why the discount is given")
    lines: list[InvoiceLine] = []
    if data.consultation:
        if appt is None:
            raise AppError(422, "appointment_required", "A consultation fee belongs to an appointment")
        if appt.status not in BILLABLE:
            raise AppError(
                409, "not_billable", f"A {appt.status.replace('_', ' ')} appointment is not billed"
            )
        info = _billable(db, clinic, appt.id)
        if info.invoice_number:
            message = f"The consultation is already on invoice {info.invoice_number}"
            raise AppError(409, "already_invoiced", message)
        follow_up = data.consultation == "follow_up"
        label = "Follow-up consultation" if follow_up else "Consultation"
        price = info.follow_up_fee if follow_up else info.consultation_fee
        description = f"{label} with {info.doctor_name}"
        lines.append(_line(1, "consultation", description, 1, price, data.consultation_discount))
    for item in data.items:
        s = db.get(BillingService, item.service_id)
        if s is None or s.clinic_id != clinic.id or not s.active:
            raise not_found("Service")
        position = len(lines) + 1
        lines.append(
            _line(position, "service", s.name, item.quantity, s.price, item.discount, s.tax_rate, s.id)
        )
    if not lines:
        raise AppError(422, "empty_invoice", "Add a consultation fee or a service")
    return lines


def create_invoice(db: Session, p: Principal, data: InvoiceIn) -> InvoiceOut:
    clinic = _clinic(db, p, data.clinic_id)
    appt: Appointment | None = None
    if data.appointment_id:
        appt = db.scalar(
            select(Appointment)
            .where(Appointment.id == data.appointment_id, Appointment.clinic_id == clinic.id)
            .with_for_update()
        )
        if appt is None:
            raise not_found("Appointment")
        if data.patient_id and data.patient_id != appt.patient_id:
            raise AppError(422, "patient_mismatch", "The appointment is for a different patient")
    patient_id = appt.patient_id if appt else data.patient_id
    if patient_id is None:
        raise AppError(422, "patient_required", "Choose an appointment or a patient")
    # the registration row is locked so that a double submission is handled one at a time
    registration = db.scalar(
        select(ClinicRegistration)
        .where(ClinicRegistration.clinic_id == clinic.id, ClinicRegistration.patient_id == patient_id)
        .with_for_update()
    )
    if registration is None:
        raise not_found("Patient")
    patient = db.get(Patient, patient_id)
    assert patient is not None

    again = db.scalar(
        select(Invoice).where(Invoice.clinic_id == clinic.id, Invoice.idempotency_key == data.idempotency_key)
    )
    if again:
        if again.patient_id != patient_id or again.appointment_id != data.appointment_id:
            raise AppError(409, "key_reused", "This request key was already used for another invoice")
        return _out(db, p, again)

    lines = _invoice_lines(db, p, clinic, appt, data)
    discount = sum((x.discount for x in lines), ZERO)
    invoice = Invoice(
        tenant_id=clinic.tenant_id,
        clinic_id=clinic.id,
        patient_id=patient_id,
        appointment_id=data.appointment_id,
        number=_next_number(db, clinic, "invoice", "INV"),
        idempotency_key=data.idempotency_key,
        subtotal=sum((x.unit_price * x.quantity for x in lines), ZERO),
        discount=discount,
        tax=sum((x.tax for x in lines), ZERO),
        total=sum((x.amount for x in lines), ZERO),
        discount_reason=(data.discount_reason or "").strip() if discount else None,
        snapshot=_snapshot(db, clinic, patient),
        issued_by=p.user.id,
    )
    db.add(invoice)
    db.flush()
    for x in lines:
        x.invoice_id = invoice.id
        db.add(x)
    _log(db, p, "invoice.issue", invoice, "invoice", {"number": invoice.number, "total": str(invoice.total)})
    db.commit()
    db.refresh(invoice)
    return _out(db, p, invoice)


def _lines(db: Session, invoice_id: uuid.UUID) -> list[InvoiceLine]:
    stmt = select(InvoiceLine).where(InvoiceLine.invoice_id == invoice_id).order_by(InvoiceLine.position)
    return list(db.scalars(stmt))


def _payments(db: Session, invoice_id: uuid.UUID) -> list[Payment]:
    stmt = select(Payment).where(Payment.invoice_id == invoice_id).order_by(Payment.received_at)
    return list(db.scalars(stmt))


def _refunds(db: Session, invoice_id: uuid.UUID) -> list[Refund]:
    stmt = select(Refund).where(Refund.invoice_id == invoice_id).order_by(Refund.requested_at)
    return list(db.scalars(stmt))


def _summary(db: Session, i: Invoice, waiting: bool) -> InvoiceSummary:
    clinic, patient = db.get(Clinic, i.clinic_id), db.get(Patient, i.patient_id)
    assert clinic is not None and patient is not None
    return InvoiceSummary(
        id=i.id,
        number=i.number,
        issued_at=i.issued_at,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        patient_name=_name(patient),
        total=i.total,
        balance=balance_of(i),
        status=status_of(i),
        refund_waiting=waiting,
    )


def _plain(kind: str) -> str:
    """What a bill says to someone who may not see the patient's records."""
    return "Consultation" if kind == "consultation" else "Service"


def _out(db: Session, p: Principal | None, i: Invoice, *, masked: bool = False) -> InvoiceOut:
    """`p` is None for the patient's own view, which omits staff reasons."""
    refunds = _refunds(db, i.id)
    held_back: dict[uuid.UUID, Decimal] = {}
    for r in refunds:
        if r.status != "rejected":
            held_back[r.payment_id] = held_back.get(r.payment_id, ZERO) + r.amount
    clinic = db.get(Clinic, i.clinic_id)
    assert clinic is not None
    appt = db.get(Appointment, i.appointment_id) if i.appointment_id else None
    lines = [
        LineOut(
            description=_plain(x.kind) if masked else x.description,
            quantity=x.quantity,
            unit_price=x.unit_price,
            discount=x.discount,
            tax_rate=x.tax_rate,
            tax=x.tax,
            amount=x.amount,
        )
        for x in _lines(db, i.id)
    ]
    payments = [
        PaymentOut(
            id=x.id,
            number=x.number,
            amount=x.amount,
            method=x.method,
            reference=x.reference,
            received_at=x.received_at,
            refundable=x.amount - held_back.get(x.id, ZERO),
        )
        for x in _payments(db, i.id)
    ]
    refunds_out = [
        RefundOut(
            id=r.id,
            payment_id=r.payment_id,
            kind=r.kind,
            amount=r.amount,
            reason=r.reason if p else None,
            status=r.status,
            requested_at=r.requested_at,
            requested_by_me=bool(p and r.requested_by == p.user.id),
            decision_note=r.decision_note if p else None,
        )
        for r in refunds
    ]
    base = _summary(db, i, any(r.status == "requested" for r in refunds))
    return InvoiceOut(
        **base.model_dump(),
        appointment_reference=appt.reference if appt else None,
        subtotal=i.subtotal,
        discount=i.discount,
        tax=i.tax,
        paid=i.paid,
        refunded=i.refunded,
        discount_reason=i.discount_reason if p else None,
        cancel_reason=i.cancel_reason if p else None,
        allow_partial=_settings(clinic).allow_partial,
        lines=lines,
        payments=payments,
        refunds=refunds_out,
    )


def get_invoice(db: Session, p: Principal, invoice_id: uuid.UUID) -> InvoiceOut:
    return _out(db, p, _invoice(db, p, invoice_id))


def _day(clinic: Clinic, on: date) -> tuple[datetime, datetime]:
    start = datetime.combine(on, time.min, ZoneInfo(clinic.timezone))
    return start, start + timedelta(days=1)


def list_invoices(
    db: Session, p: Principal, clinic_id: uuid.UUID, status: str | None, q: str | None, on: date | None
) -> list[InvoiceSummary]:
    clinic = _clinic(db, p, clinic_id)
    stmt = (
        select(Invoice).join(Patient, Patient.id == Invoice.patient_id).where(Invoice.clinic_id == clinic.id)
    )
    owed = Invoice.total - Invoice.paid + Invoice.reversed
    if status == "pending":
        stmt = stmt.where(Invoice.cancelled_at.is_(None), owed > 0)
    elif status == "paid":
        stmt = stmt.where(Invoice.cancelled_at.is_(None), owed <= 0)
    elif status == "cancelled":
        stmt = stmt.where(Invoice.cancelled_at.is_not(None))
    elif status == "refund_waiting":
        stmt = stmt.where(Invoice.id.in_(select(Refund.invoice_id).where(Refund.status == "requested")))
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.outerjoin(Appointment, Appointment.id == Invoice.appointment_id).where(
            or_(
                Invoice.number.ilike(like, escape="\\"),
                Appointment.reference.ilike(like, escape="\\"),
                func.concat_ws(" ", Patient.first_name, Patient.last_name).ilike(like, escape="\\"),
            )
        )
    if on:
        start, end = _day(clinic, on)
        stmt = stmt.where(Invoice.issued_at >= start, Invoice.issued_at < end)
    rows = list(db.scalars(stmt.order_by(Invoice.issued_at.desc()).limit(200)))
    ids = [i.id for i in rows]
    waiting_stmt = select(Refund.invoice_id).where(Refund.status == "requested", Refund.invoice_id.in_(ids))
    waiting = set(db.scalars(waiting_stmt))
    return [_summary(db, i, i.id in waiting) for i in rows]


def cancel_invoice(db: Session, p: Principal, invoice_id: uuid.UUID, data: CancelIn) -> InvoiceOut:
    i = _invoice(db, p, invoice_id, Perm.BILLING_ADMIN, lock=True)
    if i.cancelled_at:
        raise AppError(409, "already_cancelled", "This invoice is already cancelled")
    if _held(i) != 0:
        raise AppError(409, "money_held", "Refund or reverse the money received before cancelling")
    if any(r.status == "requested" for r in _refunds(db, i.id)):
        raise AppError(409, "refund_waiting", "Decide the waiting refund request first")
    i.cancelled_at, i.cancelled_by, i.cancel_reason = _now(), p.user.id, data.reason
    _log(db, p, "invoice.cancel", i, "invoice", {"number": i.number, "reason": data.reason})
    db.commit()
    return _out(db, p, i)


# ---------------- payments and refunds ----------------


def pay(db: Session, p: Principal, invoice_id: uuid.UUID, data: PaymentIn) -> InvoiceOut:
    i = _invoice(db, p, invoice_id, lock=True)
    again = db.scalar(
        select(Payment).where(
            Payment.clinic_id == i.clinic_id, Payment.idempotency_key == data.idempotency_key
        )
    )
    if again:
        if (again.invoice_id, again.amount, again.method) != (i.id, data.amount, data.method):
            raise AppError(409, "key_reused", "This request key was already used for another payment")
        return _out(db, p, i)
    if i.cancelled_at:
        raise AppError(409, "cancelled", "A cancelled invoice takes no payment")
    due = balance_of(i)
    if data.amount > due:
        raise AppError(422, "overpayment", f"Only {due} is due on this invoice")
    clinic = db.get(Clinic, i.clinic_id)
    assert clinic is not None
    if data.amount != due and not _settings(clinic).allow_partial:
        raise AppError(422, "partial_not_allowed", f"This clinic takes the full amount: {due}")
    reference = (data.reference or "").strip() or None
    if data.method != "cash" and reference is None:
        raise AppError(422, "reference_required", "Enter the transaction reference")
    payment = Payment(
        tenant_id=i.tenant_id,
        clinic_id=i.clinic_id,
        invoice_id=i.id,
        number=_next_number(db, clinic, "receipt", "RCT"),
        amount=data.amount,
        method=data.method,
        reference=reference,
        idempotency_key=data.idempotency_key,
        received_by=p.user.id,
    )
    db.add(payment)
    i.paid = i.paid + data.amount
    db.flush()
    details = {"invoice": i.number, "amount": str(data.amount), "method": data.method}
    _log(db, p, "payment.record", payment, "payment", details)
    notify.emit(
        db,
        "payment_receipt",
        clinic_id=i.clinic_id,
        patient_id=i.patient_id,
        key=payment.id,
        amount=pdf.money(payment.amount),
        number=payment.number,
    )
    db.commit()
    return _out(db, p, i)


def request_refund(db: Session, p: Principal, invoice_id: uuid.UUID, data: RefundIn) -> InvoiceOut:
    i = _invoice(db, p, invoice_id, lock=True)
    payment = db.scalar(select(Payment).where(Payment.id == data.payment_id, Payment.invoice_id == i.id))
    if payment is None:
        raise not_found("Payment")
    taken = sum(
        (r.amount for r in _refunds(db, i.id) if r.payment_id == payment.id and r.status != "rejected"), ZERO
    )
    if data.amount > payment.amount - taken:
        raise AppError(422, "refund_too_large", f"Only {payment.amount - taken} of this payment is left")
    r = Refund(
        tenant_id=i.tenant_id,
        clinic_id=i.clinic_id,
        invoice_id=i.id,
        payment_id=payment.id,
        kind=data.kind,
        amount=data.amount,
        reason=data.reason,
        requested_by=p.user.id,
    )
    db.add(r)
    db.flush()
    details = {"invoice": i.number, "amount": str(data.amount), "kind": data.kind}
    _log(db, p, "refund.request", r, "refund", details)
    db.commit()
    return _out(db, p, i)


def decide_refund(db: Session, p: Principal, refund_id: uuid.UUID, data: DecisionIn) -> InvoiceOut:
    found = db.get(Refund, refund_id)
    if found is None or found.tenant_id != p.tenant_id:
        raise not_found("Refund")
    i = _invoice(db, p, found.invoice_id, Perm.BILLING_ADMIN, lock=True)
    db.refresh(found)  # read again now that the invoice is locked
    if found.status != "requested":
        raise AppError(409, "already_decided", "This request has already been decided")
    if found.requested_by == p.user.id:
        raise AppError(403, "own_request", "Someone else has to approve your request")
    payment = db.get(Payment, found.payment_id)
    assert payment is not None
    found.status = "approved" if data.approve else "rejected"
    found.decided_by, found.decided_at = p.user.id, _now()
    found.decision_note = (data.note or "").strip() or None
    if data.approve:
        found.method = data.method or payment.method
        found.reference = (data.reference or "").strip() or None
        if found.kind == "refund":
            i.refunded = i.refunded + found.amount
        else:
            i.reversed = i.reversed + found.amount
    details = {"invoice": i.number, "amount": str(found.amount)}
    _log(db, p, f"refund.{found.status}", found, "refund", details)
    db.commit()
    return _out(db, p, i)


def day_summary(db: Session, p: Principal, clinic_id: uuid.UUID, on: date | None) -> DaySummary:
    clinic = _clinic(db, p, clinic_id)
    start, end = _day(clinic, on or datetime.now(ZoneInfo(clinic.timezone)).date())
    received_rows = db.execute(
        select(Payment.method, func.sum(Payment.amount))
        .where(Payment.clinic_id == clinic.id, Payment.received_at >= start, Payment.received_at < end)
        .group_by(Payment.method)
    )
    received = {m: v for m, v in received_rows}
    returned_rows = db.execute(
        select(Refund.method, func.sum(Refund.amount))
        .where(
            Refund.clinic_id == clinic.id,
            Refund.status == "approved",
            Refund.decided_at >= start,
            Refund.decided_at < end,
        )
        .group_by(Refund.method)
    )
    returned = {str(m): v for m, v in returned_rows}
    methods = [
        MethodTotal(method=m, received=received.get(m, ZERO), returned=returned.get(m, ZERO))
        for m in sorted({*received, *returned})
    ]
    owed = db.scalar(
        select(func.sum(Invoice.total - Invoice.paid + Invoice.reversed)).where(
            Invoice.clinic_id == clinic.id, Invoice.cancelled_at.is_(None)
        )
    )
    took = sum((x.received for x in methods), ZERO)
    gave = sum((x.returned for x in methods), ZERO)
    return DaySummary(
        methods=methods, received=took, returned=gave, net=took - gave, outstanding=owed or ZERO
    )


# ---------------- documents ----------------


def _local(clinic: dict[str, Any], at: datetime) -> str:
    return at.astimezone(ZoneInfo(clinic["timezone"])).strftime("%d %b %Y, %H:%M")


def _invoice_pdf(db: Session, i: Invoice, masked: bool) -> tuple[bytes, str]:
    lines = [
        {
            "description": _plain(x.kind) if masked else x.description,
            "quantity": x.quantity,
            "unit_price": x.unit_price,
            "discount": x.discount,
            "tax_rate": x.tax_rate,
            "tax": x.tax,
            "amount": x.amount,
        }
        for x in _lines(db, i.id)
    ]
    totals = [("Subtotal", i.subtotal), ("Discount", i.discount), ("Tax", i.tax), ("Total", i.total)]
    totals += [("Paid", i.paid - i.reversed), ("Refunded", i.refunded), ("Balance due", balance_of(i))]
    issued = _local(i.snapshot["clinic"], i.issued_at)
    content = pdf.invoice(i.snapshot, i.number, issued, lines, totals, i.cancelled_at is not None)
    return content, f"{i.number}.pdf"


def _receipt_pdf(db: Session, i: Invoice, x: Payment) -> tuple[bytes, str]:
    returned = sum(
        (r.amount for r in _refunds(db, i.id) if r.payment_id == x.id and r.status == "approved"), ZERO
    )
    content = pdf.receipt(
        i.snapshot,
        x.number,
        i.number,
        _local(i.snapshot["clinic"], x.received_at),
        x.amount,
        x.method,
        x.reference,
        returned,
    )
    return content, f"{x.number}.pdf"


def invoice_pdf(db: Session, p: Principal, invoice_id: uuid.UUID) -> tuple[bytes, str]:
    i = _invoice(db, p, invoice_id)
    _log(db, p, "invoice.download", i, "invoice", {"number": i.number, "by": "staff"})
    db.commit()
    return _invoice_pdf(db, i, masked=False)


def receipt_pdf(db: Session, p: Principal, payment_id: uuid.UUID) -> tuple[bytes, str]:
    x = db.get(Payment, payment_id)
    if x is None or x.tenant_id != p.tenant_id or not p.can(Perm.BILLING_MANAGE, x.clinic_id):
        raise not_found("Receipt")
    i = db.get(Invoice, x.invoice_id)
    assert i is not None
    _log(db, p, "receipt.download", x, "payment", {"number": x.number, "by": "staff"})
    db.commit()
    return _receipt_pdf(db, i, x)


# ---------------- the patient's side ----------------


def list_for_patient(db: Session, user: User, patient_id: uuid.UUID) -> list[InvoiceOut]:
    patient = patients.get_own(db, user, patient_id)
    masked = not patients.records_open(patient)
    stmt = select(Invoice).where(Invoice.patient_id == patient.id).order_by(Invoice.issued_at.desc())
    return [_out(db, None, i, masked=masked) for i in db.scalars(stmt.limit(100))]


def _own_invoice(db: Session, user: User, invoice_id: uuid.UUID, what: str) -> tuple[Invoice, bool]:
    row = db.execute(
        select(Invoice, Patient)
        .join(Patient, Patient.id == Invoice.patient_id)
        .where(Invoice.id == invoice_id, Patient.owner_user_id == user.id)
    ).first()
    if row is None:
        raise not_found(what)
    return row[0], not patients.records_open(row[1])


def _patient_download(db: Session, user: User, i: Invoice, action: str) -> None:
    audit.record(
        db,
        action=action,
        resource_type="invoice",
        resource_id=i.id,
        actor_user_id=user.id,
        tenant_id=i.tenant_id,
        details={"number": i.number, "by": "patient"},
    )
    db.commit()


def patient_invoice_pdf(db: Session, user: User, invoice_id: uuid.UUID) -> tuple[bytes, str]:
    i, masked = _own_invoice(db, user, invoice_id, "Invoice")
    _patient_download(db, user, i, "invoice.download")
    return _invoice_pdf(db, i, masked)


def patient_receipt_pdf(db: Session, user: User, payment_id: uuid.UUID) -> tuple[bytes, str]:
    x = db.get(Payment, payment_id)
    if x is None:
        raise not_found("Receipt")
    i, _ = _own_invoice(db, user, x.invoice_id, "Receipt")
    _patient_download(db, user, i, "receipt.download")
    return _receipt_pdf(db, i, x)
