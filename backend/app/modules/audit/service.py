import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.modules.audit.models import AuditEvent


def record(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: object = None,
    actor_user_id: uuid.UUID | None = None,
    tenant_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Adds an audit row to the caller's transaction (commits with the change it describes)."""
    db.add(
        AuditEvent(
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            actor_user_id=actor_user_id,
            tenant_id=tenant_id,
            details=details or {},
        )
    )
