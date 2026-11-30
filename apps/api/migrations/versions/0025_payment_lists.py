"""Payment proposal lists, and the list each invoice is on (P4a, ADR-036).

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-30 21:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | Sequence[str] | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The app role gets data rights through the default privileges of migration 0014.
    op.create_table(
        "payment_lists",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_count", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_payment_lists_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_lists")),
    )
    op.add_column("invoices", sa.Column("payment_list_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_invoices_payment_list_id_payment_lists"),
        "invoices",
        "payment_lists",
        ["payment_list_id"],
        ["id"],
    )
    op.create_index("ix_invoices_payment_list_id", "invoices", ["payment_list_id"])


def downgrade() -> None:
    op.drop_index("ix_invoices_payment_list_id", table_name="invoices")
    op.drop_constraint(
        op.f("fk_invoices_payment_list_id_payment_lists"), "invoices", type_="foreignkey"
    )
    op.drop_column("invoices", "payment_list_id")
    op.drop_table("payment_lists")
