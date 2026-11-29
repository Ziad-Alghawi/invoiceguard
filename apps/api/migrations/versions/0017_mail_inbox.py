"""The mail inbox (P2, ADR-031): received mails, their attachments and the invoice each one
became; invoices link to the mail they came with.

An invoice keeps its row when its mail is deleted (mail_id set to null); an attachment keeps its
row when the demo reset deletes the invoice (invoice_id set to null). The api's role gets its
data rights through the default privileges of migration 0014.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-28 22:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=20)


def upgrade() -> None:
    op.create_table(
        "mail_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source", _enum("mail_source", "imap", "sample"), nullable=False),
        sa.Column(
            "status", _enum("mail_status", "received", "too_large", "unreadable"), nullable=False
        ),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_path", sa.String(length=255), nullable=True),
        sa.Column("message_id", sa.String(length=255), nullable=True),
        sa.Column("from_address", sa.String(length=320), nullable=True),
        sa.Column("from_domain", sa.String(length=255), nullable=True),
        sa.Column("from_name", sa.String(length=255), nullable=True),
        sa.Column("reply_to", sa.String(length=320), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("body_text", sa.Text(), nullable=True),
        sa.Column("injection_findings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mail_messages")),
        sa.UniqueConstraint("sha256", name=op.f("uq_mail_messages_sha256")),
    )
    op.create_index("ix_mail_messages_received_at", "mail_messages", ["received_at"])
    op.create_table(
        "mail_attachments",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("mail_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "outcome",
            _enum(
                "attachment_outcome",
                "invoice",
                "duplicate",
                "not_invoice",
                "too_large",
                "refused",
            ),
            nullable=False,
        ),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["mail_id"],
            ["mail_messages.id"],
            name=op.f("fk_mail_attachments_mail_id_mail_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_mail_attachments_invoice_id_invoices"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mail_attachments")),
        sa.UniqueConstraint(
            "mail_id", "position", name=op.f("uq_mail_attachments_mail_id_position")
        ),
    )
    op.create_index("ix_mail_attachments_invoice_id", "mail_attachments", ["invoice_id"])
    op.add_column("invoices", sa.Column("mail_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_invoices_mail_id_mail_messages"),
        "invoices",
        "mail_messages",
        ["mail_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_invoices_mail_id", "invoices", ["mail_id"])


def downgrade() -> None:
    op.drop_index("ix_invoices_mail_id", table_name="invoices")
    op.drop_constraint(op.f("fk_invoices_mail_id_mail_messages"), "invoices", type_="foreignkey")
    op.drop_column("invoices", "mail_id")
    op.drop_index("ix_mail_attachments_invoice_id", table_name="mail_attachments")
    op.drop_table("mail_attachments")
    op.drop_index("ix_mail_messages_received_at", table_name="mail_messages")
    op.drop_table("mail_messages")
