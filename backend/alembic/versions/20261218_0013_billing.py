"""billing and payments

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _ref(name, table, nullable=False):
    return [
        sa.Column(name, sa.UUID(), nullable=nullable),
        sa.ForeignKeyConstraint([name], [f"{table}.id"]),
    ]


def _money(name, default=False):
    return sa.Column(name, sa.Numeric(12, 2), server_default="0" if default else None, nullable=False)


def _at(name, nullable=False):
    default = None if nullable else sa.text("now()")
    return sa.Column(name, sa.DateTime(timezone=True), server_default=default, nullable=nullable)


def _index(table, *columns):
    for c in columns:
        op.create_index(f"ix_{table}_{c}", table, [c])


def upgrade() -> None:
    op.create_table(
        "billing_services",
        _id(),
        *_ref("tenant_id", "tenants"),
        *_ref("clinic_id", "clinics"),
        sa.Column("name", sa.String(200), nullable=False),
        _money("price"),
        sa.Column("tax_rate", sa.Numeric(5, 2), server_default="0", nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _at("created_at"),
        _at("updated_at"),
        sa.PrimaryKeyConstraint("id"),
    )
    _index("billing_services", "tenant_id", "clinic_id")
    op.create_table(
        "billing_counters",
        *_ref("clinic_id", "clinics"),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("last_value", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("clinic_id", "kind"),
    )
    op.create_table(
        "invoices",
        _id(),
        *_ref("tenant_id", "tenants"),
        *_ref("clinic_id", "clinics"),
        *_ref("patient_id", "patients"),
        *_ref("appointment_id", "appointments", nullable=True),
        sa.Column("number", sa.String(60), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        _money("subtotal"),
        _money("discount"),
        _money("tax"),
        _money("total"),
        _money("paid", default=True),
        _money("refunded", default=True),
        _money("reversed", default=True),
        sa.Column("discount_reason", sa.String(300)),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        *_ref("issued_by", "users"),
        _at("issued_at"),
        _at("cancelled_at", nullable=True),
        *_ref("cancelled_by", "users", nullable=True),
        sa.Column("cancel_reason", sa.String(300)),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "number", name="uq_invoice_number"),
        sa.UniqueConstraint("clinic_id", "idempotency_key", name="uq_invoice_key"),
    )
    _index("invoices", "tenant_id", "clinic_id", "patient_id", "appointment_id")
    op.create_table(
        "invoice_lines",
        _id(),
        *_ref("invoice_id", "invoices"),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        *_ref("service_id", "billing_services", nullable=True),
        sa.Column("description", sa.String(250), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        _money("unit_price"),
        _money("discount"),
        sa.Column("tax_rate", sa.Numeric(5, 2), nullable=False),
        _money("tax"),
        _money("amount"),
        sa.PrimaryKeyConstraint("id"),
    )
    _index("invoice_lines", "invoice_id")
    op.create_table(
        "payments",
        _id(),
        *_ref("tenant_id", "tenants"),
        *_ref("clinic_id", "clinics"),
        *_ref("invoice_id", "invoices"),
        sa.Column("number", sa.String(60), nullable=False),
        _money("amount"),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("reference", sa.String(100)),
        sa.Column("idempotency_key", sa.String(64), nullable=False),
        *_ref("received_by", "users"),
        _at("received_at"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clinic_id", "idempotency_key", name="uq_payment_key"),
        sa.CheckConstraint("amount > 0", name="ck_payment_amount"),
    )
    _index("payments", "tenant_id", "clinic_id", "invoice_id")
    op.create_table(
        "refunds",
        _id(),
        *_ref("tenant_id", "tenants"),
        *_ref("clinic_id", "clinics"),
        *_ref("invoice_id", "invoices"),
        *_ref("payment_id", "payments"),
        sa.Column("kind", sa.String(10), nullable=False),
        _money("amount"),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("status", sa.String(10), server_default="requested", nullable=False),
        *_ref("requested_by", "users"),
        _at("requested_at"),
        *_ref("decided_by", "users", nullable=True),
        _at("decided_at", nullable=True),
        sa.Column("decision_note", sa.String(300)),
        sa.Column("method", sa.String(20)),
        sa.Column("reference", sa.String(100)),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("amount > 0", name="ck_refund_amount"),
    )
    _index("refunds", "tenant_id", "clinic_id", "invoice_id", "payment_id")

    for table in ("invoice_lines", "payments"):
        op.execute(
            f"CREATE TRIGGER {table}_no_change BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION lab_append_only()"
        )
    op.execute(
        """
        CREATE FUNCTION invoice_protected() RETURNS trigger AS $$
        DECLARE open text[] := ARRAY['paid','refunded','reversed','cancelled_at','cancelled_by','cancel_reason'];
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'invoices cannot be deleted'; END IF;
            IF OLD.cancelled_at IS NOT NULL OR (to_jsonb(NEW) - open) IS DISTINCT FROM (to_jsonb(OLD) - open) THEN
                RAISE EXCEPTION 'an issued invoice cannot be changed';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE FUNCTION refund_protected() RETURNS trigger AS $$
        DECLARE open text[] := ARRAY['status','decided_by','decided_at','decision_note','method','reference'];
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'refunds cannot be deleted'; END IF;
            IF OLD.status <> 'requested' OR (to_jsonb(NEW) - open) IS DISTINCT FROM (to_jsonb(OLD) - open) THEN
                RAISE EXCEPTION 'a refund is decided once';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table, fn in (("invoices", "invoice_protected"), ("refunds", "refund_protected")):
        op.execute(
            f"CREATE TRIGGER {table}_protected BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION {fn}()"
        )


def downgrade() -> None:
    for table in ("refunds", "payments", "invoice_lines", "invoices", "billing_counters", "billing_services"):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS refund_protected()")
    op.execute("DROP FUNCTION IF EXISTS invoice_protected()")
