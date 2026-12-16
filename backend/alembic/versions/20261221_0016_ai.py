"""AI assistance: clinic switch, patient consent, drafts.

Revision ID: 0016
Revises: 0015
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def _uuid(name: str, table: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{table}.id"), nullable=nullable)


def _id() -> sa.Column:
    return sa.Column(
        "id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def _at(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "ai_clinic_settings",
        _id(),
        _uuid("tenant_id", "tenants"),
        _uuid("clinic_id", "clinics"),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        _uuid("updated_by", "users"),
        _at("updated_at"),
        sa.UniqueConstraint("clinic_id"),
    )
    op.create_index("ix_ai_clinic_settings_tenant_id", "ai_clinic_settings", ["tenant_id"])
    op.create_table(
        "ai_consents",
        _id(),
        _uuid("patient_id", "patients"),
        _uuid("clinic_id", "clinics"),
        sa.Column("granted", sa.Boolean(), nullable=False),
        _uuid("updated_by", "users"),
        _at("updated_at"),
        sa.UniqueConstraint("patient_id", "clinic_id", name="uq_ai_consent"),
    )
    op.create_index("ix_ai_consents_patient_id", "ai_consents", ["patient_id"])
    op.create_table(
        "ai_outputs",
        _id(),
        _uuid("tenant_id", "tenants"),
        _uuid("clinic_id", "clinics"),
        _uuid("patient_id", "patients"),
        _uuid("appointment_id", "appointments", nullable=True),
        _uuid("report_id", "reports", nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("prompt_version", sa.String(20), nullable=False),
        sa.Column("model", sa.String(60), nullable=False),
        _uuid("requested_by", "users"),
        sa.Column("content", postgresql.JSONB()),
        sa.Column("input_note", sa.Text()),
        sa.Column("error_code", sa.String(40)),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("latency_ms", sa.Integer()),
        _at("created_at"),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        _uuid("decided_by", "users", nullable=True),
    )
    for column in ("tenant_id", "clinic_id", "patient_id", "appointment_id", "report_id"):
        op.create_index(f"ix_ai_outputs_{column}", "ai_outputs", [column])


def downgrade() -> None:
    op.drop_table("ai_outputs")
    op.drop_table("ai_consents")
    op.drop_table("ai_clinic_settings")
