import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.prescriptions import service
from app.modules.prescriptions.schemas import (
    AmendIn,
    IssueIn,
    MedicineActive,
    MedicineIn,
    MedicineOut,
    PrescriptionOut,
    PrescriptionSave,
    PrescriptionSummary,
)

router = APIRouter(tags=["prescriptions"])
me = Depends(require_perm(Perm.PATIENT_SELF))


def _pdf(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---- medicine catalogue ----


@router.get("/medicines", response_model=list[MedicineOut])
def search_medicines(
    q: str = Query(default="", max_length=100),
    include_inactive: bool = False,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.search_medicines(db, p, q, include_inactive)


@router.post("/medicines", response_model=MedicineOut, status_code=201)
def create_medicine(data: MedicineIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.create_medicine(db, p, data)


@router.patch("/medicines/{medicine_id}", response_model=MedicineOut)
def set_active(
    medicine_id: uuid.UUID,
    data: MedicineActive,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.set_medicine_active(db, p, medicine_id, data.active)


# ---- doctor ----


@router.post("/appointments/{appointment_id}/prescription", response_model=PrescriptionOut)
def create(appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.create(db, p, appointment_id)


@router.get("/appointments/{appointment_id}/prescription", response_model=PrescriptionOut)
def for_appointment(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.get_for_appointment(db, p, appointment_id)


@router.get("/prescriptions/{rx_id}", response_model=PrescriptionOut)
def get(rx_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.get(db, p, rx_id)


@router.put("/prescriptions/{rx_id}", response_model=PrescriptionOut)
def save(
    rx_id: uuid.UUID,
    data: PrescriptionSave,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.save(db, p, rx_id, data)


@router.post("/prescriptions/{rx_id}/review", response_model=PrescriptionOut)
def review(rx_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.review(db, p, rx_id)


@router.post("/prescriptions/{rx_id}/issue", response_model=PrescriptionOut)
def issue(
    rx_id: uuid.UUID, data: IssueIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.issue(db, p, rx_id, data)


@router.post("/prescriptions/{rx_id}/amend", response_model=PrescriptionOut, status_code=201)
def amend(
    rx_id: uuid.UUID, data: AmendIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.amend(db, p, rx_id, data)


@router.post("/prescriptions/{rx_id}/discard", response_model=PrescriptionOut)
def discard(rx_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.discard(db, p, rx_id)


@router.get("/prescriptions/{rx_id}/pdf")
def doctor_pdf(rx_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return _pdf(*service.doctor_pdf(db, p, rx_id))


# ---- patient ----


@router.get("/me/patients/{patient_id}/prescriptions", response_model=list[PrescriptionSummary])
def my_prescriptions(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.list_for_patient(db, p.user, patient_id)


@router.get("/me/prescriptions/{rx_id}", response_model=PrescriptionOut)
def my_prescription(rx_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.get_for_patient(db, p.user, rx_id)


@router.get("/me/prescriptions/{rx_id}/pdf")
def my_pdf(rx_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return _pdf(*service.patient_pdf(db, p.user, rx_id))
