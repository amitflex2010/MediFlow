"""Patient chart access for doctors, and the patient's consent to share records between clinics.

Access rules (enforced here, not in the screens):
* A doctor opens a chart only through a treatment relationship: an appointment of their own with that patient
  that is live or completed, at a clinic where the doctor is still active. Cancelled, no-show and unapproved
  requests do not grant access.
* Records held by the clinic of that appointment are visible. Records from **any other clinic**, even one of
  the same organisation, appear only while the patient has an active consent for the appointment's clinic.
* The patient's own self-reported health profile (allergies, conditions) is always shown, labelled as such,
  because it is safety information the patient chose to give.
* Every chart opening is audited, including whether consent was used.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import Perm
from app.modules.appointments import service as appts
from app.modules.appointments.models import Appointment
from app.modules.audit import service as audit
from app.modules.consultations import providers as clinical_providers
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.identity.models import User
from app.modules.labs import providers as lab_providers
from app.modules.patients import service as patients
from app.modules.patients.models import ClinicRegistration, Patient
from app.modules.prescriptions import providers as rx_providers
from app.modules.records.models import RecordConsent
from app.modules.records.schemas import (
    Alert,
    Author,
    ChartAppointment,
    ChartEntry,
    ChartHeader,
    ChartOut,
    ConsentIn,
    ConsentOut,
    CrossClinic,
    Section,
    SelfReported,
    Source,
)
from app.modules.tenants.models import Clinic, Tenant

OPEN_STATUSES = ("confirmed", "checked_in", "waiting", "in_consultation", "completed")


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------- consent (patient side) ----------------


def _is_active(c: RecordConsent) -> bool:
    return c.revoked_at is None and (c.expires_at is None or c.expires_at > _now())


def _consent_out(c: RecordConsent, clinic: Clinic) -> ConsentOut:
    return ConsentOut(
        id=c.id,
        patient_id=c.patient_id,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        city=(clinic.address or {}).get("city"),
        created_at=c.created_at,
        expires_at=c.expires_at,
        revoked_at=c.revoked_at,
        active=_is_active(c),
        purpose=c.purpose,
        record_types=c.record_types,
    )


def grant_consent(db: Session, user: User, patient_id: uuid.UUID, data: ConsentIn) -> ConsentOut:
    patient = patients.get_records(db, user, patient_id)
    clinic = db.scalar(select(Clinic).where(Clinic.id == data.clinic_id, Clinic.status == "active"))
    tenant = db.get(Tenant, clinic.tenant_id) if clinic else None
    if clinic is None or tenant is None or tenant.status != "active":
        raise not_found("Clinic")
    if data.expires_at is not None and data.expires_at <= _now():
        raise AppError(422, "validation_error", "The expiry must be in the future")
    existing = db.scalars(
        select(RecordConsent).where(
            RecordConsent.patient_id == patient.id, RecordConsent.grantee_clinic_id == clinic.id
        )
    ).all()
    for old in existing:  # one live consent per clinic: a new grant replaces the previous one
        if _is_active(old):
            old.revoked_at, old.revoked_by = _now(), user.id
    row = RecordConsent(
        patient_id=patient.id,
        grantee_clinic_id=clinic.id,
        granted_by=user.id,
        expires_at=data.expires_at,
        note=data.note,
        purpose=data.purpose.strip(),
        # allergies are always shared: prescription warnings depend on them
        record_types=sorted({*data.record_types, "allergies"}) if data.record_types else None,
    )
    db.add(row)
    db.flush()
    audit.record(
        db,
        action="consent.grant",
        resource_type="patient",
        resource_id=patient.id,
        actor_user_id=user.id,
        tenant_id=clinic.tenant_id,
        details={
            "clinic_id": str(clinic.id),
            "expires_at": data.expires_at.isoformat() if data.expires_at else None,
            "record_types": row.record_types,
            "purpose": row.purpose,
        },
    )
    db.commit()
    return _consent_out(row, clinic)


def list_consents(db: Session, user: User, patient_id: uuid.UUID) -> list[ConsentOut]:
    patient = patients.get_own(db, user, patient_id)
    rows = db.execute(
        select(RecordConsent, Clinic)
        .join(Clinic, Clinic.id == RecordConsent.grantee_clinic_id)
        .where(RecordConsent.patient_id == patient.id)
        .order_by(RecordConsent.created_at.desc())
    )
    return [_consent_out(c, clinic) for c, clinic in rows]


def revoke_consent(db: Session, user: User, patient_id: uuid.UUID, consent_id: uuid.UUID) -> ConsentOut:
    patient = patients.get_own(db, user, patient_id)
    row = db.scalar(
        select(RecordConsent).where(RecordConsent.id == consent_id, RecordConsent.patient_id == patient.id)
    )
    clinic = db.get(Clinic, row.grantee_clinic_id) if row else None
    if row is None or clinic is None:
        raise not_found("Consent")
    if row.revoked_at is None:
        row.revoked_at, row.revoked_by = _now(), user.id
        audit.record(
            db,
            action="consent.revoke",
            resource_type="patient",
            resource_id=patient.id,
            actor_user_id=user.id,
            tenant_id=clinic.tenant_id,
            details={"clinic_id": str(clinic.id), "consent_id": str(row.id)},
        )
        db.commit()
    return _consent_out(row, clinic)


def active_consent(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> RecordConsent | None:
    rows = db.scalars(
        select(RecordConsent).where(
            RecordConsent.patient_id == patient_id,
            RecordConsent.grantee_clinic_id == clinic_id,
            RecordConsent.revoked_at.is_(None),
            or_(RecordConsent.expires_at.is_(None), RecordConsent.expires_at > _now()),
        )
    ).all()
    return rows[0] if rows else None


def shared_types(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> frozenset[str]:
    """Record types other clinics' data may be shown in at this clinic. Empty without consent."""
    consent = active_consent(db, patient_id, clinic_id)
    if consent is None:
        return frozenset()
    return frozenset(consent.record_types or RECORD_TYPES)


