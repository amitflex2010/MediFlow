"""Feeds finalised consultations, vitals and the patient's clinical items into the chart.

Each provider returns (clinic that holds the record, entry). The chart decides who may see it.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.consultations.models import (
    ClinicalItem,
    Consultation,
    ConsultationAddendum,
    ConsultationDiagnosis,
    Vitals,
)
from app.modules.doctors.models import DoctorProfile
from app.modules.identity.models import User
from app.modules.records.schemas import Author, ChartEntry, Source
from app.modules.tenants.models import Clinic, Tenant


def _source(clinic: Clinic, org: str) -> Source:
    return Source(type="clinic", label=clinic.name, clinic_id=clinic.id, organisation=org)


def consultations(db: Session, patient_id: uuid.UUID) -> list[tuple[uuid.UUID, ChartEntry]]:
    rows = db.execute(
        select(Consultation, Clinic, Tenant.name, User.id, User.full_name)
        .join(Clinic, Clinic.id == Consultation.clinic_id)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .join(DoctorProfile, DoctorProfile.id == Consultation.doctor_id)
        .join(User, User.id == DoctorProfile.user_id)
        .where(Consultation.patient_id == patient_id, Consultation.status == "finalized")
        .order_by(Consultation.finalized_at.desc())
        .limit(200)
    ).all()
    out = []
    for c, clinic, org, uid, name in rows:
        primary = db.scalar(
            select(ConsultationDiagnosis.label).where(
                ConsultationDiagnosis.consultation_id == c.id, ConsultationDiagnosis.is_primary
            )
        )
        addenda = db.scalar(
            select(func.count())
            .select_from(ConsultationAddendum)
            .where(ConsultationAddendum.consultation_id == c.id)
        )
        parts = [c.chief_complaint or "", f"Assessment: {c.assessment}" if c.assessment else ""]
        if addenda:
            parts.append(f"{addenda} addendum(s)")
        out.append(
            (
                clinic.id,
                ChartEntry(
                    id=c.id,
                    kind="consultation",
                    occurred_at=c.finalized_at or c.started_at,
                    title=f"Consultation: {primary or 'no diagnosis recorded'}",
                    summary=" · ".join(x for x in parts if x) or None,
                    source=_source(clinic, org),
                    author=Author(user_id=uid, name=name),
                    via_consent=False,
                    appointment_id=c.appointment_id,
                    details={
                        k: v
                        for k, v in (
                            ("Diagnosis", primary),
                            ("Chief complaint", c.chief_complaint),
                            ("Assessment", c.assessment),
                            ("Plan", c.plan),
                        )
                        if v
                    },
                ),
            )
        )
    return out


def _vitals_text(v: Vitals) -> str:
    bits = []
    if v.bp_systolic is not None:
        bits.append(f"BP {v.bp_systolic}/{v.bp_diastolic} mmHg")
    if v.pulse is not None:
        bits.append(f"pulse {v.pulse}/min")
    if v.temperature_c is not None:
        bits.append(f"temp {v.temperature_c:.1f} °C")
    if v.spo2 is not None:
        bits.append(f"SpO₂ {v.spo2}%")
    if v.respiratory_rate is not None:
        bits.append(f"resp {v.respiratory_rate}/min")
    if v.height_cm is not None:
        bits.append(f"height {v.height_cm:g} cm")
    if v.weight_kg is not None:
        bits.append(f"weight {v.weight_kg:g} kg")
    if v.bmi is not None:
        bits.append(f"BMI {v.bmi:.1f}")
    return ", ".join(bits)


def vitals(db: Session, patient_id: uuid.UUID) -> list[tuple[uuid.UUID, ChartEntry]]:
    rows = db.execute(
        select(Vitals, Clinic, Tenant.name, User.full_name)
        .join(Clinic, Clinic.id == Vitals.clinic_id)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .join(User, User.id == Vitals.recorded_by)
        .where(Vitals.patient_id == patient_id)
        .order_by(Vitals.measured_at.desc())
        .limit(100)
    ).all()
    return [
        (
            clinic.id,
            ChartEntry(
                id=v.id,
                kind="vitals",
                occurred_at=v.measured_at,
                title="Vitals",
                summary=f"{_vitals_text(v)} ({v.source})",
                source=_source(clinic, org),
                author=Author(user_id=v.recorded_by, name=name),
                via_consent=False,
            ),
        )
        for v, clinic, org, name in rows
    ]


def clinical_items(db: Session, patient_id: uuid.UUID) -> list[tuple[uuid.UUID, ChartEntry]]:
    rows = db.execute(
        select(ClinicalItem, Clinic, Tenant.name, User.full_name)
        .join(Clinic, Clinic.id == ClinicalItem.clinic_id)
        .join(Tenant, Tenant.id == Clinic.tenant_id)
        .join(User, User.id == ClinicalItem.recorded_by)
        .where(ClinicalItem.patient_id == patient_id, ClinicalItem.status != "entered_in_error")
        .order_by(ClinicalItem.created_at.desc())
    ).all()
    return [
        (
            clinic.id,
            ChartEntry(
                id=i.id,
                kind=i.kind,
                occurred_at=i.created_at,
                title=i.name,
                summary=i.detail,
                source=_source(clinic, org),
                author=Author(user_id=i.recorded_by, name=name),
                via_consent=False,
                current=i.status == "active",
                details={} if i.status == "active" else {"Closed": i.resolution or "resolved"},
            ),
        )
        for i, clinic, org, name in rows
    ]


PROVIDERS = [consultations, vitals, clinical_items]
