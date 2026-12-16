"""The patient's home page for one family profile: what is coming, what needs doing, what is new."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import localtime
from app.modules.appointments.models import Appointment
from app.modules.billing.models import Invoice
from app.modules.billing.service import balance_of
from app.modules.doctors.models import DoctorProfile
from app.modules.identity.models import User
from app.modules.labs.models import LabOrder, Report
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.prescriptions.models import Prescription
from app.modules.records.schemas import (
    DashboardAppointment,
    DashboardOut,
    DashboardRecord,
    FollowUp,
    PendingAction,
)
from app.modules.tenants.models import Clinic

COMING = ("requested", "confirmed", "checked_in", "waiting", "in_consultation")
PAST = ("completed", "cancelled", "no_show")


def _appointments(db: Session, patient: Patient, statuses: tuple[str, ...]):
    return (
        select(Appointment, Clinic, User.full_name)
        .join(Clinic, Clinic.id == Appointment.clinic_id)
        .join(DoctorProfile, DoctorProfile.id == Appointment.doctor_id)
        .join(User, User.id == DoctorProfile.user_id)
        .where(Appointment.patient_id == patient.id, Appointment.status.in_(statuses))
    )


def _appt(a: Appointment, clinic: Clinic, doctor: str) -> DashboardAppointment:
    return DashboardAppointment(
        id=a.id,
        reference=a.reference,
        status=a.status,
        start_at=a.start_at,
        timezone=clinic.timezone,
        doctor_name=doctor,
        clinic_name=clinic.name,
    )


def _actions(db: Session, patient: Patient, upcoming: list[DashboardAppointment]) -> list[PendingAction]:
    out = []
    if patient.mobile and patient.mobile_verified_at is None:
        out.append(PendingAction(text="Verify your mobile number", link="/my/profiles"))
    if patient.email and patient.email_verified_at is None:
        out.append(PendingAction(text="Verify your email address", link="/my/profiles"))
    if not patients.owner_out(patient).profile_complete:
        out.append(PendingAction(text="Add an address and emergency contact", link="/my/profiles"))
    for a in upcoming:
        if a.status == "requested":
            text = f"{a.clinic_name} has not yet confirmed appointment {a.reference}"
            out.append(PendingAction(text=text, link="/my/appointments"))
    bills = select(Invoice).where(Invoice.patient_id == patient.id, Invoice.cancelled_at.is_(None))
    for i in db.scalars(bills.order_by(Invoice.issued_at)):
        if balance_of(i) > 0:
            text = f"Bill {i.number}: ₹{balance_of(i):,.2f} to pay"
            out.append(PendingAction(text=text, link="/my/bills"))
    if patients.records_open(patient):
        for o in db.scalars(
            select(LabOrder).where(LabOrder.patient_id == patient.id, LabOrder.status == "requested")
        ):
            out.append(
                PendingAction(text=f"Tests ordered ({o.reference}) are still to be done", link="/my/reports")
            )
    return out


def _follow_ups(db: Session, patient: Patient) -> list[FollowUp]:
    """Follow-ups a prescription asked for that have not been booked since."""
    today = localtime.today()
    rows = db.execute(
        select(Prescription, Clinic.name, User.full_name)
        .join(Clinic, Clinic.id == Prescription.clinic_id)
        .join(DoctorProfile, DoctorProfile.id == Prescription.doctor_id)
        .join(User, User.id == DoctorProfile.user_id)
        .where(
            Prescription.patient_id == patient.id,
            Prescription.status == "issued",
            Prescription.follow_up_date.is_not(None),
            Prescription.follow_up_date >= today - timedelta(days=90),
        )
        .order_by(Prescription.follow_up_date)
    )
    out = []
    for rx, clinic, doctor in rows:
        assert rx.follow_up_date is not None and rx.issued_at is not None
        booked = db.scalar(
            select(Appointment.id).where(
                Appointment.patient_id == patient.id,
                Appointment.doctor_id == rx.doctor_id,
                Appointment.status.in_((*COMING, "completed")),
                Appointment.start_at > rx.issued_at,
                Appointment.id != rx.appointment_id,
            )
        )
        if booked is None:
            out.append(
                FollowUp(
                    due=rx.follow_up_date, note=rx.follow_up_note, doctor_name=doctor, clinic_name=clinic
                )
            )
    return out


def for_patient(db: Session, user: User, patient_id: uuid.UUID) -> DashboardOut:
    patient = patients.get_own(db, user, patient_id)
    open_ = patients.records_open(patient)
    upcoming = [
        _appt(*row)
        for row in db.execute(
            _appointments(db, patient, COMING)
            .where(Appointment.start_at >= datetime.now(UTC) - timedelta(hours=12))
            .order_by(Appointment.start_at)
            .limit(5)
        )
    ]
    recent = [
        _appt(*row)
        for row in db.execute(_appointments(db, patient, PAST).order_by(Appointment.start_at.desc()).limit(5))
    ]
    prescriptions: list[DashboardRecord] = []
    reports: list[DashboardRecord] = []
    if open_:
        rxs = db.execute(
            select(Prescription, Clinic.name)
            .join(Clinic, Clinic.id == Prescription.clinic_id)
            .where(Prescription.patient_id == patient.id, Prescription.status == "issued")
            .order_by(Prescription.issued_at.desc())
            .limit(3)
        )
        prescriptions = [
            DashboardRecord(id=r.id, title=r.reference, at=r.issued_at or r.created_at, clinic_name=clinic)
            for r, clinic in rxs
        ]
        found = db.execute(
            select(Report, Clinic.name)
            .join(Clinic, Clinic.id == Report.clinic_id)
            .where(
                Report.patient_id == patient.id,
                Report.error_marked_at.is_(None),
                Report.withdrawn_at.is_(None),
            )
            .order_by(Report.created_at.desc())
            .limit(3)
        )
        reports = [DashboardRecord(id=r.id, title=r.title, at=r.created_at, clinic_name=c) for r, c in found]
    return DashboardOut(
        records_open=open_,
        upcoming=upcoming,
        recent=recent,
        actions=_actions(db, patient, upcoming),
        follow_ups=_follow_ups(db, patient) if open_ else [],
        prescriptions=prescriptions,
        reports=reports,
    )