def type_of(entry: ChartEntry) -> str:
    return TYPE_OF_KIND[entry.kind]


def visible_entries(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> list[ChartEntry]:
    """Everything a doctor at this clinic may see, newest first."""
    shared = shared_types(db, patient_id, clinic_id)
    entries: list[ChartEntry] = []
    for provider in PROVIDERS:
        for held_by, entry in provider(db, patient_id):
            if held_by == clinic_id:
                entries.append(entry)
            elif type_of(entry) in shared:
                entries.append(entry.model_copy(update={"via_consent": True}))
    entries.sort(key=lambda e: e.occurred_at, reverse=True)
    return entries


# ---------------- chart providers ----------------
# Each later clinical module (consultations, prescriptions, reports, vitals) registers a provider that returns
# entries tagged with the clinic that holds them. The chart decides, per entry, whether the doctor may see it.

Provider = Callable[[Session, uuid.UUID], list[tuple[uuid.UUID, ChartEntry]]]


def _visits(db: Session, patient_id: uuid.UUID) -> list[tuple[uuid.UUID, ChartEntry]]:
    rows = db.execute(
        select(Appointment, Clinic, Tenant.name, User.full_name, DoctorProfile.user_id)
        .join(Clinic, Clinic.id == Appointment.clinic_id)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .join(DoctorProfile, DoctorProfile.id == Appointment.doctor_id)
        .join(User, User.id == DoctorProfile.user_id)
        .where(Appointment.patient_id == patient_id, Appointment.status == "completed")
        .order_by(Appointment.start_at.desc())
        .limit(200)
    )
    out = []
    for a, clinic, org, doctor_name, doctor_user in rows:
        out.append(
            (
                clinic.id,
                ChartEntry(
                    id=a.id,
                    kind="visit",
                    occurred_at=a.start_at,
                    title=f"Visit with {doctor_name}",
                    summary=a.reason,
                    source=Source(type="clinic", label=clinic.name, clinic_id=clinic.id, organisation=org),
                    author=Author(user_id=doctor_user, name=doctor_name),
                    via_consent=False,
                    appointment_id=a.id,
                ),
            )
        )
    return out


PROVIDERS: list[Provider] = [
    _visits,
    *clinical_providers.PROVIDERS,
    rx_providers.prescriptions,
    lab_providers.reports,
]

# Sections the chart will fill as the clinical modules arrive. Until then they say so plainly.
PENDING_SECTIONS: tuple[tuple[str, str], ...] = ()  # every clinical module feeds the chart now

# (key, title, entry kind)
SECTIONS = (
    ("visits", "Previous visits", "visit"),
    ("consultations", "Previous consultations", "consultation"),
    ("allergies", "Allergies and adverse reactions", "allergy"),
    ("conditions", "Existing conditions", "condition"),
    ("medications", "Current medications", "medication"),
    ("prescriptions", "Previous prescriptions", "prescription"),
    ("reports", "Lab and diagnostic reports", "report"),
    ("documents", "Documents uploaded by the patient", "document"),
    ("procedures", "Surgeries and procedures", "procedure"),
    ("vaccinations", "Vaccinations", "vaccination"),
    ("vitals", "Vitals and measurements", "vitals"),
)

RECORD_TYPES = tuple(k for k, _, _ in SECTIONS)
TYPE_OF_KIND = {kind: key for key, _, kind in SECTIONS}


# ---------------- opening a chart ----------------


def _own_doctor(db: Session, p: Principal) -> DoctorProfile:
    if p.tenant_id is None or not p.can(Perm.CLINICAL_READ):
        raise forbidden("Patient charts are available to doctors only")
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == p.user.id))
    if doctor is None:
        raise forbidden("Patient charts are available to doctors only")
    return doctor


