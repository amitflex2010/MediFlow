"""Operational and money figures, calculated from the live records so they always reconcile.
All dates are the clinic's own."""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.analytics.schemas import AnalyticsOut, Cell, Stat, Table
from app.modules.appointments.models import Appointment
from app.modules.billing.models import ZERO, Invoice, InvoiceLine, Payment, Refund
from app.modules.doctors.models import DoctorProfile, DoctorSpecialization, Specialization
from app.modules.identity.models import User
from app.modules.patients.models import Patient
from app.modules.prescriptions.models import Prescription
from app.modules.tenants.models import Clinic

ATTENDED = ("checked_in", "waiting", "in_consultation", "completed")
FOLLOW_UP_GRACE = timedelta(days=14)
MAX_DAYS = 366


class Range:
    """A span of the clinic's days, grouped by day, week (starting Monday) or month."""

    def __init__(self, clinic: Clinic, date_from: date | None, date_to: date | None, group: str):
        self.zone = ZoneInfo(clinic.timezone)
        self.today = datetime.now(self.zone).date()
        self.last = date_to or self.today
        self.first = date_from or self.last - timedelta(days=29)
        if self.first > self.last or (self.last - self.first).days >= MAX_DAYS:
            raise AppError(422, "bad_range", "Choose a range of one day up to a year")
        self.group = group
        self.start = datetime.combine(self.first, time(), self.zone).astimezone(UTC)
        self.end = datetime.combine(self.last + timedelta(days=1), time(), self.zone).astimezone(UTC)

    def local(self, at: datetime) -> date:
        return at.astimezone(self.zone).date()

    def period(self, day: date) -> str:
        if self.group == "month":
            return f"{day:%Y-%m}"
        if self.group == "week":
            return str(day - timedelta(days=day.weekday()))
        return str(day)

    def periods(self) -> list[str]:
        days = (self.first + timedelta(days=n) for n in range((self.last - self.first).days + 1))
        return list(dict.fromkeys(self.period(d) for d in days))

    @property
    def heading(self) -> str:
        return {"day": "Day", "week": "Week from", "month": "Month"}[self.group]


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "—"


def average(values: list[float]) -> str:
    return f"{sum(values) / len(values):.0f} min" if values else "—"


