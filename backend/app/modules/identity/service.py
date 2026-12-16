import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, not_found
from app.core.permissions import CLINIC_SCOPED_ROLES, Role
from app.core.security import (
    DUMMY_HASH,
    create_access_token,
    hash_password,
    hash_token,
    new_opaque_token,
    password_is_strong,
    verify_password,
)
from app.modules.audit import service as audit
from app.modules.identity.models import Membership, OneTimeToken, RefreshToken, User
from app.modules.identity.schemas import MembershipIn, UserCreate
from app.modules.tenants.models import Clinic, Tenant

REFRESH_GRACE_SECONDS = 10
INVALID = AppError(401, "invalid_credentials", "Invalid email or password")
BAD_TOKEN = AppError(400, "invalid_token", "This link is invalid or has expired")


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------- sessions ----------------


def _issue_session(db: Session, user: User, family_id: uuid.UUID | None = None) -> tuple[str, str]:
    s = get_settings()
    raw, hashed = new_opaque_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hashed,
            family_id=family_id or uuid.uuid4(),
            expires_at=_now() + timedelta(days=s.refresh_token_days),
        )
    )
    return create_access_token(user.id, user.token_version), raw


def start_session(db: Session, user: User) -> tuple[str, str]:
    tokens = _issue_session(db, user)
    db.commit()
    return tokens


def _tenant_active(db: Session, user: User) -> bool:
    if user.tenant_id is None:
        return True
    tenant = db.get(Tenant, user.tenant_id)
    return tenant is not None and tenant.status == "active"


def login(db: Session, email: str, password: str) -> tuple[str, str]:
    s = get_settings()
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None or user.password_hash is None:
        verify_password(password, DUMMY_HASH)
        raise INVALID
    locked = user.locked_until is not None and user.locked_until > _now()
    ok = verify_password(password, user.password_hash)
    if locked:
        raise INVALID  # even the right password is refused while locked
    if not ok:
        user.failed_attempts += 1
        if user.failed_attempts >= s.max_failed_logins:
            user.failed_attempts = 0
            user.locked_until = _now() + timedelta(minutes=s.lockout_minutes)
            audit.record(
                db,
                action="auth.lockout",
                resource_type="user",
                resource_id=user.id,
                tenant_id=user.tenant_id,
            )
        db.commit()
        raise INVALID
    if user.status != "active":
        raise INVALID
    if not _tenant_active(db, user):
        raise AppError(403, "tenant_suspended", "This organisation is not active")
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = _now()
    tokens = _issue_session(db, user)
    audit.record(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
        tenant_id=user.tenant_id,
    )
    db.commit()
    return tokens


def refresh(db: Session, raw: str | None) -> tuple[str, str]:
    if not raw:
        raise AppError(401, "not_authenticated", "Authentication required")
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if token is None:
        raise AppError(401, "not_authenticated", "Authentication required")
    if token.revoked_at is not None:
        if _now() - token.revoked_at < timedelta(seconds=REFRESH_GRACE_SECONDS):
            # Just rotated: a parallel tab/request raced us. Refuse, but don't punish the family.
            raise AppError(401, "not_authenticated", "Authentication required")
        # An old rotated token was replayed: treat the whole family as stolen.
        _revoke_family(db, token.family_id)
        db.commit()
        raise AppError(401, "not_authenticated", "Authentication required")
    user = db.get(User, token.user_id)
    if token.expires_at <= _now() or user is None or user.status != "active" or not _tenant_active(db, user):
        raise AppError(401, "not_authenticated", "Authentication required")
    token.revoked_at = _now()
    tokens = _issue_session(db, user, token.family_id)
    db.commit()
    return tokens


def _revoke_family(db: Session, family_id: uuid.UUID) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


def logout(db: Session, raw: str | None) -> None:
    if not raw:
        return
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if token is not None:
        _revoke_family(db, token.family_id)
        db.commit()


def revoke_all_sessions(db: Session, user: User) -> None:
    """Invalidates refresh tokens and every access token issued so far (token_version)."""
    user.token_version += 1
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


# ---------------- activation / password reset ----------------


def create_one_time_token(db: Session, user: User, purpose: str) -> str:
    raw, hashed = new_opaque_token()
    db.add(
        OneTimeToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hashed,
            expires_at=_now() + timedelta(hours=get_settings().one_time_token_hours),
        )
    )
    return raw


def request_password_reset(db: Session, email: str) -> tuple[str, str] | None:
    """(purpose, token). Someone not yet activated gets a new activation link instead."""
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None or user.status not in ("active", "pending"):
        return None
    purpose = "activation" if user.status == "pending" else "password_reset"
    raw = create_one_time_token(db, user, purpose)
    audit.record(
        db,
        action="auth.password_reset_requested",
        resource_type="user",
        resource_id=user.id,
        tenant_id=user.tenant_id,
    )
    db.commit()
    return purpose, raw


def consume_token(db: Session, purpose: str, raw: str, password: str) -> None:
    if not password_is_strong(password):
        raise AppError(422, "weak_password", "Password needs 10+ characters with letters and digits")
    tok = db.scalar(
        select(OneTimeToken).where(
            OneTimeToken.token_hash == hash_token(raw), OneTimeToken.purpose == purpose
        )
    )
    if tok is None or tok.used_at is not None or tok.expires_at <= _now():
        raise BAD_TOKEN
    user = db.get(User, tok.user_id)
    if user is None or user.status not in ({"pending"} if purpose == "activation" else {"active"}):
        raise BAD_TOKEN
    user.password_hash = hash_password(password)
    user.failed_attempts = 0
    user.locked_until = None
    if purpose == "activation":
        user.status = "active"
    tok.used_at = _now()
    revoke_all_sessions(db, user)
    audit.record(
        db,
        action="auth.activated" if purpose == "activation" else "auth.password_reset",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=user.id,
        tenant_id=user.tenant_id,
    )
    db.commit()


