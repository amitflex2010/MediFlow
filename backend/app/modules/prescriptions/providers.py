"""Issued prescriptions as chart entries (the current revision of each series)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.doctors.models import DoctorProfile
from app.modules.identity.models import User
from app.modules.prescriptions.models import Prescription
from app.modules.records.schemas import Author, ChartEntry, Source
from app.modules.tenants.models import Clinic, Tenant


def prescriptions(db: Session, patient_id: uuid.UUID) -> list[tuple[uuid.UUID, ChartEntry]]:
    rows = db.execute(
        select(Prescription, Clinic, Tenant.name, User.id, User.full_name)
        .join(Clinic, Clinic.id == Prescription.clinic_id)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .join(DoctorProfile, DoctorProfile.id == Prescription.doctor_id)
        .join(User, User.id == DoctorProfile.user_id)
        .where(Prescription.patient_id == patient_id, Prescription.status == "issued")
        .order_by(Prescription.issued_at.desc())
        .limit(200)
    ).all()
    out = []
    for rx, clinic, org, uid, name in rows:
        meds = ", ".join(i["name"] for i in (rx.snapshot or {}).get("items", [])) or "advice only"
        ref = rx.reference + (f" (revision {rx.revision})" if rx.revision > 1 else "")
        out.append(
            (
                clinic.id,
                ChartEntry(
                    id=rx.id,
                    kind="prescription",
                    occurred_at=rx.issued_at or rx.created_at,
                    title=f"Prescription {ref}",
                    summary=meds,
                    source=Source(type="clinic", label=clinic.name, clinic_id=clinic.id, organisation=org),
                    author=Author(user_id=uid, name=name),
                    via_consent=False,
                    appointment_id=rx.appointment_id,
                    details={
                        i["name"]: ", ".join(str(x) for x in (i.get("dose"), i.get("frequency")) if x)
                        for i in (rx.snapshot or {}).get("items", [])
                    },
                ),
            )
        )
    return out
