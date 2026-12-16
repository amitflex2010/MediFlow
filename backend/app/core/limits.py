"""Request limits per network address, counted in the database so all server processes share them."""

from datetime import UTC, datetime, timedelta

from fastapi import Depends, Request
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import hash_token
from app.db.session import get_db
from app.modules.identity.models import RateHit


def check(db: Session, action: str, subject: str, limit_: int, seconds: int) -> None:
    """Counts this request and refuses it past the limit. Committed at once: a failed try still counts."""
    now = datetime.now(UTC)
    window = datetime.fromtimestamp(now.timestamp() // seconds * seconds, UTC)
    stmt = insert(RateHit).values(key=hash_token(f"{action}:{subject}"), window_start=window, count=1)
    count = db.execute(
        stmt.on_conflict_do_update(
            index_elements=["key", "window_start"], set_={"count": RateHit.count + 1}
        ).returning(RateHit.count)
    ).scalar_one()
    if count == 1:  # a new window: a cheap moment to forget old ones
        db.execute(delete(RateHit).where(RateHit.window_start < now - timedelta(days=1)))
    db.commit()
    if count > limit_ * get_settings().rate_limit_factor:
        raise AppError(429, "too_many_requests", "Too many attempts. Please wait and try again.")


def limit(action: str, limit_: int, seconds: int):
    """A route dependency. Behind a proxy, uvicorn's --proxy-headers supplies the real address."""

    def dependency(request: Request, db: Session = Depends(get_db)) -> None:
        check(db, action, request.client.host if request.client else "unknown", limit_, seconds)

    return Depends(dependency)
