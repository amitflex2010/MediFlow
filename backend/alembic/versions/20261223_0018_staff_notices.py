"""Notices to clinic staff: per-clinic switches, messages without a patient, and when one gave up.

Revision ID: 0018
Revises: 0017
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def _at(name: str, default: bool = True) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.func.now() if default else None, nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "staff_notice_settings",
        sa.Column(
            "id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column("clinic_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="false"),
        _at("covered_until", default=False),
        _at("created_at"),
        _at("updated_at"),
        sa.UniqueConstraint("clinic_id", "kind", name="uq_staff_notice"),
    )
    op.alter_column("notifications", "patient_id", nullable=True)
    op.add_column("notifications", sa.Column("failed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("notifications", "failed_at")
    op.execute("DELETE FROM notifications WHERE patient_id IS NULL")
    op.alter_column("notifications", "patient_id", nullable=False)
    op.drop_table("staff_notice_settings")
