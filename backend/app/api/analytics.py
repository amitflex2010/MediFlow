import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_perm
from app.core.errors import not_found
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.analytics import health, reports
from app.modules.analytics.schemas import AnalyticsOut, ReviewItem, ThresholdIn, Thresholds
from app.modules.audit import service as audit
from app.modules.doctors.models import DoctorClinic, DoctorProfile
from app.modules.records.schemas import TrendSeries
from app.modules.tenants.models import Clinic

router = APIRouter(tags=["analytics"])
admin = Depends(require_perm(Perm.ANALYTICS_CLINIC))
consult = Depends(require_perm(Perm.APPOINTMENT_CONSULT))
GROUP = Query("day", pattern="^(day|week|month)$")


def _clinic(db: Session, p: Principal, clinic_id: uuid.UUID) -> Clinic:
    clinic = db.get(Clinic, clinic_id)
    if clinic is None or clinic.tenant_id != p.tenant_id or not p.can(Perm.ANALYTICS_CLINIC, clinic.id):
        raise not_found("Clinic")
    return clinic


def _doctor(db: Session, p: Principal) -> tuple[DoctorProfile, list[Clinic]]:
    doctor = db.scalar(select(DoctorProfile).where(DoctorProfile.user_id == p.user.id))
    if doctor is None:
        raise not_found("Doctor")
    clinics = db.scalars(
        select(Clinic)
        .join(DoctorClinic, DoctorClinic.clinic_id == Clinic.id)
        .where(DoctorClinic.doctor_id == doctor.id, DoctorClinic.status == "active")
        .order_by(Clinic.name)
    ).all()
    return doctor, list(clinics)


def _csv(db: Session, p: Principal, report: AnalyticsOut, name: str) -> Response:
    audit.record(
        db,
        action="analytics.export",
        resource_type="report_export",
        resource_id=p.user.id,
        actor_user_id=p.user.id,
        tenant_id=p.tenant_id,
        details={"report": name, "from": str(report.date_from), "to": str(report.date_to)},
    )
    db.commit()
    return Response(
        reports.to_csv(report),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}-{report.date_from}-{report.date_to}.csv"',
            "Cache-Control": "private, no-store",
        },
    )


def _clinic_figures(kind: str):
    build = reports.clinic_report if kind == "appointments" else reports.money_report

    def figures(
        clinic_id: uuid.UUID,
        date_from: date | None = None,
        date_to: date | None = None,
        group: str = GROUP,
        doctor_id: uuid.UUID | None = None,
        p: Principal = admin,
        db: Session = Depends(get_db),
    ) -> AnalyticsOut:
        clinic = _clinic(db, p, clinic_id)
        return build(db, clinic, reports.Range(clinic, date_from, date_to, group), doctor_id)

    def export(
        clinic_id: uuid.UUID,
        date_from: date | None = None,
        date_to: date | None = None,
        group: str = GROUP,
        doctor_id: uuid.UUID | None = None,
        p: Principal = admin,
        db: Session = Depends(get_db),
    ) -> Response:
        report = figures(clinic_id, date_from, date_to, group, doctor_id, p, db)
        return _csv(db, p, report, kind)

    router.add_api_route(f"/analytics/{kind}", figures, methods=["GET"], response_model=AnalyticsOut)
    router.add_api_route(f"/analytics/{kind}/export", export, methods=["GET"])


_clinic_figures("appointments")
_clinic_figures("money")


def _workload(
    db: Session, p: Principal, date_from: date | None, date_to: date | None, group: str
) -> AnalyticsOut:
    doctor, clinics = _doctor(db, p)
    if not clinics:
        raise not_found("Clinic")
    return reports.doctor_report(db, doctor, clinics, reports.Range(clinics[0], date_from, date_to, group))


@router.get("/analytics/workload", response_model=AnalyticsOut)
def workload(
    date_from: date | None = None,
    date_to: date | None = None,
    group: str = GROUP,
    p: Principal = consult,
    db: Session = Depends(get_db),
):
    return _workload(db, p, date_from, date_to, group)


@router.get("/analytics/workload/export")
def workload_export(
    date_from: date | None = None,
    date_to: date | None = None,
    group: str = GROUP,
    p: Principal = consult,
    db: Session = Depends(get_db),
) -> Response:
    return _csv(db, p, _workload(db, p, date_from, date_to, group), "workload")


@router.get("/analytics/review-list", response_model=list[ReviewItem])
def review_list(p: Principal = consult, db: Session = Depends(get_db)):
    doctor, clinics = _doctor(db, p)
    return health.review_list(db, p, doctor.id, clinics)


@router.get("/appointments/{appointment_id}/health-trends", response_model=list[TrendSeries])
def visit_trends(appointment_id: uuid.UUID, p: Principal = consult, db: Session = Depends(get_db)):
    return health.visit_trends(db, p, appointment_id)


@router.get("/analytics/thresholds", response_model=Thresholds)
def get_thresholds(clinic_id: uuid.UUID, p: Principal = admin, db: Session = Depends(get_db)):
    return health.thresholds_out(db, _clinic(db, p, clinic_id).id)


@router.put("/analytics/thresholds", response_model=Thresholds)
def save_threshold(data: ThresholdIn, p: Principal = admin, db: Session = Depends(get_db)):
    return health.save_threshold(db, p, _clinic(db, p, data.clinic_id), data)
