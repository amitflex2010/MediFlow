import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core.errors import AppError, not_found
from app.core.permissions import Perm
from app.db.session import get_db
from app.modules.agents import service, tools
from app.modules.agents.models import FollowUpTask
from app.modules.audit import service as audit
from app.modules.patients.models import Patient
from app.modules.tenants import service as tenants

router = APIRouter(tags=["agents"])


class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    can_act: bool = False
    days: int = Field(default=30, ge=1, le=90)


class KeyOut(BaseModel):
    id: uuid.UUID
    name: str
    can_act: bool
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None
    active: bool


class NewKeyOut(KeyOut):
    key: str  # shown once


class TaskOut(BaseModel):
    id: uuid.UUID
    due_date: date
    note: str
    patient_name: str
    status: str


def _key(k, user) -> dict:
    active = not k.revoked_at and k.expires_at > datetime.now(UTC) and k.token_version == user.token_version
    return {**{f: getattr(k, f) for f in KeyOut.model_fields if f != "active"}, "active": active}


@router.get("/agent-keys", response_model=list[KeyOut])
def keys(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return [_key(k, p.user) for k in service.list_keys(db, p.user)]


@router.post("/agent-keys", response_model=NewKeyOut, status_code=201)
def create_key(data: KeyIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    key, raw = service.create_key(db, p, data.name, data.can_act, data.days)
    return {**_key(key, p.user), "key": raw}


@router.delete("/agent-keys/{key_id}", status_code=204)
def revoke_key(key_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    service.revoke_key(db, p, key_id)
    return Response(status_code=204)


def agent_call(request: Request, db: Session = Depends(get_db)) -> tools.Call:
    """Agent keys work here and nowhere else."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.startswith(service.PREFIX):
        raise AppError(401, "not_authenticated", "An agent key is required")
    key, principal = service.authenticate(db, token)
    return tools.Call(db, principal, key)


@router.get("/agent/tools")
def list_tools(c: tools.Call = Depends(agent_call)) -> list[dict[str, Any]]:
    return tools.describe(c)


@router.post("/agent/tools/{name}")
def call_tool(name: str, args: dict[str, Any], c: tools.Call = Depends(agent_call)) -> dict[str, Any]:
    return tools.invoke(c, name, args)


def _task_clinic(db: Session, p: Principal, clinic_id: uuid.UUID) -> None:
    if p.tenant_id is None:
        raise not_found("Clinic")
    tenants.get_clinic(db, p.tenant_id, clinic_id)
    if not p.can(Perm.PATIENT_READ, clinic_id):
        raise not_found("Clinic")


@router.get("/clinics/{clinic_id}/follow-up-tasks", response_model=list[TaskOut])
def tasks(clinic_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _task_clinic(db, p, clinic_id)
    rows = db.execute(
        select(FollowUpTask, Patient.first_name, Patient.last_name)
        .join(Patient, Patient.id == FollowUpTask.patient_id)
        .where(FollowUpTask.clinic_id == clinic_id)
        .order_by((FollowUpTask.status != "open"), FollowUpTask.due_date)
        .limit(200)
    )
    return [
        TaskOut(
            id=t.id,
            due_date=t.due_date,
            note=t.note,
            patient_name=f"{first} {last or ''}".strip(),
            status=t.status,
        )
        for t, first, last in rows
    ]


@router.post("/clinics/{clinic_id}/follow-up-tasks/{task_id}/done", status_code=204)
def task_done(
    clinic_id: uuid.UUID,
    task_id: uuid.UUID,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    _task_clinic(db, p, clinic_id)
    task = db.get(FollowUpTask, task_id, with_for_update=True)
    if task is None or task.clinic_id != clinic_id:
        raise not_found("Task")
    if task.status == "open":
        task.status, task.done_by, task.done_at = "done", p.user.id, datetime.now(UTC)
        audit.record(
            db,
            action="follow_up.done",
            resource_type="follow_up_task",
            resource_id=task.id,
            actor_user_id=p.user.id,
            tenant_id=p.tenant_id,
        )
        db.commit()
    return Response(status_code=204)
