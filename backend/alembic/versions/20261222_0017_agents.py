"""AI agents: keys, proposed actions, follow-up tasks, and separate switches and consent.

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def _ref(name: str, table: str, nullable: bool = False, index: bool = False) -> sa.Column:
    return sa.Column(
        name, postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{table}.id"), nullable=nullable, index=index
    )


def _id() -> sa.Column:
    return sa.Column(
        "id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def _at(name: str, default: bool = False, nullable: bool = False) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        server_default=sa.func.now() if default else None,
        nullable=nullable,
    )


def upgrade() -> None:
    op.create_table(
        "agent_keys",
        _id(),
        _ref("user_id", "users", index=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("can_act", sa.Boolean, nullable=False),
        sa.Column("token_version", sa.Integer, nullable=False),
        _at("created_at", default=True),
        _at("expires_at"),
        _at("revoked_at", nullable=True),
        _at("last_used_at", nullable=True),
    )
    op.create_table(
        "agent_proposals",
        _id(),
        _ref("key_id", "agent_keys", index=True),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("params", postgresql.JSONB, nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        _at("created_at", default=True),
        _at("expires_at"),
        sa.Column("result", postgresql.JSONB),
    )
    op.create_table(
        "follow_up_tasks",
        _id(),
        _ref("tenant_id", "tenants", index=True),
        _ref("clinic_id", "clinics", index=True),
        _ref("patient_id", "patients", index=True),
        sa.Column("due_date", sa.Date, nullable=False),
        sa.Column("note", sa.String(300), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        _ref("created_by", "users"),
        _at("created_at", default=True),
        _ref("done_by", "users", nullable=True),
        _at("done_at", nullable=True),
    )
    off = sa.text("false")
    op.add_column(
        "ai_clinic_settings", sa.Column("agents_enabled", sa.Boolean, nullable=False, server_default=off)
    )
    op.add_column("ai_consents", sa.Column("agents_granted", sa.Boolean, nullable=False, server_default=off))


def downgrade() -> None:
    op.drop_column("ai_consents", "agents_granted")
    op.drop_column("ai_clinic_settings", "agents_enabled")
    op.drop_table("follow_up_tasks")
    op.drop_table("agent_proposals")
    op.drop_table("agent_keys")
