import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_perm
from app.core.config import get_settings
from app.core.errors import forbidden
from app.core.permissions import PERMISSION_CATALOGUE, ROLE_PERMISSIONS, Perm
from app.db.session import get_db
from app.modules.audit.models import AuditEvent
from app.modules.identity import service
from app.modules.identity.models import User
from app.modules.identity.schemas import (
    AuditOut,
    MembershipIn,
    MembershipOut,
    UserCreate,
    UserCreated,
    UserOut,
    UserStatusIn,
    UserUpdate,
)

router = APIRouter(tags=["users"])


def _admin(perm: Perm):
    """Tenant-wide admins only: user management is not delegated to clinic-scoped roles."""

    def dep(p: Principal = Depends(require_perm(perm))) -> Principal:
        if not p.is_tenant_wide(perm):
            raise forbidden()
        return p

    return dep


def _out(db: Session, users: list[User]) -> list[UserOut]:
    ms = service.memberships_of(db, [u.id for u in users])
    return [
        UserOut.model_validate(u).model_copy(
            update={"memberships": [MembershipOut.model_validate(m) for m in ms[u.id]]}
        )
        for u in users
    ]


@router.get("/users", response_model=list[UserOut])
def list_users(p: Principal = Depends(_admin(Perm.USER_READ)), db: Session = Depends(get_db)):
    return _out(db, service.list_users(db, p.tenant_id))  # type: ignore[arg-type]


@router.post("/users", response_model=UserCreated, status_code=201)
def create_user(
    data: UserCreate,
    p: Principal = Depends(_admin(Perm.USER_MANAGE)),
    db: Session = Depends(get_db),
):
    user, raw = service.create_user(db, p.tenant_id, data, p.user)  # type: ignore[arg-type]
    dev = get_settings().environment == "development"
    return UserCreated(**_out(db, [user])[0].model_dump(), activation_token=raw if dev else None)


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(
    user_id: uuid.UUID,
    p: Principal = Depends(_admin(Perm.USER_READ)),
    db: Session = Depends(get_db),
):
    return _out(db, [service.get_user(db, p.tenant_id, user_id)])[0]  # type: ignore[arg-type]


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    data: UserUpdate,
    p: Principal = Depends(_admin(Perm.USER_MANAGE)),
    db: Session = Depends(get_db),
):
    user = service.get_user(db, p.tenant_id, user_id)  # type: ignore[arg-type]
    user.full_name = data.full_name
    db.commit()
    return _out(db, [user])[0]


@router.put("/users/{user_id}/roles", response_model=UserOut)
def set_roles(
    user_id: uuid.UUID,
    items: list[MembershipIn],
    p: Principal = Depends(_admin(Perm.USER_MANAGE)),
    db: Session = Depends(get_db),
):
    user = service.replace_memberships(db, p.tenant_id, user_id, items, p.user)  # type: ignore[arg-type]
    return _out(db, [user])[0]


@router.patch("/users/{user_id}/status", response_model=UserOut)
def set_status(
    user_id: uuid.UUID,
    data: UserStatusIn,
    p: Principal = Depends(_admin(Perm.USER_MANAGE)),
    db: Session = Depends(get_db),
):
    user = service.set_user_status(db, p.tenant_id, user_id, data.status, p.user)  # type: ignore[arg-type]
    return _out(db, [user])[0]


@router.post("/users/{user_id}/revoke-sessions", status_code=204)
def revoke_sessions(
    user_id: uuid.UUID,
    p: Principal = Depends(_admin(Perm.USER_MANAGE)),
    db: Session = Depends(get_db),
) -> None:
    service.revoke_user_sessions(db, p.tenant_id, user_id, p.user)  # type: ignore[arg-type]


@router.get("/roles")
def roles(_: Principal = Depends(require_perm(Perm.CLINIC_READ))) -> dict:
    return {
        "permissions": {k.value: v for k, v in PERMISSION_CATALOGUE.items()},
        "roles": {r.value: sorted(p.value for p in ps) for r, ps in ROLE_PERMISSIONS.items()},
    }


@router.get("/audit-events", response_model=list[AuditOut])
def audit_events(
    limit: int = 100,
    p: Principal = Depends(require_perm(Perm.AUDIT_READ)),
    db: Session = Depends(get_db),
):
    q = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(min(limit, 500))
    if not p.is_super_admin:
        if not p.is_tenant_wide(Perm.AUDIT_READ):
            raise forbidden()
        q = q.where(AuditEvent.tenant_id == p.tenant_id)
    return list(db.scalars(q))
