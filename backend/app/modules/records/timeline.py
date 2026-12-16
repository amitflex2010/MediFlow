"""One date-ordered view of a patient's records, assembled from the chart providers (nothing is copied)."""

import uuid
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.modules.audit import service as audit
from app.modules.doctors.models import DoctorProfile
from app.modules.identity.models import User
from app.modules.patients import service as patients
from app.modules.records import service as records
from app.modules.records.schemas import ChartEntry, Facet, TimelineOut
from app.modules.tenants.models import Clinic

PAGE = 100


@dataclass
class Filters:
    types: list[str] | None = None
    clinic_id: uuid.UUID | None = None
    doctor_id: uuid.UUID | None = None  # the doctor's user id
    date_from: date | None = None
    date_to: date | None = None
    offset: int = 0


def _page(db: Session, entries: list[ChartEntry], f: Filters, not_shared: list[str]) -> TimelineOut:
    clinic_ids = {e.source.clinic_id for e in entries if e.source.clinic_id}
    clinics = {c.id: c for c in db.scalars(select(Clinic).where(Clinic.id.in_(clinic_ids)))}
    authors = {e.author.user_id for e in entries if e.author.user_id}
    doctors = db.execute(
        select(User.id, User.full_name)
        .join(DoctorProfile, DoctorProfile.user_id == User.id)
        .where(User.id.in_(authors))
        .order_by(User.full_name)
    ).all()

    def keep(e: ChartEntry) -> bool:
        if f.types and records.type_of(e) not in f.types:
            return False
        if f.clinic_id and e.source.clinic_id != f.clinic_id:
            return False
        if f.doctor_id and e.author.user_id != f.doctor_id:
            return False
        clinic = clinics.get(e.source.clinic_id) if e.source.clinic_id else None
        day = e.occurred_at.astimezone(ZoneInfo(clinic.timezone if clinic else "Asia/Kolkata")).date()
        return not (f.date_from and day < f.date_from) and not (f.date_to and day > f.date_to)

    found = [e for e in entries if keep(e)]
    return TimelineOut(
        entries=found[f.offset : f.offset + PAGE],
        total=len(found),
        clinics=[Facet(id=c.id, name=c.name) for c in sorted(clinics.values(), key=lambda c: c.name)],
        doctors=[Facet(id=i, name=n) for i, n in doctors],
        not_shared=not_shared,
    )


def for_doctor(db: Session, p: Principal, appointment_id: uuid.UUID, f: Filters) -> TimelineOut:
    a = records.require_appointment(db, p, appointment_id)
    consent = records.active_consent(db, a.patient_id, a.clinic_id)
    shared = records.shared_types(db, a.patient_id, a.clinic_id)
    out = _page(
        db,
        records.visible_entries(db, a.patient_id, a.clinic_id),
        f,
        [t for t in records.RECORD_TYPES if t not in shared] if consent else [],
    )
    audit.record(
        db,
        action="timeline.view",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"clinic_id": str(a.clinic_id), "consent_used": consent is not None},
    )
    db.commit()
    return out


# Clinical notes a doctor wrote for the record are not part of the patient's view.
PATIENT_DETAILS = ("Diagnosis", "Chief complaint")


def _for_patient_eyes(e: ChartEntry) -> ChartEntry:
    if e.kind != "consultation":
        return e
    details = {k: v for k, v in e.details.items() if k in PATIENT_DETAILS}
    return e.model_copy(update={"details": details, "summary": details.get("Chief complaint")})


def for_patient(db: Session, user: User, patient_id: uuid.UUID, f: Filters) -> TimelineOut:
    patient = patients.get_records(db, user, patient_id)
    entries = [
        _for_patient_eyes(entry) for provider in records.PROVIDERS for _, entry in provider(db, patient.id)
    ]
    entries.sort(key=lambda e: e.occurred_at, reverse=True)
    return _page(db, entries, f, [])
