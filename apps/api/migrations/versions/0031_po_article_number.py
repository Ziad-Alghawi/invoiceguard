"""The article number of a purchase-order line, matched with BT-155 and BT-156 (P4c, ADR-039).

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-01 11:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | Sequence[str] | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("purchase_order_lines", sa.Column("article_number", sa.String(50)))


def downgrade() -> None:
    op.drop_column("purchase_order_lines", "article_number")
