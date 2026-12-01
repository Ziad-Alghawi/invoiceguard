"""Learned supplier rules, and which rule version pre-filled a booking (P4c, ADR-039).

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-01 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The app role gets data rights through the default privileges of migration 0014.
    op.create_table(
        "supplier_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("line_key", sa.Text(), nullable=False),
        sa.Column("example_text", sa.Text(), nullable=False),
        sa.Column("account", sa.String(8), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("accepted_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_supplier_rules_supplier_id_suppliers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["accepted_by"], ["users.id"], name=op.f("fk_supplier_rules_accepted_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_rules")),
        sa.UniqueConstraint(
            "supplier_id", "line_key", "version", name="uq_supplier_rules_supplier_key_version"
        ),
    )
    op.create_index(
        "uq_supplier_rules_active",
        "supplier_rules",
        ["supplier_id", "line_key"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.add_column("bookings", sa.Column("rule_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("bookings", "rule_version")
    op.drop_table("supplier_rules")
