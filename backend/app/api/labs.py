import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.config import get_settings
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.labs import documents, service
from app.modules.labs.schemas import (
    ActiveIn,
    Category,
    DocumentChange,
    DocumentUpdate,
    OrderIn,
    OrderOut,
    OrderStatusIn,
    PatientOrder,
    ReasonIn,
    ReportOut,
    ResultsIn,
    ReviewIn,
    Source,
    TestIn,
    TestOut,
    UploadAck,
)

router = APIRouter(tags=["labs"])
me = Depends(require_perm(Perm.PATIENT_SELF))


async def _meta(
    file: UploadFile = File(...),
    title: str = Form(...),
    report_date: date = Form(...),
    source: Source = Form("external_lab"),
    lab_name: str | None = Form(None),
    order_id: uuid.UUID | None = Form(None),
    category: Category | None = Form(None),
    description: str | None = Form(None, max_length=1000),
) -> dict[str, Any]:
    return {
        "title": title,
        "report_date": report_date,
        "source": source,
        "lab_name": lab_name,
        "order_id": order_id,
        "category": category,
        "description": description,
        "filename": file.filename,
        "declared": file.content_type,
        "data": await file.read(get_settings().max_upload_bytes + 1),
    }


def _file(content: bytes, ctype: str, filename: str, download: bool) -> Response:
    safe = filename.encode("ascii", "replace").decode()
    return Response(
        content,
        media_type=ctype,
        headers={
            "Content-Disposition": f'{"attachment" if download else "inline"}; filename="{safe}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
        },
    )


# ---- catalogue ----


@router.get("/lab-tests", response_model=list[TestOut])
def search_tests(
    q: str = Query(default="", max_length=100),
    include_inactive: bool = False,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.search_tests(db, p, q, include_inactive)


@router.post("/lab-tests", response_model=TestOut, status_code=201)
def create_test(data: TestIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.create_test(db, p, data)


@router.patch("/lab-tests/{test_id}", response_model=TestOut)
def set_active(
    test_id: uuid.UUID,
    data: ActiveIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.set_test_active(db, p, test_id, data.active)


# ---- doctor ----


@router.post("/appointments/{appointment_id}/lab-orders", response_model=OrderOut, status_code=201)
def create_order(
    appointment_id: uuid.UUID,
    data: OrderIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.create_order(db, p, appointment_id, data)


@router.get("/appointments/{appointment_id}/lab-orders", response_model=list[OrderOut])
def list_orders(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.list_orders(db, p, appointment_id)


@router.post("/lab-orders/{order_id}/status", response_model=OrderOut)
def order_status(
    order_id: uuid.UUID,
    data: OrderStatusIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.set_order_status(db, p, order_id, data)


@router.get("/appointments/{appointment_id}/reports", response_model=list[ReportOut])
def list_reports(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.list_for_appointment(db, p, appointment_id)


@router.post("/appointments/{appointment_id}/reports", response_model=ReportOut, status_code=201)
def doctor_upload(
    appointment_id: uuid.UUID,
    meta: dict = Depends(_meta),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.doctor_upload(db, p, appointment_id, **meta)


@router.get("/doctor/reports", response_model=list[ReportOut])
def inbox(unreviewed: bool = True, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.inbox(db, p, unreviewed)


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(report_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.get_report(db, p, report_id)


@router.get("/reports/{report_id}/file")
def report_file(
    report_id: uuid.UUID,
    download: bool = False,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return _file(*service.doctor_file(db, p, report_id), download)


@router.post("/reports/{report_id}/results", response_model=ReportOut, status_code=201)
def add_results(
    report_id: uuid.UUID,
    data: ResultsIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.add_results(db, p, report_id, data)


@router.post("/results/{result_id}/void", response_model=ReportOut)
def void_result(
    result_id: uuid.UUID,
    data: ReasonIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.void_result(db, p, result_id, data.reason)


@router.post("/reports/{report_id}/reviews", response_model=ReportOut, status_code=201)
def review(
    report_id: uuid.UUID,
    data: ReviewIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.review(db, p, report_id, data)


@router.post("/reports/{report_id}/entered-in-error", response_model=ReportOut)
def mark_error(
    report_id: uuid.UUID,
    data: ReasonIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.mark_error(db, p, report_id, data.reason)


# ---- front desk: upload only ----


@router.post("/clinics/{clinic_id}/patients/{patient_id}/reports", response_model=UploadAck, status_code=201)
def staff_upload(
    clinic_id: uuid.UUID,
    patient_id: uuid.UUID,
    meta: dict = Depends(_meta),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.staff_upload(db, p, clinic_id, patient_id, **meta)


# ---- patient ----


@router.get("/me/patients/{patient_id}/reports", response_model=list[ReportOut])
def my_reports(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.patient_reports(db, p.user, patient_id)


@router.post("/me/patients/{patient_id}/reports", response_model=ReportOut, status_code=201)
def my_upload(
    patient_id: uuid.UUID,
    clinic_id: uuid.UUID = Form(...),
    meta: dict = Depends(_meta),
    p: Principal = me,
    db: Session = Depends(get_db),
):
    return service.patient_upload(db, p.user, patient_id, clinic_id, **meta)


@router.get("/me/patients/{patient_id}/lab-orders", response_model=list[PatientOrder])
def my_orders(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.patient_orders(db, p.user, patient_id)


@router.get("/me/reports/{report_id}/file")
def my_file(report_id: uuid.UUID, download: bool = False, p: Principal = me, db: Session = Depends(get_db)):
    return _file(*service.patient_file(db, p.user, report_id), download)


@router.patch("/me/documents/{report_id}", response_model=ReportOut)
def update_document(
    report_id: uuid.UUID, data: DocumentUpdate, p: Principal = me, db: Session = Depends(get_db)
):
    return documents.update(db, p.user, report_id, data)


@router.post("/me/documents/{report_id}/withdraw", status_code=204)
def withdraw_document(report_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    documents.withdraw(db, p.user, report_id)


@router.get("/me/documents/{report_id}/history", response_model=list[DocumentChange])
def document_history(report_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return documents.history(db, p.user, report_id)
