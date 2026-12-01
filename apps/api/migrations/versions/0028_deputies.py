"""Deputies: who approves for an approver during a date range (P4b, ADR-037).

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-01 09:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One setting per approver; the app role gets data rights through migration 0014.
    op.create_table(
        "deputies",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("deputy_id", sa.Uuid(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.CheckConstraint("deputy_id <> user_id", name=op.f("ck_deputies_other_person")),
        sa.CheckConstraint("ends_on >= starts_on", name=op.f("ck_deputies_date_order")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_deputies_user_id_users")),
        sa.ForeignKeyConstraint(
            ["deputy_id"], ["users.id"], name=op.f("fk_deputies_deputy_id_users")
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_deputies")),
    )


def downgrade() -> None:
    op.drop_table("deputies")