def _require_active_at(db: Session, doctor: DoctorProfile, clinic_id: uuid.UUID) -> None:
    ok = db.scalar(
        select(DoctorClinic.id).where(
            DoctorClinic.doctor_id == doctor.id,
            DoctorClinic.clinic_id == clinic_id,
            DoctorClinic.status == "active",
        )
    )
    if ok is None:
        raise forbidden("You are no longer associated with this clinic")


def _appointment_for(
    db: Session, doctor: DoctorProfile, p: Principal, appointment_id: uuid.UUID
) -> Appointment:
    a = db.scalar(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.doctor_id == doctor.id,
            Appointment.tenant_id == p.tenant_id,
        )
    )
    if a is None:
        raise not_found("Appointment")  # someone else's appointment looks the same as a missing one
    if a.status not in OPEN_STATUSES:
        raise AppError(
            409, "chart_unavailable", "The chart opens for confirmed, active or completed appointments"
        )
    return a


def require_appointment(db: Session, p: Principal, appointment_id: uuid.UUID) -> Appointment:
    """The treating doctor's own appointment at a clinic where they are still active."""
    doctor = _own_doctor(db, p)
    appt = _appointment_for(db, doctor, p, appointment_id)
    _require_active_at(db, doctor, appt.clinic_id)
    return appt


def open_for_appointment(db: Session, p: Principal, appointment_id: uuid.UUID) -> ChartOut:
    doctor = _own_doctor(db, p)
    appt = _appointment_for(db, doctor, p, appointment_id)
    return _build(db, p, doctor, appt.patient_id, appt.clinic_id, appt)