# ---------------- users (tenant scoped) ----------------


def _validate_memberships(
    db: Session, tenant_id: uuid.UUID, role: str, clinic_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    ids = list(dict.fromkeys(clinic_ids))
    if Role(role) in CLINIC_SCOPED_ROLES and not ids:
        raise AppError(422, "clinic_required", f"A {role} must be assigned to at least one clinic")
    if ids:
        found = set(db.scalars(select(Clinic.id).where(Clinic.tenant_id == tenant_id, Clinic.id.in_(ids))))
        if found != set(ids):
            raise not_found("Clinic")
    return ids


def _add_memberships(db: Session, user: User, role: str, clinic_ids: list[uuid.UUID]) -> None:
    for cid in clinic_ids or [None]:  # type: ignore[list-item]
        db.add(Membership(user_id=user.id, clinic_id=cid, role=role))


def create_user(db: Session, tenant_id: uuid.UUID, data: UserCreate, actor: User) -> tuple[User, str]:
    email = data.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise AppError(409, "email_in_use", "A user with this email already exists")
    ids = _validate_memberships(db, tenant_id, data.role, data.clinic_ids)
    user = User(tenant_id=tenant_id, email=email, full_name=data.full_name, status="pending")
    db.add(user)
    db.flush()
    if data.role == Role.DOCTOR:
        # Doctors get a profile; their clinic access is derived from doctor-clinic associations.
        from app.modules.doctors.service import attach_default_profile

        attach_default_profile(db, tenant_id, user, ids, actor)
    else:
        _add_memberships(db, user, data.role, ids)
    raw = create_one_time_token(db, user, "activation")
    audit.record(
        db,
        action="user.create",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"role": data.role, "clinic_ids": [str(i) for i in ids]},
    )
    db.commit()
    return user, raw


def get_user(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id))
    if user is None:
        raise not_found("User")
    return user


def list_staff(
    db: Session,
    tenant_id: uuid.UUID,
    role: str | None,
    clinic_id: uuid.UUID | None,
    status: str | None,
) -> list[User]:
    """Non-doctor staff (clinic admins and receptionists), optionally filtered."""
    q = select(User).where(User.tenant_id == tenant_id)
    roles = [role] if role else [Role.CLINIC_ADMIN, Role.RECEPTIONIST]
    sub = select(Membership.user_id).where(Membership.role.in_(roles))
    if clinic_id:
        sub = sub.where((Membership.clinic_id == clinic_id) | Membership.clinic_id.is_(None))
    q = q.where(User.id.in_(sub))
    if status:
        q = q.where(User.status == status)
    return list(db.scalars(q.order_by(User.full_name)))


def list_users(db: Session, tenant_id: uuid.UUID) -> list[User]:
    return list(db.scalars(select(User).where(User.tenant_id == tenant_id).order_by(User.full_name)))


def memberships_of(db: Session, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Membership]]:
    out: dict[uuid.UUID, list[Membership]] = {i: [] for i in user_ids}
    if user_ids:
        for m in db.scalars(select(Membership).where(Membership.user_id.in_(user_ids))):
            out[m.user_id].append(m)
    return out


def replace_memberships(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, items: list[MembershipIn], actor: User
) -> User:
    user = get_user(db, tenant_id, user_id)
    if user.id == actor.id:
        raise AppError(409, "self_change", "You cannot change your own roles")
    if not items:
        raise AppError(422, "role_required", "At least one role is required")
    from app.modules.doctors.models import DoctorProfile

    has_profile = db.scalar(select(DoctorProfile.id).where(DoctorProfile.user_id == user.id))
    if has_profile or any(i.role == Role.DOCTOR for i in items):
        raise AppError(
            409,
            "doctor_managed_elsewhere",
            "Doctor access is managed through the doctor's clinic associations",
        )
    resolved = [(i.role, _validate_memberships(db, tenant_id, i.role, i.clinic_ids)) for i in items]
    db.query(Membership).filter(Membership.user_id == user.id).delete()
    for role, ids in resolved:
        _add_memberships(db, user, role, ids)
    user.token_version += 1  # permissions changed: force re-authentication
    audit.record(
        db,
        action="user.roles_change",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"roles": [{"role": r, "clinic_ids": [str(i) for i in ids]} for r, ids in resolved]},
    )
    db.commit()
    return user


def set_user_status(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, status: str, actor: User) -> User:
    user = get_user(db, tenant_id, user_id)
    if user.id == actor.id:
        raise AppError(409, "self_change", "You cannot change your own status")
    if user.status == "pending":
        raise AppError(409, "not_activated", "User has not activated their account yet")
    old, user.status = user.status, status
    if status != "active":
        revoke_all_sessions(db, user)
    audit.record(
        db,
        action="user.status_change",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
        details={"from": old, "to": status},
    )
    db.commit()
    return user


def revoke_user_sessions(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, actor: User) -> None:
    user = get_user(db, tenant_id, user_id)
    revoke_all_sessions(db, user)
    audit.record(
        db,
        action="user.sessions_revoked",
        resource_type="user",
        resource_id=user.id,
        actor_user_id=actor.id,
        tenant_id=tenant_id,
    )
    db.commit()
