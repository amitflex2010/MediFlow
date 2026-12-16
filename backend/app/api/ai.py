import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal, require_perm
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.ai import assistant, service
from app.modules.ai.schemas import (
    AcceptIn,
    AssistantIn,
    AssistantOut,
    AssistantStatus,
    ClinicSettingIn,
    ClinicSettingOut,
    ConsentChoice,
    ConsentIn,
    NoteIn,
    OutputOut,
    Status,
)

router = APIRouter(tags=["ai"])
me = Depends(require_perm(Perm.PATIENT_SELF))


@router.get("/ai/clinic-setting", response_model=ClinicSettingOut)
def clinic_setting(
    clinic_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.clinic_setting(db, p, clinic_id)


@router.put("/ai/clinic-setting", response_model=ClinicSettingOut)
def save_clinic_setting(
    data: ClinicSettingIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.save_clinic_setting(db, p, data)


@router.get("/me/patients/{patient_id}/ai-consents", response_model=list[ConsentChoice])
def consents(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return service.consent_choices(db, p.user, patient_id)


@router.put("/me/patients/{patient_id}/ai-consents/{clinic_id}", response_model=list[ConsentChoice])
def set_consent(
    patient_id: uuid.UUID,
    clinic_id: uuid.UUID,
    data: ConsentIn,
    p: Principal = me,
    db: Session = Depends(get_db),
):
    return service.set_consent(db, p.user, patient_id, clinic_id, data.granted)


@router.get("/appointments/{appointment_id}/ai/status", response_model=Status)
def appointment_status(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.appointment_status(db, p, appointment_id)


@router.get("/appointments/{appointment_id}/ai/outputs", response_model=list[OutputOut])
def appointment_outputs(
    appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.for_appointment(db, p, appointment_id)


@router.post("/appointments/{appointment_id}/ai/summary", response_model=OutputOut, status_code=201)
def summary(appointment_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.summarise(db, p, appointment_id)


@router.post("/appointments/{appointment_id}/ai/note-draft", response_model=OutputOut, status_code=201)
def note_draft(
    appointment_id: uuid.UUID,
    data: NoteIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.draft_note(db, p, appointment_id, data.notes)


@router.get("/reports/{report_id}/ai/status", response_model=Status)
def report_status(report_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.report_status(db, p, report_id)


@router.get("/reports/{report_id}/ai/outputs", response_model=list[OutputOut])
def report_outputs(
    report_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    return service.for_report(db, p, report_id)


@router.post("/reports/{report_id}/ai/extraction", response_model=OutputOut, status_code=201)
def extraction(report_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return service.extract(db, p, report_id)


@router.post("/ai/outputs/{output_id}/accept", response_model=OutputOut)
def accept(
    output_id: uuid.UUID,
    data: AcceptIn,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    return service.accept(db, p, output_id, data)


@router.post("/ai/outputs/{output_id}/reject", status_code=204)
def reject(output_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    service.reject(db, p, output_id)


@router.get("/me/patients/{patient_id}/assistant", response_model=AssistantStatus)
def assistant_status(patient_id: uuid.UUID, p: Principal = me, db: Session = Depends(get_db)):
    return assistant.status(db, p.user, patient_id)


@router.post("/me/patients/{patient_id}/assistant", response_model=AssistantOut)
def ask_assistant(patient_id: uuid.UUID, data: AssistantIn, p: Principal = me, db: Session = Depends(get_db)):
    return assistant.ask(db, p.user, patient_id, data)
