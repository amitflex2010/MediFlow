"""records timeline: selective sharing, patient documents, surgeries and vaccinations

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

_ERROR = "'error_marked_at' - 'error_marked_by' - 'error_reason'"
_WITHDRAWN = "'withdrawn_at' - 'withdrawn_by'"
_DETAILS = "'title' - 'report_date' - 'lab_name' - 'category' - 'description'"
_STATUS = "status IN ('active', 'resolved', 'entered_in_error')"


def _item_check(kinds: str) -> None:
    op.execute("ALTER TABLE clinical_items DROP CONSTRAINT ck_clinical_item")
    op.execute(
        f"ALTER TABLE clinical_items ADD CONSTRAINT ck_clinical_item CHECK (kind IN ({kinds}) AND {_STATUS})"
    )


def upgrade() -> None:
    op.add_column("record_consents", sa.Column("purpose", sa.String(length=300), nullable=True))
    op.add_column("record_consents", sa.Column("record_types", postgresql.JSONB(), nullable=True))
    op.add_column("reports", sa.Column("category", sa.String(length=30), nullable=True))
    op.add_column("reports", sa.Column("description", sa.String(length=1000), nullable=True))
    op.add_column("reports", sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reports", sa.Column("withdrawn_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=True))
    op.create_table(
        "report_metadata_changes",
        sa.Column("report_id", sa.UUID(), sa.ForeignKey("reports.id"), nullable=False),
        sa.Column("changed_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("previous", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
    )
    op.create_index("ix_report_metadata_changes_report_id", "report_metadata_changes", ["report_id"])
    op.execute(
        "CREATE TRIGGER report_metadata_changes_no_change BEFORE UPDATE OR DELETE ON report_metadata_changes "
        "FOR EACH ROW EXECUTE FUNCTION lab_append_only()"
    )
    _item_check("'allergy', 'condition', 'medication', 'procedure', 'vaccination'")
    # A patient may correct the details of their own upload, or withdraw it. The file never changes.
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION report_protected() RETURNS trigger AS $$
        DECLARE
            old_row jsonb;
            new_row jsonb;
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'reports cannot be deleted'; END IF;
            IF OLD.error_marked_at IS NOT NULL OR OLD.withdrawn_at IS NOT NULL THEN
                RAISE EXCEPTION 'a report cannot be changed once withdrawn or marked as entered in error';
            END IF;
            old_row := to_jsonb(OLD) - {_ERROR} - {_WITHDRAWN};
            new_row := to_jsonb(NEW) - {_ERROR} - {_WITHDRAWN};
            IF OLD.source = 'patient' THEN
                old_row := old_row - {_DETAILS};
                new_row := new_row - {_DETAILS};
            END IF;
            IF new_row IS DISTINCT FROM old_row THEN
                RAISE EXCEPTION 'a report file and its record cannot be changed';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION report_protected() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'reports cannot be deleted'; END IF;
            IF OLD.error_marked_at IS NOT NULL OR
               (to_jsonb(NEW) - {_ERROR}) IS DISTINCT FROM (to_jsonb(OLD) - {_ERROR}) THEN
                RAISE EXCEPTION 'a report cannot be changed; it can only be marked as entered in error';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    # NOT VALID: procedure and vaccination entries already recorded are kept, not destroyed
    op.execute("ALTER TABLE clinical_items DROP CONSTRAINT ck_clinical_item")
    op.execute(
        "ALTER TABLE clinical_items ADD CONSTRAINT ck_clinical_item CHECK "
        f"(kind IN ('allergy', 'condition', 'medication') AND {_STATUS}) NOT VALID"
    )
    op.drop_table("report_metadata_changes")
    for column in ("withdrawn_by", "withdrawn_at", "description", "category"):
        op.drop_column("reports", column)
    op.drop_column("record_consents", "record_types")
    op.drop_column("record_consents", "purpose")
