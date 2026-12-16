"""Dated readings for the patient's health charts. Values are shown as recorded and never interpreted."""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.consultations.models import Vitals
from app.modules.identity.models import User
from app.modules.labs.models import Report, ReportResult
from app.modules.patients import service as patients
from app.modules.records import service as records
from app.modules.records.schemas import TrendPoint, TrendSeries
from app.modules.tenants.models import Clinic

VITAL_SERIES = (
    ("blood_pressure", "Blood pressure", "mmHg"),
    ("weight", "Weight", "kg"),
    ("bmi", "BMI", "kg/m²"),
)
# key, label, the result names (lower case) that belong to it
LAB_SERIES = (
    (
        "fasting_glucose",
        "Fasting blood glucose",
        ("glucose (fasting)", "fasting blood glucose", "fasting glucose"),
    ),
    ("hba1c", "HbA1c", ("hba1c",)),
    ("total_cholesterol", "Total cholesterol", ("total cholesterol",)),
    ("hdl", "HDL cholesterol", ("hdl", "hdl cholesterol")),
    ("ldl", "LDL cholesterol", ("ldl", "ldl cholesterol")),
    ("triglycerides", "Triglycerides", ("triglycerides",)),
)


def _vital_points(
    db: Session, patient_id: uuid.UUID, only_clinic: uuid.UUID | None = None
) -> dict[str, list[TrendPoint]]:
    out: dict[str, list[TrendPoint]] = {k: [] for k, _, _ in VITAL_SERIES}
    rows = db.execute(
        select(Vitals, Clinic.name)
        .join(Clinic, Clinic.id == Vitals.clinic_id)
        .where(Vitals.patient_id == patient_id)
    )
    if only_clinic:
        rows = [(v, name) for v, name in rows if v.clinic_id == only_clinic]  # type: ignore[assignment]
    for v, clinic in rows:
        source = f"{clinic} ({v.source})"
        if v.bp_systolic is not None and v.bp_diastolic is not None:
            point = TrendPoint(at=v.measured_at, value=v.bp_systolic, value2=v.bp_diastolic, source=source)
            out["blood_pressure"].append(point)
        if v.weight_kg is not None:
            out["weight"].append(TrendPoint(at=v.measured_at, value=round(v.weight_kg, 1), source=source))
        if v.bmi is not None:
            out["bmi"].append(TrendPoint(at=v.measured_at, value=round(v.bmi, 1), source=source))
    return out


def _lab_points(
    db: Session, patient_id: uuid.UUID, visible: Callable[[Report], bool] = lambda r: True
) -> dict[tuple[str, str], list[TrendPoint]]:
    """Keyed by (series, unit): readings in different units are never joined."""
    names = {alias: key for key, _, aliases in LAB_SERIES for alias in aliases}
    rows = db.execute(
        select(ReportResult, Report, Clinic.name)
        .join(Report, Report.id == ReportResult.report_id)
        .join(Clinic, Clinic.id == Report.clinic_id)
        .join(User, User.id == Report.uploaded_by)
        .where(
            Report.patient_id == patient_id,
            Report.error_marked_at.is_(None),
            Report.withdrawn_at.is_(None),
            ReportResult.voided_at.is_(None),
            ReportResult.value_number.is_not(None),
        )
    )
    out: dict[tuple[str, str], list[TrendPoint]] = {}
    for x, r, clinic in rows:
        key = names.get(" ".join(x.name.lower().split()))
        if key is None or x.value_number is None or not visible(r):
            continue
        out.setdefault((key, (x.unit or "").strip()), []).append(
            TrendPoint(
                at=datetime.combine(r.report_date, time(12), UTC),
                value=x.value_number,
                source=f"{r.lab_name or clinic}: {r.title}",
                ref_low=x.ref_low,
                ref_high=x.ref_high,
            )
        )
    return out


def for_patient(
    db: Session, user: User, patient_id: uuid.UUID, date_from: date | None, date_to: date | None
) -> list[TrendSeries]:
    patient = patients.get_records(db, user, patient_id)

    def within(points: list[TrendPoint]) -> list[TrendPoint]:
        zone = ZoneInfo("Asia/Kolkata")
        kept = [
            p
            for p in points
            if not (date_from and p.at.astimezone(zone).date() < date_from)
            and not (date_to and p.at.astimezone(zone).date() > date_to)
        ]
        return sorted(kept, key=lambda p: p.at)

    return _series(_vital_points(db, patient.id), _lab_points(db, patient.id), within)


def for_clinic(db: Session, patient_id: uuid.UUID, clinic_id: uuid.UUID) -> list[TrendSeries]:
    """What a doctor at this clinic may see. The caller checks the doctor is treating the patient."""
    shared = records.shared_types(db, patient_id, clinic_id)

    def visible(r: Report) -> bool:
        return r.clinic_id == clinic_id or ("documents" if r.source == "patient" else "reports") in shared

    vitals = _vital_points(db, patient_id, None if "vitals" in shared else clinic_id)
    return _series(vitals, _lab_points(db, patient_id, visible), lambda x: sorted(x, key=lambda p: p.at))


def _series(
    vitals: dict[str, list[TrendPoint]],
    labs: dict[tuple[str, str], list[TrendPoint]],
    within: Callable[[list[TrendPoint]], list[TrendPoint]],
) -> list[TrendSeries]:
    series = [TrendSeries(key=k, label=t, unit=u, points=within(vitals[k])) for k, t, u in VITAL_SERIES]
    for key, label, _ in LAB_SERIES:
        units = sorted(u for k, u in labs if k == key)
        if not units:
            series.append(TrendSeries(key=key, label=label, unit=None, points=[]))
        for unit in units:
            series.append(
                TrendSeries(key=key, label=label, unit=unit or None, points=within(labs[(key, unit)]))
            )
    return series
