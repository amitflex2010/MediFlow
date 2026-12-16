"""Agent keys, rate limits, and the propose-then-confirm flow. The tools themselves are in tools.py."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Principal, principal_for
from app.core.errors import AppError, forbidden, not_found
from app.core.security import hash_token, new_opaque_token
from app.modules.agents.models import AgentKey, AgentProposal
from app.modules.audit import service as audit
from app.modules.audit.models import AuditEvent
from app.modules.identity.models import User

log = logging.getLogger(__name__)

PREFIX = "mfa_"
CALLS_PER_10_MIN = 100
PROPOSALS_PER_HOUR = 20
PROPOSAL_MINUTES = 10


def _now() -> datetime:
    return datetime.now(UTC)


def create_key(db: Session, p: Principal, name: str, can_act: bool, days: int) -> tuple[AgentKey, str]:
    if p.is_super_admin:
        raise forbidden("Platform administrators cannot create agent keys")
    raw = PREFIX + new_opaque_token()[0]
    key = AgentKey(
        user_id=p.user.id,
        name=name,
        key_hash=hash_token(raw),
        can_act=can_act,
        token_version=p.user.token_version,
        expires_at=_now() + timedelta(days=days),
    )
    db.add(key)
    db.flush()
    audit.record(
        db,
        action="agent.key_created",
        resource_type="agent_key",
        resource_id=key.id,
        actor_user_id=p.user.id,
        tenant_id=p.tenant_id,
        details={"can_act": can_act, "days": days},
    )
    db.commit()
    return key, raw


def list_keys(db: Session, user: User) -> list[AgentKey]:
    q = select(AgentKey).where(AgentKey.user_id == user.id).order_by(AgentKey.created_at.desc())
    return list(db.scalars(q.limit(50)))


def revoke_key(db: Session, p: Principal, key_id: uuid.UUID) -> None:
    key = db.scalar(select(AgentKey).where(AgentKey.id == key_id, AgentKey.user_id == p.user.id))
    if key is None:
        raise not_found("Key")
    key.revoked_at = key.revoked_at or _now()
    audit.record(
        db,
        action="agent.key_revoked",
        resource_type="agent_key",
        resource_id=key.id,
        actor_user_id=p.user.id,
        tenant_id=p.tenant_id,
    )
    db.commit()


def authenticate(db: Session, raw: str) -> tuple[AgentKey, Principal]:
    key = db.scalar(select(AgentKey).where(AgentKey.key_hash == hash_token(raw)))
    if key is None or not raw.startswith(PREFIX) or key.revoked_at or key.expires_at <= _now():
        raise AppError(401, "not_authenticated", "This agent key is not valid")
    return key, principal_for(db, key.user_id, key.token_version)


def _count(db: Session, user_id: uuid.UUID, action: str, since: timedelta) -> int:
    q = select(func.count()).select_from(AuditEvent)
    q = q.where(
        AuditEvent.actor_user_id == user_id,
        AuditEvent.action == action,
        AuditEvent.created_at > _now() - since,
    )
    return db.scalar(q) or 0


def record(db: Session, p: Principal, key: AgentKey, action: str, **details: object) -> None:
    audit.record(
        db,
        action=action,
        resource_type="agent_key",
        resource_id=key.id,
        actor_user_id=p.user.id,
        tenant_id=p.tenant_id,
        details=details,
    )


def admit(db: Session, p: Principal, key: AgentKey, tool: str) -> None:
    """Counts the call before it runs, so failures and refusals count too."""
    db.execute(select(User.id).where(User.id == p.user.id).with_for_update())  # one count at a time
    if _count(db, p.user.id, "agent.tool", timedelta(minutes=10)) >= CALLS_PER_10_MIN:
        raise AppError(429, "too_many_calls", "Too many tool calls. Try again in a few minutes.")
    key.last_used_at = _now()
    record(db, p, key, "agent.tool", tool=tool)
    db.commit()


def parse[T: BaseModel](shape: type[T], args: dict) -> T:
    try:
        return shape.model_validate(args)
    except ValidationError as e:
        where = ", ".join(sorted({".".join(str(x) for x in err["loc"]) or "input" for err in e.errors()}))
        raise AppError(422, "validation_error", f"Check these values: {where}") from e


def propose(db: Session, p: Principal, key: AgentKey, action: str, params: dict, summary: str) -> dict:
    if _count(db, p.user.id, "agent.proposed", timedelta(hours=1)) >= PROPOSALS_PER_HOUR:
        raise AppError(429, "too_many_proposals", "Too many proposed actions. Try again later.")
    row = AgentProposal(
        key_id=key.id,
        action=action,
        params=params,
        status="pending",
        expires_at=_now() + timedelta(minutes=PROPOSAL_MINUTES),
    )
    db.add(row)
    db.flush()
    record(db, p, key, "agent.proposed", tool=action, proposal_id=str(row.id))
    db.commit()
    return {"proposal_id": str(row.id), "summary": summary, "expires_in_minutes": PROPOSAL_MINUTES}


def _proposal(db: Session, key: AgentKey, proposal_id: uuid.UUID) -> AgentProposal:
    row = db.scalar(
        select(AgentProposal)
        .where(AgentProposal.id == proposal_id, AgentProposal.key_id == key.id)
        .with_for_update()
    )
    if row is None:
        raise not_found("Proposed action")
    return row


def cancel(db: Session, p: Principal, key: AgentKey, proposal_id: uuid.UUID) -> dict:
    row = _proposal(db, key, proposal_id)
    if row.status != "pending":
        raise AppError(409, "not_pending", "This action is no longer waiting")
    row.status = "cancelled"
    record(db, p, key, "agent.action", tool=row.action, proposal_id=str(row.id), outcome="cancelled")
    db.commit()
    return {"cancelled": True}


def confirm(db: Session, p: Principal, key: AgentKey, proposal_id: uuid.UUID, by: str, run) -> dict:
    """Runs a proposed action once. `run(action, params)` re-checks permissions as they are now."""
    row = _proposal(db, key, proposal_id)
    if row.status == "done":
        return {**(row.result or {}), "already_done": True}
    if row.status != "pending" or row.expires_at <= _now():
        raise AppError(409, "not_pending", "This action has expired or was already used. Propose it again.")
    action, params = row.action, row.params
    row.status = "running"  # claimed and committed first: it can never run twice
    db.commit()
    note = {"tool": action, "proposal_id": str(proposal_id), "confirmed_by": by}
    try:
        result = run(action, params)
    except AppError as e:
        db.rollback()
        _proposal(db, key, proposal_id).status = "failed"
        record(db, p, key, "agent.action", outcome=e.code, **note)
        db.commit()
        raise
    row = _proposal(db, key, proposal_id)
    row.status, row.result = "done", result
    record(db, p, key, "agent.action", outcome="done", **note)
    db.commit()
    return result