def doctor_names(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    stmt = select(DoctorProfile.id, User.full_name).join(User, User.id == DoctorProfile.user_id)
    return {i: name for i, name in db.execute(stmt.where(DoctorProfile.id.in_(set(ids))))}


def specialities(db: Session, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Each doctor's primary specialisation, so an appointment is counted once."""
    rows = db.execute(
        select(DoctorSpecialization.doctor_id, Specialization.name)
        .join(Specialization, Specialization.id == DoctorSpecialization.specialization_id)
        .where(DoctorSpecialization.doctor_id.in_(set(ids)))
        .order_by(DoctorSpecialization.is_primary, Specialization.name.desc())
    )
    return {doctor: name for doctor, name in rows}  # the last one wins: primary, then first by name


def appointments_in(
    db: Session, clinic: Clinic, span: Range, doctor_id: uuid.UUID | None
) -> list[Appointment]:
    stmt = select(Appointment).where(
        Appointment.clinic_id == clinic.id,
        Appointment.start_at >= span.start,
        Appointment.start_at < span.end,
    )
    if doctor_id:
        stmt = stmt.where(Appointment.doctor_id == doctor_id)
    return list(db.scalars(stmt))


def waits(rows: list[Appointment]) -> list[float]:
    return [
        (a.consultation_started_at - a.checked_in_at).total_seconds() / 60
        for a in rows
        if a.checked_in_at and a.consultation_started_at and a.consultation_started_at >= a.checked_in_at
    ]


def durations(rows: list[Appointment]) -> list[float]:
    return [
        (a.completed_at - a.consultation_started_at).total_seconds() / 60
        for a in rows
        if a.completed_at and a.consultation_started_at and a.completed_at >= a.consultation_started_at
    ]


def follow_ups(
    db: Session, clinic: Clinic, first: date, last: date, doctor_id: uuid.UUID | None
) -> list[tuple[Prescription, bool]]:
    """Issued prescriptions asking for a follow-up in the span, each with whether the visit happened."""
    stmt = select(Prescription).where(
        Prescription.clinic_id == clinic.id,
        Prescription.status == "issued",
        Prescription.follow_up_date.between(first, last),
    )
    if doctor_id:
        stmt = stmt.where(Prescription.doctor_id == doctor_id)
    rows = list(db.scalars(stmt))
    visits: dict[tuple[uuid.UUID, uuid.UUID], list[datetime]] = defaultdict(list)
    if rows:
        for a in db.scalars(
            select(Appointment).where(
                Appointment.clinic_id == clinic.id,
                Appointment.status == "completed",
                Appointment.patient_id.in_({r.patient_id for r in rows}),
            )
        ):
            visits[(a.patient_id, a.doctor_id)].append(a.start_at)
    zone = ZoneInfo(clinic.timezone)
    out = []
    for rx in rows:
        assert rx.follow_up_date is not None and rx.issued_at is not None
        limit = rx.follow_up_date + FOLLOW_UP_GRACE
        done = any(
            at > rx.issued_at and at.astimezone(zone).date() <= limit
            for at in visits[(rx.patient_id, rx.doctor_id)]
        )
        out.append((rx, done))
    return out


def clinic_report(
    db: Session, clinic: Clinic, span: Range, doctor_id: uuid.UUID | None = None
) -> AnalyticsOut:
    rows = appointments_in(db, clinic, span, doctor_id)
    by_status = Counter(a.status for a in rows)
    attended = [a for a in rows if a.status in ATTENDED]
    seen = {a.patient_id for a in attended}
    earlier = set()
    if seen:
        earlier = set(
            db.scalars(
                select(Appointment.patient_id).where(
                    Appointment.clinic_id == clinic.id,
                    Appointment.patient_id.in_(seen),
                    Appointment.status.in_(ATTENDED),
                    Appointment.start_at < span.start,
                )
            )
        )
    # a follow-up counts only once its window has closed
    closed_to = min(span.last, span.today - FOLLOW_UP_GRACE - timedelta(days=1))
    due = follow_ups(db, clinic, span.first, closed_to, doctor_id) if closed_to >= span.first else []
    done = sum(1 for _, ok in due if ok)

    stats = [
        Stat(label="Appointments", value=str(len(rows)), how="All bookings dated in the range, any status"),
        Stat(
            label="New patients", value=str(len(seen - earlier)), how="Attended, with no earlier visit here"
        ),
        Stat(
            label="Returning patients", value=str(len(seen & earlier)), how="Attended, and had visited before"
        ),
        Stat(
            label="Cancellation rate",
            value=percent(by_status["cancelled"], len(rows)),
            how="Cancelled ÷ all bookings in the range",
        ),
        Stat(
            label="No-show rate",
            value=percent(by_status["no_show"], by_status["no_show"] + len(attended)),
            how="No-shows ÷ (no-shows + attended); cancelled and upcoming are left out",
        ),
        Stat(label="Average wait", value=average(waits(rows)), how="Check-in to start of consultation"),
        Stat(
            label="Average consultation",
            value=average(durations(rows)),
            how="Start of consultation to the visit being marked completed",
        ),
        Stat(
            label="Follow-ups completed",
            value=percent(done, len(due)) + (f" ({done} of {len(due)})" if due else ""),
            how="Due in the range and more than 14 days ago; completed by a visit with that doctor "
            "no later than 14 days after the due date",
        ),
    ]

    periods: dict[str, Counter] = {p: Counter() for p in span.periods()}
    for a in rows:
        periods[span.period(span.local(a.start_at))][a.status] += 1
    names = doctor_names(db, (a.doctor_id for a in rows))
    spec = specialities(db, (a.doctor_id for a in rows))

    def grouped(title: str, column: str, label) -> Table:
        groups: dict[str, Counter] = defaultdict(Counter)
        for a in rows:
            groups[label(a)][a.status] += 1
        return Table(
            title=title,
            columns=[column, "Appointments", "Completed", "Cancelled", "No-show"],
            rows=[
                [key, sum(c.values()), c["completed"], c["cancelled"], c["no_show"]]
                for key, c in sorted(groups.items())
            ],
        )

    tables = [
        Table(
            title="Appointments over time",
            columns=[span.heading, "Appointments", "Completed", "Cancelled", "No-show"],
            rows=[
                [p, sum(c.values()), c["completed"], c["cancelled"], c["no_show"]] for p, c in periods.items()
            ],
            chart=1,
        ),
        grouped("By doctor", "Doctor", lambda a: names.get(a.doctor_id, "Unknown")),
        grouped("By specialisation", "Specialisation", lambda a: spec.get(a.doctor_id, "Not set")),
    ]
    return AnalyticsOut(date_from=span.first, date_to=span.last, stats=stats, tables=tables)


def money_report(
    db: Session, clinic: Clinic, span: Range, doctor_id: uuid.UUID | None = None
) -> AnalyticsOut:
    invoices = {i.id: i for i in db.scalars(select(Invoice).where(Invoice.clinic_id == clinic.id))}
    visit_ids = {i.appointment_id for i in invoices.values() if i.appointment_id}
    doctor_of: dict[uuid.UUID, uuid.UUID] = {}
    if visit_ids:
        stmt = select(Appointment.id, Appointment.doctor_id).where(Appointment.id.in_(visit_ids))
        doctor_of = {a: d for a, d in db.execute(stmt)}
    if doctor_id:
        invoices = {
            k: i
            for k, i in invoices.items()
            if doctor_of.get(i.appointment_id) == doctor_id  # type: ignore[arg-type]
        }

    payments = [
        x
        for x in db.scalars(
            select(Payment).where(
                Payment.clinic_id == clinic.id,
                Payment.received_at >= span.start,
                Payment.received_at < span.end,
            )
        )
        if x.invoice_id in invoices
    ]
    returns = [
        x
        for x in db.scalars(
            select(Refund).where(
                Refund.clinic_id == clinic.id,
                Refund.status == "approved",
                Refund.decided_at >= span.start,
                Refund.decided_at < span.end,
            )
        )
        if x.invoice_id in invoices
    ]
    billed = {
        k: i for k, i in invoices.items() if i.cancelled_at is None and span.start <= i.issued_at < span.end
    }
    lines = list(db.scalars(select(InvoiceLine).where(InvoiceLine.invoice_id.in_(billed)))) if billed else []

    def total(values: Iterable[Decimal]) -> Decimal:
        return sum(values, ZERO)

    periods = {p: [ZERO, ZERO] for p in span.periods()}
    methods: dict[str, list[Decimal]] = defaultdict(lambda: [ZERO, ZERO])
    for x in payments:
        periods[span.period(span.local(x.received_at))][0] += x.amount
        methods[x.method][0] += x.amount
    for r in returns:
        assert r.decided_at is not None
        periods[span.period(span.local(r.decided_at))][1] += r.amount
        methods[str(r.method)][1] += r.amount
    names = doctor_names(db, doctor_of.values())
    by_doctor: dict[str, Decimal] = defaultdict(lambda: ZERO)
    by_service: dict[str, list] = defaultdict(lambda: [0, ZERO])
    for line in lines:
        visit = billed[line.invoice_id].appointment_id
        who = names.get(doctor_of.get(visit), "No visit") if visit else "No visit"  # type: ignore[arg-type]
        by_doctor[who] += line.amount
        what = "Consultation" if line.kind == "consultation" else line.description
        by_service[what][0] += line.quantity
        by_service[what][1] += line.amount
    owed = total(i.total - i.paid + i.reversed for i in invoices.values() if i.cancelled_at is None)
    received, returned = total(x.amount for x in payments), total(r.amount for r in returns)

    def stat(label: str, value: Decimal, how: str) -> Stat:
        return Stat(label=label, value=f"₹{value:,.2f}", how=how)

    stats = [
        stat("Received", received, "Payments recorded in the range"),
        stat("Returned", returned, "Refunds and reversals approved in the range"),
        stat("Net collected", received - returned, "Received minus returned"),
        stat(
            "Billed",
            total(i.total for i in billed.values()),
            "Invoices issued in the range and not cancelled, after discount and with tax",
        ),
        stat("Discounts", total(i.discount for i in billed.values()), "Discounts on those invoices"),
        stat("Refunds", total(r.amount for r in returns if r.kind == "refund"), "Money given back"),
        stat(
            "Reversals",
            total(r.amount for r in returns if r.kind == "reversal"),
            "Payments recorded in error",
        ),
        stat("Still owed", owed, "Unpaid on all invoices today, whatever their date"),
    ]

    def money(v: Decimal) -> Cell:
        return float(v)

    tables = [
        Table(
            title="Collections over time",
            columns=[span.heading, "Net ₹", "Received ₹", "Returned ₹"],
            rows=[[p, money(a - b), money(a), money(b)] for p, (a, b) in periods.items()],
            chart=1,
        ),
        Table(
            title="Payment methods",
            columns=["Method", "Received ₹", "Returned ₹"],
            rows=[[m.replace("_", " "), money(a), money(b)] for m, (a, b) in sorted(methods.items())],
        ),
        Table(
            title="Billed by doctor",
            columns=["Doctor", "Billed ₹"],
            rows=[[k, money(v)] for k, v in sorted(by_doctor.items())],
        ),
        Table(
            title="Billed by service",
            columns=["Service", "Quantity", "Billed ₹"],
            rows=[[k, q, money(v)] for k, (q, v) in sorted(by_service.items())],
        ),
    ]
    return AnalyticsOut(date_from=span.first, date_to=span.last, stats=stats, tables=tables)


def doctor_report(db: Session, doctor: DoctorProfile, clinics: list[Clinic], span: Range) -> AnalyticsOut:
    rows: list[Appointment] = []
    pending: list[tuple[Prescription, Clinic]] = []
    for clinic in clinics:
        rows += appointments_in(db, clinic, span, doctor.id)
        pending += [
            (rx, clinic)
            for rx, done in follow_ups(db, clinic, span.today, span.today + FOLLOW_UP_GRACE, doctor.id)
            if not done
        ]
    attended = [a for a in rows if a.status in ATTENDED]
    completed = [a for a in rows if a.status == "completed"]
    periods: dict[str, list[Appointment]] = {p: [] for p in span.periods()}
    for a in rows:
        periods[span.period(span.local(a.start_at))].append(a)
    stats = [
        Stat(label="Appointments", value=str(len(rows)), how="Bookings with you in the range, any status"),
        Stat(label="Consultations completed", value=str(len(completed)), how="Visits marked completed"),
        Stat(
            label="Patients seen",
            value=str(len({a.patient_id for a in attended})),
            how="Different patients who attended",
        ),
        Stat(label="Average consultation", value=average(durations(rows)), how="Start to completed"),
        Stat(
            label="Follow-ups coming due",
            value=str(len(pending)),
            how="Asked for on your prescriptions, due in the next 14 days, not yet done",
        ),
    ]
    names = {
        p.id: " ".join(x for x in (p.first_name, p.last_name) if x)
        for p in db.scalars(select(Patient).where(Patient.id.in_({rx.patient_id for rx, _ in pending})))
    }
    tables = [
        Table(
            title="Workload over time",
            columns=[span.heading, "Appointments", "Completed", "Patients seen", "Average consultation"],
            rows=[
                [
                    p,
                    len(group),
                    sum(1 for a in group if a.status == "completed"),
                    len({a.patient_id for a in group if a.status in ATTENDED}),
                    average(durations(group)),
                ]
                for p, group in periods.items()
            ],
            chart=1,
        ),
        Table(
            title="Follow-ups coming due",
            columns=["Due", "Patient", "Clinic"],
            rows=[
                [str(rx.follow_up_date), names.get(rx.patient_id, ""), clinic.name]
                for rx, clinic in sorted(pending, key=lambda x: str(x[0].follow_up_date))
            ],
        ),
    ]
    return AnalyticsOut(date_from=span.first, date_to=span.last, stats=stats, tables=tables)


def _safe(value: Cell) -> Cell:
    """Spreadsheets run text that starts like a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def to_csv(report: AnalyticsOut) -> str:
    import csv
    import io

    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["From", report.date_from, "To", report.date_to])
    w.writerow([])
    w.writerow(["Figure", "Value", "How it is calculated"])
    for s in report.stats:
        w.writerow([_safe(s.label), "'—" if s.value == "—" else _safe(s.value), _safe(s.how)])
    for t in report.tables:
        w.writerow([])
        w.writerow([t.title])
        w.writerow(t.columns)
        for row in t.rows:
            w.writerow([_safe(c) for c in row])
    return "﻿" + out.getvalue()  # the mark lets Excel read ₹ and Indian scripts
