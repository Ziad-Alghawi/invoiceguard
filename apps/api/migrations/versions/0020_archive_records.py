"""The archive record (P2, ADR-032): every received file with its bytes, SHA-256, receipt time,
source, validation reports and retention date. Append-only, like the audit log: a trigger
rejects UPDATE and DELETE, and the api's role may only read and insert (migration 0014's default
privileges gave it UPDATE and DELETE, which are revoked here). TRUNCATE stays possible for the
owner only: the test database resets and the demo's nightly reset.

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-29 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "invoiceguard_app"


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=20)


def upgrade() -> None:
    op.create_table(
        "archive_records",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "kind", _enum("archive_kind", "original", "mail", "validation_report"), nullable=False
        ),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("mail_id", sa.Uuid(), nullable=True),
        sa.Column("source", _enum("archive_source", "upload", "mail"), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retain_until", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_archive_records")),
    )
    op.create_index("ix_archive_records_invoice_id", "archive_records", ["invoice_id"])
    op.create_index("ix_archive_records_mail_id", "archive_records", ["mail_id"])
    op.create_index("ix_archive_records_sha256", "archive_records", ["sha256"])
    op.execute(
        """
        CREATE FUNCTION archive_records_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'archive_records is append-only: % is not allowed', TG_OP;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER archive_records_append_only
        BEFORE UPDATE OR DELETE ON archive_records
        FOR EACH ROW EXECUTE FUNCTION archive_records_append_only()
        """
    )
    op.execute(f"REVOKE UPDATE, DELETE ON archive_records FROM {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP TRIGGER archive_records_append_only ON archive_records")
    op.execute("DROP FUNCTION archive_records_append_only()")
    op.drop_index("ix_archive_records_sha256", table_name="archive_records")
    op.drop_index("ix_archive_records_mail_id", table_name="archive_records")
    op.drop_index("ix_archive_records_invoice_id", table_name="archive_records")
    op.drop_table("archive_records")
