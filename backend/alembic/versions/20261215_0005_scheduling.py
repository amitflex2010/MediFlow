"""scheduling

Revision ID: 0005
Revises: 0004
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "doctor_schedules",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("doctor_id", sa.UUID(), nullable=False),
        sa.Column("clinic_id", sa.UUID(), nullable=False),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),
        sa.Column("start_minute", sa.SmallInteger(), nullable=False),
        sa.Column("end_minute", sa.SmallInteger(), nullable=False),
        sa.Column("slot_duration_minutes", sa.Integer(), nullable=True),
        sa.Column("buffer_minutes", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "consultation_types",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default='["in_person"]',
            nullable=False,
        ),
        sa.Column("breaks", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"],
            ["doctor_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_doctor_schedules_clinic_id"), "doctor_schedules", ["clinic_id"], unique=False)
    op.create_index(op.f("ix_doctor_schedules_doctor_id"), "doctor_schedules", ["doctor_id"], unique=False)
    op.create_index(op.f("ix_doctor_schedules_tenant_id"), "doctor_schedules", ["tenant_id"], unique=False)
    op.create_table(
        "schedule_exceptions",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("doctor_id", sa.UUID(), nullable=True),
        sa.Column("clinic_id", sa.UUID(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("start_minute", sa.SmallInteger(), nullable=True),
        sa.Column("end_minute", sa.SmallInteger(), nullable=True),
        sa.Column("windows", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"],
            ["doctor_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_schedule_exceptions_clinic_id"), "schedule_exceptions", ["clinic_id"], unique=False
    )
    op.create_index(
        op.f("ix_schedule_exceptions_doctor_id"), "schedule_exceptions", ["doctor_id"], unique=False
    )
    op.create_index(
        op.f("ix_schedule_exceptions_tenant_id"), "schedule_exceptions", ["tenant_id"], unique=False
    )
    op.create_table(
        "slot_reservations",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("clinic_id", sa.UUID(), nullable=False),
        sa.Column("doctor_id", sa.UUID(), nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consultation_type", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("held_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("patient_id", sa.UUID(), nullable=True),
        sa.Column("appointment_id", sa.UUID(), nullable=True),
        sa.Column("needs_attention", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.id"],
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"],
            ["doctor_profiles.id"],
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_slot_reservations_clinic_id"), "slot_reservations", ["clinic_id"], unique=False)
    op.create_index(op.f("ix_slot_reservations_doctor_id"), "slot_reservations", ["doctor_id"], unique=False)
    op.create_index(
        op.f("ix_slot_reservations_patient_id"), "slot_reservations", ["patient_id"], unique=False
    )
    op.create_index(op.f("ix_slot_reservations_tenant_id"), "slot_reservations", ["tenant_id"], unique=False)
    op.execute(
        "ALTER TABLE doctor_schedules ADD CONSTRAINT ck_schedule_times CHECK "
        "(day_of_week BETWEEN 0 AND 6 AND start_minute >= 0 AND end_minute <= 1440 "
        "AND start_minute < end_minute AND buffer_minutes BETWEEN 0 AND 120 "
        "AND (slot_duration_minutes IS NULL OR slot_duration_minutes BETWEEN 5 AND 240) "
        "AND (effective_to IS NULL OR effective_to >= effective_from) "
        "AND status IN ('active','inactive'))"
    )
    op.execute(
        "ALTER TABLE schedule_exceptions ADD CONSTRAINT ck_exception_shape CHECK ("
        "end_date >= start_date "
        "AND kind IN ('leave','emergency','holiday','block','override') "
        "AND ((start_minute IS NULL AND end_minute IS NULL) "
        "     OR (start_minute IS NOT NULL AND end_minute IS NOT NULL "
        "         AND start_minute >= 0 AND end_minute <= 1440 AND start_minute < end_minute)) "
        "AND (kind = 'holiday' OR doctor_id IS NOT NULL) "
        "AND (kind <> 'holiday' OR doctor_id IS NULL) "
        "AND (kind <> 'block' OR (start_minute IS NOT NULL AND start_date = end_date)) "
        "AND (kind <> 'override' OR jsonb_array_length(windows) > 0))"
    )
    op.execute(
        "ALTER TABLE slot_reservations ADD CONSTRAINT ck_reservation_shape CHECK "
        "(start_at < end_at AND status IN ('held','booked','released','expired'))"
    )
    # No two active schedules of one doctor may overlap in time, across ALL clinics.
    op.execute(
        "ALTER TABLE doctor_schedules ADD CONSTRAINT ex_doctor_schedule_overlap EXCLUDE USING gist ("
        "doctor_id WITH =, day_of_week WITH =, "
        "daterange(effective_from, effective_to, '[]') WITH &&, "
        "int4range(start_minute, end_minute) WITH &&) WHERE (status = 'active')"
    )
    # No two held/booked reservations of one doctor may overlap, across ALL clinics.
    op.execute(
        "ALTER TABLE slot_reservations ADD CONSTRAINT ex_reservation_overlap EXCLUDE USING gist ("
        "doctor_id WITH =, tstzrange(start_at, end_at, '[)') WITH &&) "
        "WHERE (status IN ('held','booked'))"
    )
    # ### end Alembic commands ###


def downgrade() -> None:
    op.drop_index(op.f("ix_slot_reservations_tenant_id"), table_name="slot_reservations")
    op.drop_index(op.f("ix_slot_reservations_patient_id"), table_name="slot_reservations")
    op.drop_index(op.f("ix_slot_reservations_doctor_id"), table_name="slot_reservations")
    op.drop_index(op.f("ix_slot_reservations_clinic_id"), table_name="slot_reservations")
    op.drop_table("slot_reservations")
    op.drop_index(op.f("ix_schedule_exceptions_tenant_id"), table_name="schedule_exceptions")
    op.drop_index(op.f("ix_schedule_exceptions_doctor_id"), table_name="schedule_exceptions")
    op.drop_index(op.f("ix_schedule_exceptions_clinic_id"), table_name="schedule_exceptions")
    op.drop_table("schedule_exceptions")
    op.drop_index(op.f("ix_doctor_schedules_tenant_id"), table_name="doctor_schedules")
    op.drop_index(op.f("ix_doctor_schedules_doctor_id"), table_name="doctor_schedules")
    op.drop_index(op.f("ix_doctor_schedules_clinic_id"), table_name="doctor_schedules")
    op.drop_table("doctor_schedules")
    # ### end Alembic commands ###
