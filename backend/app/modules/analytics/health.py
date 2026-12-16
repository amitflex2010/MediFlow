"""A doctor's view of readings over time, and the clinic's own limits marked on it.
A flag says only that a reading is outside a limit this clinic chose; it is not a diagnosis."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import AppError
from app.modules.analytics.models import HealthThreshold
from app.modules.analytics.schemas import MeasureOut, ReviewItem, ThresholdIn, ThresholdOut, Thresholds
from app.modules.appointments.models import Appointment
from app.modules.audit import service as audit
from app.modules.consultations import service as consultations
from app.modules.patients.models import Patient
from app.modules.records import trends
from app.modules.records.schemas import TrendPoint, TrendSeries
from app.modules.tenants.models import Clinic

BOTH = ["above", "below"]
# key: (label, the chart it is drawn on, fixed unit or None, directions)
MEASURES: dict[str, tuple[str, str, str | None, list[str]]] = {
    "bp_systolic": ("Blood pressure, systolic", "blood_pressure", "mmHg", BOTH),
    "bp_diastolic": ("Blood pressure, diastolic", "blood_pressure", "mmHg", BOTH),
    "weight": ("Weight", "weight", "kg", BOTH),
    "bmi": ("BMI", "bmi", "kg/m²", BOTH),
    "fasting_glucose": ("Fasting blood glucose", "fasting_glucose", None, BOTH),
    "hba1c": ("HbA1c", "hba1c", None, BOTH),
    "total_cholesterol": ("Total cholesterol", "total_cholesterol", None, ["above"]),
    "ldl": ("LDL cholesterol", "ldl", None, ["above"]),
    "hdl": ("HDL cholesterol", "hdl", None, ["below"]),
    "triglycerides": ("Triglycerides", "triglycerides", None, ["above"]),
}
REVIEW_DAYS = 90


def _same_unit(a: str | None, b: str | None) -> bool:
    return (a or "").replace(" ", "").lower() == (b or "").replace(" ", "").lower()


def limits(db: Session, clinic_id: uuid.UUID, active_only: bool = False) -> list[HealthThreshold]:
    stmt = select(HealthThreshold).where(HealthThreshold.clinic_id == clinic_id)
    if active_only:
        stmt = stmt.where(HealthThreshold.active)
    return list(db.scalars(stmt.order_by(HealthThreshold.measure, HealthThreshold.direction)))


def thresholds_out(db: Session, clinic_id: uuid.UUID) -> Thresholds:
    return Thresholds(
        measures=[
            MeasureOut(key=k, label=label, unit=unit, directions=directions)
            for k, (label, _, unit, directions) in MEASURES.items()
        ],
        limits=[
            ThresholdOut(
                measure=t.measure, direction=t.direction, value=t.value, unit=t.unit, active=t.active
            )
            for t in limits(db, clinic_id)
        ],
    )


def save_threshold(db: Session, p: Principal, clinic: Clinic, data: ThresholdIn) -> Thresholds:
    label, _, fixed, directions = MEASURES[data.measure]
    if data.direction not in directions:
        raise AppError(422, "direction_not_offered", f"{label} can only be flagged {directions[0]} a value")
    unit = fixed or data.unit.strip()
    if not unit:
        raise AppError(422, "unit_required", "Say which unit the limit is in")
    row = db.scalar(
        select(HealthThreshold).where(
            HealthThreshold.clinic_id == clinic.id,
            HealthThreshold.measure == data.measure,
            HealthThreshold.direction == data.direction,
        )
    )
    if row is None:
        row = HealthThreshold(
            tenant_id=clinic.tenant_id, clinic_id=clinic.id, measure=data.measure, direction=data.direction
        )
        db.add(row)
    row.value, row.unit, row.active, row.updated_by = data.value, unit, data.active, p.user.id
    db.flush()
    audit.record(
        db,
        action="threshold.save",
        resource_type="health_threshold",
        resource_id=row.id,
        actor_user_id=p.user.id,
        tenant_id=clinic.tenant_id,
        details={
            "measure": data.measure,
            "direction": data.direction,
            "value": data.value,
            "unit": unit,
            "active": data.active,
        },
    )
    db.commit()
    return thresholds_out(db, clinic.id)


def _number(v: float) -> str:
    return f"{v:g}"


def breaches(series: TrendSeries, point: TrendPoint, rules: list[HealthThreshold]) -> list[str]:
    out = []
    for t in rules:
        label, chart, _, _ = MEASURES[t.measure]
        if chart != series.key or not _same_unit(series.unit, t.unit):
            continue
        value = point.value2 if t.measure == "bp_diastolic" else point.value
        if value is None:
            continue
        if (t.direction == "above" and value > t.value) or (t.direction == "below" and value < t.value):
            what = label.split(", ")[-1] if t.measure.startswith("bp_") else label
            out.append(f"{what} {t.direction} this clinic's limit of {_number(t.value)} {t.unit}, for review")
    return out


def _flagged(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> list[TrendSeries]:
    series = trends.for_clinic(db, patient_id, clinic_id)
    rules = limits(db, clinic_id, active_only=True)
    for s in series:
        for point in s.points:
            point.flags = breaches(s, point, rules)
    return series


def _audit_view(db: Session, p: Principal, a: Appointment, what: str) -> None:
    audit.record(
        db,
        action="records.view",
        resource_type="patient",
        resource_id=a.patient_id,
        actor_user_id=p.user.id,
        tenant_id=a.tenant_id,
        details={"what": what, "clinic_id": str(a.clinic_id)},
    )


def visit_trends(db: Session, p: Principal, appointment_id: uuid.UUID) -> list[TrendSeries]:
    a = consultations.treating_appointment(db, p, appointment_id)
    out = _flagged(db, a.patient_id, a.clinic_id)
    _audit_view(db, p, a, "health_trends")
    db.commit()
    return out


def review_list(db: Session, p: Principal, doctor_id: uuid.UUID, clinics: list[Clinic]) -> list[ReviewItem]:
    """The doctor's patients of the past 90 days whose latest reading is outside the clinic's limit."""
    now = datetime.now(UTC)
    since = now - timedelta(days=REVIEW_DAYS)
    found: list[ReviewItem] = []
    for clinic in clinics:
        if not limits(db, clinic.id, active_only=True):
            continue
        latest: dict[uuid.UUID, Appointment] = {}
        for a in db.scalars(
            select(Appointment)
            .where(
                Appointment.doctor_id == doctor_id,
                Appointment.clinic_id == clinic.id,
                Appointment.status.in_(("checked_in", "waiting", "in_consultation", "completed")),
                Appointment.start_at >= since,
                Appointment.start_at <= now + timedelta(days=1),
            )
            .order_by(Appointment.start_at)
        ):
            latest[a.patient_id] = a
        for patient_id, a in latest.items():
            patient = db.get(Patient, patient_id)
            assert patient is not None
            shown = False
            for s in _flagged(db, patient_id, clinic.id):
                if not s.points or s.points[-1].at < since or not s.points[-1].flags:
                    continue
                point = s.points[-1]
                reading = _number(point.value)
                if point.value2 is not None:
                    reading += f"/{_number(point.value2)}"
                shown = True
                found.append(
                    ReviewItem(
                        appointment_id=a.id,
                        patient_name=" ".join(x for x in (patient.first_name, patient.last_name) if x),
                        clinic_name=clinic.name,
                        measure=s.label,
                        reading=f"{reading} {s.unit or ''}".strip(),
                        at=point.at,
                        note="; ".join(point.flags),
                    )
                )
            if shown:
                _audit_view(db, p, a, "review_list")
    db.commit()
    return sorted(found, key=lambda x: x.at, reverse=True)
