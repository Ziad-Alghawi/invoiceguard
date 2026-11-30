"""Bank change requests: a new supplier IBAN waits for a call-back and a second person (P3c,
ADR-035).

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-30 14:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | Sequence[str] | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The api's role gets read and write through the default privileges of migration 0014.
    op.create_table(
        "bank_change_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("iban", sa.String(length=34), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("master_phone", sa.String(length=30), nullable=True),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("contact_name", sa.String(length=255), nullable=True),
        sa.Column("called_phone", sa.String(length=30), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "status IN ('open', 'confirmed', 'rejected')",
            name=op.f("ck_bank_change_requests_bank_change_status"),
        ),
        # Four eyes, also below the application: nobody confirms their own request.
        sa.CheckConstraint(
            "status <> 'confirmed' OR (requested_by IS NOT NULL AND decided_by <> requested_by)",
            name=op.f("ck_bank_change_requests_four_eyes"),
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_bank_change_requests_invoice_id_invoices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_bank_change_requests_supplier_id_suppliers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"], ["users.id"], name=op.f("fk_bank_change_requests_requested_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"], ["users.id"], name=op.f("fk_bank_change_requests_decided_by_users")
        ),
        sa.UniqueConstraint(
            "invoice_id", "iban", name=op.f("uq_bank_change_requests_invoice_id_iban")
        ),
    )
    op.create_index("ix_bank_change_requests_supplier_id", "bank_change_requests", ["supplier_id"])


def downgrade() -> None:
    op.drop_table("bank_change_requests")
