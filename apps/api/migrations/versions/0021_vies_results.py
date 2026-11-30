"""VIES cache (P3a, ADR-033): the last valid or invalid answer per VAT ID.

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-30 01:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The api's role gets read and write through the default privileges of migration 0014.
    op.create_table(
        "vies_results",
        sa.Column("vat_id", sa.String(length=32), primary_key=True),
        sa.Column("valid", sa.Boolean(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("vies_results")
