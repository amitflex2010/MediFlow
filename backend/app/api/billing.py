import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_perm
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.billing import service
from app.modules.billing.schemas import (
    CancelIn,
    DaySummary,
    DecisionIn,
    InvoiceIn,
    InvoiceOut,
    InvoiceSummary,
    Options,
    PaymentIn,
    RefundIn,
    ServiceIn,
    ServiceOut,
    ServiceUpdate,
    SettingsIn,
    SettingsOut,
)

router = APIRouter(tags=["billing"])
# discounts, cancellations, the price list and refund decisions are checked for billing:admin in the service
staff = Depends(require_perm(Perm.BILLING_MANAGE))
me = Depends(require_perm(Perm.PATIENT_SELF))


def _pdf(file: tuple[bytes, str]) -> Response:
    content, name = file
    safe = name.encode("ascii", "replace").decode()
    headers = {"Content-Disposition": f'attachment; filename="{safe}"', "Cache-Control": "private, no-store"}
    return Response(content, media_type="application/pdf", headers=headers)


@router.get("/billing/settings", response_model=SettingsOut)
def get_settings(clinic_id: uuid.UUID, p: Principal = staff, db: Session = Depends(get_db)):
    return service.get_settings(db, p, clinic_id)


@router.put("/billing/settings", response_model=SettingsOut)
def save_settings(data: SettingsIn, p: Principal = staff, db: Session = Depends(get_db)):
    return service.save_settings(db, p, data)


@router.get("/billing/services", response_model=list[ServiceOut])
def list_services(clinic_id: uuid.UUID, p: Principal = staff, db: Session = Depends(get_db)):
    return service.list_services(db, p, clinic_id)


@router.post("/billing/services", response_model=ServiceOut, status_code=201)
def create_service(data: ServiceIn, p: Principal = staff, db: Session = Depends(get_db)):
    return service.create_service(db, p, data)


@router.patch("/billing/services/{service_id}", response_model=ServiceOut)
def update_service(
    service_id: uuid.UUID, data: ServiceUpdate, p: Principal = staff, db: Session = Depends(get_db)
):
    return service.update_service(db, p, service_id, data)


@router.get("/billing/options", response_model=Options)
def options(
    clinic_id: uuid.UUID,
    appointment_id: uuid.UUID | None = None,
    p: Principal = staff,
    db: Session = Depends(get_db),
):
    return service.options(db, p, clinic_id, appointment_id)


@router.get("/billing/summary", response_model=DaySummary)
def summary(
    clinic_id: uuid.UUID, on: date | None = None, p: Principal = staff, db: Session = Depends(get_db)
):
    return service.day_summary(db, p, clinic_id, on)


@router.get("/invoices", response_model=list[InvoiceSummary])
def list_invoices(
    clinic_id: uuid.UUID,
    status: str | None = Query(default=None, pattern="^(pending|paid|cancelled|refund_waiting)$"),
    q: str | None = Query(default=None, max_length=100),
    on: date | None = None,
    p: Principal = staff,
    db: Session = Depends(get_db),
):
    return service.list_invoices(db, p, clinic_id, status, q, on)


@router.post("/invoices", response_model=InvoiceOut, status_code=201)
def create_invoice(data: InvoiceIn, p: Principal = staff, db: Session = Depends(get_db)):
    return service.create_invoice(db, p, data)


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: uuid.UUID, p: Principal = staff, db: Session = Depends(get_db)):
    return service.get_invoice(db, p, invoice_id)


@router.post("/invoices/{invoice_id}/payments", response_model=InvoiceOut)
def pay(invoice_id: uuid.UUID, data: PaymentIn, p: Principal = staff, db: Session = Depends(get_db)):
    return service.pay(db, p, invoice_id, data)


@router.post("/invoices/{invoice_id}/refunds", response_model=InvoiceOut)
def request_refund(
    invoice_id: uuid.UUID, data: RefundIn, p: Principal = staff, db: Session = Depends(get_db)
):
    return service.request_refund(db, p, invoice_id, data)


@router.post("/refunds/{refund_id}/decision", response_model=InvoiceOut)
def decide_refund(
    refund_id: uuid.UUID, data: DecisionIn, p: Principal = staff, db: Session = Depends(get_db)
):
    return service.decide_refund(db, p, refund_id, data)


@router.post("/invoices/{invoice_id}/cancel", response_model=InvoiceOut)
def cancel(invoice_id: uuid.UUID, data: CancelIn, p: Principal = staff, db: Session = Depends(get_db)):
    return service.cancel_invoice(db, p, invoice_id, data)


@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf(invoice_id: uuid.UUID, p: Principal = staff, db: Session = Depends(get_db)):
    return _pdf(service.invoice_pdf(db, p, invoice_id))


@router.get("/payments/{payment_id}/receipt")
def receipt_pdf(payment_id: uuid.UUID, p: Principal = staff, db: Session = Depends(get_db)):
    return _pdf(service.receipt_pdf(db, p, payment_id))


@router.get("/me/patients/{patient_id}/invoices", response_model=list[InvoiceOut])
def my_invoices(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.list_for_patient(db, p.user, patient_id)


@router.get("/me/invoices/{invoice_id}/pdf")
def my_invoice_pdf(invoice_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return _pdf(service.patient_invoice_pdf(db, p.user, invoice_id))


@router.get("/me/payments/{payment_id}/receipt")
def my_receipt_pdf(payment_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return _pdf(service.patient_receipt_pdf(db, p.user, payment_id))
