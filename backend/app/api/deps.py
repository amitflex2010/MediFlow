import uuid
from dataclasses import dataclass, field

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, forbidden
from app.core.permissions import ROLE_PERMISSIONS, Perm, Role
from app.core.security import decode_access_token
from app.db.session import get_db
from app.modules.identity.models import Membership, User
from app.modules.tenants.models import Tenant


@dataclass
class Principal:
    user: User
    tenant: Tenant | None
    memberships: list[Membership] = field(default_factory=list)

    @property
    def tenant_id(self) -> uuid.UUID | None:
        return self.user.tenant_id

    @property
    def is_super_admin(self) -> bool:
        return any(m.role == Role.SUPER_ADMIN for m in self.memberships)

    def can(self, perm: Perm, clinic_id: uuid.UUID | None = None) -> bool:
        """True if any membership grants `perm` (for the clinic, when one is given)."""
        for m in self.memberships:
            if perm not in ROLE_PERMISSIONS.get(Role(m.role), frozenset()):
                continue
            if clinic_id is None or m.clinic_id is None or m.clinic_id == clinic_id:
                return True
        return False

    def is_tenant_wide(self, perm: Perm) -> bool:
        return self.tenant_id is not None and self.accessible_clinic_ids(perm) is None

    def accessible_clinic_ids(self, perm: Perm) -> set[uuid.UUID] | None:
        """None = every clinic of the tenant; otherwise the explicit set."""
        ids: set[uuid.UUID] = set()
        for m in self.memberships:
            if perm in ROLE_PERMISSIONS.get(Role(m.role), frozenset()):
                if m.clinic_id is None:
                    return None
                ids.add(m.clinic_id)
        return ids


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    decoded = decode_access_token(token) if scheme.lower() == "bearer" else None
    if decoded is None:
        raise AppError(401, "not_authenticated", "Authentication required")
    # Status is re-checked from the database on every request so suspension is immediate.
    return principal_for(db, *decoded)


def principal_for(db: Session, user_id: uuid.UUID, version: int) -> Principal:
    """Who this is now. Shared by sign-in tokens and agent keys, so both are refused alike."""
    user = db.get(User, user_id)
    if user is None or user.status != "active" or user.token_version != version:
        raise AppError(401, "not_authenticated", "Authentication required")
    tenant = db.get(Tenant, user.tenant_id) if user.tenant_id else None
    if tenant is not None and tenant.status != "active":
        raise AppError(403, "tenant_suspended", "This organisation is not active")
    memberships = list(db.scalars(select(Membership).where(Membership.user_id == user.id)))
    return Principal(user=user, tenant=tenant, memberships=memberships)


def require_perm(perm: Perm):
    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.can(perm):
            raise forbidden()
        return principal

    return dependency


def require_tenant(principal: Principal = Depends(get_principal)) -> uuid.UUID:
    if principal.tenant_id is None:
        raise forbidden("A tenant context is required")
    return principal.tenant_id