def open_for_patient(db: Session, p: Principal, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> ChartOut:
    """Opens a chart by patient when the doctor already has a treatment relationship at that clinic."""
    doctor = _own_doctor(db, p)
    related = db.scalar(
        select(Appointment.id)
        .where(
            Appointment.doctor_id == doctor.id,
            Appointment.patient_id == patient_id,
            Appointment.clinic_id == clinic_id,
            Appointment.tenant_id == p.tenant_id,
            Appointment.status.in_(OPEN_STATUSES),
        )
        .limit(1)
    )
    if related is None:
        raise not_found("Patient")
    return _build(db, p, doctor, patient_id, clinic_id, None)


def _build(
    db: Session,
    p: Principal,
    doctor: DoctorProfile,
    patient_id: uuid.UUID,
    clinic_id: uuid.UUID,
    appt: Appointment | None,
) -> ChartOut:
    _require_active_at(db, doctor, clinic_id)
    clinic = db.get(Clinic, clinic_id)
    patient = db.get(Patient, patient_id)
    reg = db.scalar(
        select(ClinicRegistration).where(
            ClinicRegistration.clinic_id == clinic_id, ClinicRegistration.patient_id == patient_id
        )
    )
    if clinic is None or patient is None or reg is None:
        raise not_found("Patient")
    consent = active_consent(db, patient_id, clinic_id)

    entries = [e for e in visible_entries(db, patient_id, clinic_id) if e.current]

    shared = shared_types(db, patient_id, clinic_id)
    sections = [
        *[
            Section(
                key=k,
                title=t,
                available=True,
                entries=[e for e in entries if e.kind == kind],
                note="Not shared by the patient: other clinics' entries are left out"
                if consent is not None and k not in shared
                else None,
            )
            for k, t, kind in SECTIONS
        ],
        *[Section(key=k, title=t, available=False, note="Not recorded yet") for k, t in PENDING_SECTIONS],
    ]
    hp: dict[str, Any] = patient.health_profile or {}
    patient_source = Source(type="patient", label="Reported by the patient")
    alerts: list[Alert] = []
    if hp.get("known_allergies"):
        alerts.append(
            Alert(
                kind="allergy",
                text=hp["known_allergies"],
                source=patient_source,
                recorded_at=patient.updated_at,
            )
        )
    if hp.get("chronic_conditions"):
        alerts.append(
            Alert(
                kind="condition",
                text=hp["chronic_conditions"],
                source=patient_source,
                recorded_at=patient.updated_at,
            )
        )
    for e in entries:  # clinician-recorded allergies and conditions are alerts too, with their source
        if e.kind in ("allergy", "condition"):
            alerts.append(
                Alert(
                    kind=e.kind,
                    text=e.title + (f": {e.summary}" if e.summary else ""),
                    source=e.source,
                    recorded_at=e.occurred_at,
                )
            )
    is_minor = patients.age_on(patient.date_of_birth) < 18
    if is_minor:
        alerts.append(Alert(kind="minor", text="Patient is a minor", source=patient_source, recorded_at=None))

    out = ChartOut(
        patient=ChartHeader(
            id=patient.id,
            patient_number=patient.patient_number,
            clinic_patient_number=reg.clinic_patient_number,
            name=f"{patient.first_name} {patient.last_name or ''}".strip(),
            date_of_birth=patient.date_of_birth,
            age=patients.age_on(patient.date_of_birth),
            gender=patient.gender,
            blood_group=patient.blood_group,
            is_minor=is_minor,
            mobile=patient.mobile,
            mobile_verified=patient.mobile_verified_at is not None,
            registered_at=reg.created_at,
            registration_source=reg.source,
        ),
        appointment=_chart_appointment(db, appt, clinic) if appt else None,
        alerts=alerts,
        self_reported=SelfReported(
            height_cm=hp.get("height_cm"),
            weight_kg=hp.get("weight_kg"),
            known_allergies=hp.get("known_allergies"),
            chronic_conditions=hp.get("chronic_conditions"),
            source=patient_source,
            recorded_at=patient.updated_at,
        ),
        sections=sections,
        cross_clinic=CrossClinic(
            consent_active=consent is not None,
            expires_at=consent.expires_at if consent else None,
            note=(
                "Records from other clinics are included because the patient has given consent."
                if consent
                else "Only this clinic's records are shown; other clinics' records need patient consent."
            ),
        ),
    )
    audit.record(
        db,
        action="chart.view",
        resource_type="patient",
        resource_id=patient.id,
        actor_user_id=p.user.id,
        tenant_id=clinic.tenant_id,
        details={
            "clinic_id": str(clinic_id),
            "appointment_id": str(appt.id) if appt else None,
            "consent_used": consent is not None,
        },
    )
    db.commit()
    return out


def _chart_appointment(db: Session, a: Appointment, clinic: Clinic) -> ChartAppointment:
    doctor_name = db.scalar(
        select(User.full_name)
        .join(DoctorProfile, DoctorProfile.user_id == User.id)
        .where(DoctorProfile.id == a.doctor_id)
    )
    position = None
    if a.status in ("checked_in", "waiting") and a.queue_day is not None:
        ahead = db.scalars(
            select(Appointment).where(
                Appointment.clinic_id == a.clinic_id,
                Appointment.doctor_id == a.doctor_id,
                Appointment.queue_day == a.queue_day,
                Appointment.status.in_(("checked_in", "waiting")),
            )
        ).all()
        order = sorted(ahead, key=lambda x: (not x.priority, x.queue_number or 0))
        position = next((i + 1 for i, x in enumerate(order) if x.id == a.id), None)
    return ChartAppointment(
        id=a.id,
        reference=a.reference,
        status=a.status,
        start_at=a.start_at,
        consultation_type=a.consultation_type,
        reason=a.reason,
        symptoms=a.symptoms,
        clinic_id=clinic.id,
        clinic_name=clinic.name,
        timezone=clinic.timezone,
        doctor_name=doctor_name or "",
        queue_number=a.queue_number,
        queue_state=appts.queue_state(a),
        arrival=appts.arrival_label(a.arrival_offset_minutes),
        waiting_position=position,
    )
