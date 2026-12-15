"""Import every model so Alembic sees the full metadata."""

from app.modules.audit.models import AuditEvent  # noqa: F401
from app.modules.identity.models import (  # noqa: F401
    Membership,
    OneTimeToken,
    RefreshToken,
    User,
)
from app.modules.tenants.models import Clinic, Tenant  # noqa: F401
