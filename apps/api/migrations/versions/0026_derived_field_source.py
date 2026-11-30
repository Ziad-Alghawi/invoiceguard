"""Field source `derived`: a unit price calculated from the line total and quantity (ADR-010).

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-30 22:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | Sequence[str] | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _source_check(sources: str) -> None:
    op.drop_constraint(op.f("ck_invoice_fields_field_source"), "invoice_fields", type_="check")
    op.create_check_constraint(
        op.f("ck_invoice_fields_field_source"),
        "invoice_fields",
        sa.text(f"source IN ({sources})"),
    )


def upgrade() -> None:
    _source_check("'xml', 'llm', 'derived'")


def downgrade() -> None:
    # The old schema knows no calculated values: they came out of an LLM extraction.
    op.execute("UPDATE invoice_fields SET source = 'llm' WHERE source = 'derived'")
    _source_check("'xml', 'llm'")
