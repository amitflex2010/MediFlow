"""notifications

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

UID = pg.UUID(as_uuid=True)


def _id():
    return sa.Column("id", UID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _ts(name):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "notifications",
        _id(),
        sa.Column("tenant_id", UID, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("clinic_id", UID, sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("patient_id", UID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("user_id", UID, sa.ForeignKey("users.id")),
        sa.Column("appointment_id", UID, sa.ForeignKey("appointments.id")),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("event_at", sa.DateTime(timezone=True)),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("destination", sa.String(254)),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("link", sa.String(100)),
        sa.Column("dedupe_key", sa.String(250), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        _ts("next_attempt_at"),
        sa.Column("last_error", sa.String(300)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        sa.UniqueConstraint("dedupe_key", name="uq_notification_key"),
    )
    op.create_index("ix_notifications_tenant_id", "notifications", ["tenant_id"])
    op.create_index("ix_notifications_clinic_id", "notifications", ["clinic_id"])
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index(
        "ix_notifications_due",
        "notifications",
        ["next_attempt_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_table(
        "notification_preferences",
        _id(),
        sa.Column("user_id", UID, sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("email_enabled", sa.Boolean, nullable=False, server_default="true"),
        _ts("created_at"),
        _ts("updated_at"),
    )
    op.create_table(
        "notification_templates",
        _id(),
        sa.Column("clinic_id", UID, sa.ForeignKey("clinics.id"), nullable=False),
        sa.Column("event", sa.String(40), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("clinic_id", "event", name="uq_notification_template"),
    )


def downgrade() -> None:
    for t in ("notification_templates", "notification_preferences", "notifications"):
        op.drop_table(t)
