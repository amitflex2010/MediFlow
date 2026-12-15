import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.db.session import get_db
from app.modules.consultations import service
from app.modules.consultations.schemas import (
    AddendumIn,
    ConsultationOut,
    ConsultationSave,
    DiagnosisOut,
    FinalizeIn,
    ItemIn,
    ItemOut,
    ItemResolve,
    VitalsIn,
    VitalsOut,
)

router = APIRouter(tags=["consultations"])


@router.post("/appointments/{appointment_id}/consultation", response_model=ConsultationOut)
def start(appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.start(db, p, appointment_id)


@router.get("/appointments/{appointment_id}/consultation", response_model=ConsultationOut)
def get(appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.get(db, p, appointment_id)


@router.put("/appointments/{appointment_id}/consultation", response_model=ConsultationOut)
def save(
    appointment_id: uuid.UUID,
    data: ConsultationSave,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.save(db, p, appointment_id, data)


@router.post("/appointments/{appointment_id}/consultation/finalize", response_model=ConsultationOut)
def finalize(
    appointment_id: uuid.UUID,
    data: FinalizeIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.finalize(db, p, appointment_id, data)


@router.post(
    "/appointments/{appointment_id}/consultation/addenda", response_model=ConsultationOut, status_code=201
)
def addendum(
    appointment_id: uuid.UUID,
    data: AddendumIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.add_addendum(db, p, appointment_id, data)


@router.get("/diagnoses", response_model=list[DiagnosisOut])
def diagnoses(
    q: str = Query(default="", max_length=100),
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.search_diagnoses(db, p, q)


@router.get("/appointments/{appointment_id}/vitals", response_model=list[VitalsOut])
def vitals(appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.list_vitals(db, p, appointment_id)


@router.post("/appointments/{appointment_id}/vitals", response_model=VitalsOut, status_code=201)
def record_vitals(
    appointment_id: uuid.UUID,
    data: VitalsIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.record_vitals(db, p, appointment_id, data)


@router.get("/appointments/{appointment_id}/clinical-items", response_model=list[ItemOut])
def items(
    appointment_id: uuid.UUID,
    include_inactive: bool = False,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.list_items(db, p, appointment_id, include_inactive)


@router.post("/appointments/{appointment_id}/clinical-items", response_model=ItemOut, status_code=201)
def add_item(
    appointment_id: uuid.UUID,
    data: ItemIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.add_item(db, p, appointment_id, data)


@router.post("/appointments/{appointment_id}/clinical-items/{item_id}/resolve", response_model=ItemOut)
def resolve_item(
    appointment_id: uuid.UUID,
    item_id: uuid.UUID,
    data: ItemResolve,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.resolve_item(db, p, appointment_id, item_id, data)
