"""health thresholds

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

UID = pg.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "health_thresholds",
        sa.Column("id", UID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("tenant_id", UID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("clinic_id", UID, sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("measure", sa.String(30), nullable=False),
        sa.Column("direction", sa.String(5), nullable=False),
        sa.Column("value", sa.Float, nullable=False),
        sa.Column("unit", sa.String(30), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("updated_by", UID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("clinic_id", "measure", "direction", name="uq_threshold"),
    )
    op.create_index("ix_health_thresholds_tenant_id", "health_thresholds", ["tenant_id"])


def downgrade() -> None:
    op.drop_table("health_thresholds")
