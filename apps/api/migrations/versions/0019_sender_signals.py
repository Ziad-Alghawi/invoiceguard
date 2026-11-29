"""Sender signals (P2): the supplier's known mail domains (master data) and the receiving server's
SPF, DKIM and DMARC verdicts on each mail.

Existing suppliers start with the domain of their master-data contact address, which the company
already trusts for supplier mail (ADR-018).

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-29 19:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "suppliers",
        sa.Column(
            "email_domains",
            postgresql.ARRAY(sa.String(length=255)),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE suppliers SET email_domains = ARRAY[lower(split_part(contact_email, '@', 2))] "
        "WHERE contact_email LIKE '%_@_%'"
    )
    op.add_column(
        "mail_messages",
        sa.Column("authentication", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("mail_messages", "authentication")
    op.drop_column("suppliers", "email_domains")
