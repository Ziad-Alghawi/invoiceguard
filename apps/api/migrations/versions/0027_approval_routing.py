"""Approval routing: a cost centre per supplier and the approval rules (P4b, ADR-037).

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-01 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | Sequence[str] | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The app role gets data rights through the default privileges of migration 0014.
    op.add_column("suppliers", sa.Column("cost_centre", sa.String(length=20), nullable=True))
    op.create_table(
        "approval_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("cost_centre", sa.String(length=20), nullable=True),
        sa.Column("above_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("approver_id", sa.Uuid(), nullable=False),
        sa.Column("second_approver_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "above_amount >= 0", name=op.f("ck_approval_rules_above_amount_not_negative")
        ),
        sa.CheckConstraint(
            "second_approver_id <> approver_id", name=op.f("ck_approval_rules_two_people")
        ),
        sa.ForeignKeyConstraint(
            ["approver_id"], ["users.id"], name=op.f("fk_approval_rules_approver_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["second_approver_id"],
            ["users.id"],
            name=op.f("fk_approval_rules_second_approver_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_approval_rules")),
    )
    # One rule per cost centre and amount; "all cost centres" (NULL) counts as one of them.
    op.create_index(
        "uq_approval_rules_cost_centre_above_amount",
        "approval_rules",
        ["cost_centre", "above_amount"],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    op.drop_table("approval_rules")
    op.drop_column("suppliers", "cost_centre")
