"""Skonto reminders: the job kind `skonto_reminder` and which mails were sent (P4b, ADR-038).

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-01 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "'process', 'extract', 'embed', 'investigate', 'rerun', 'sort_mail'"


def _kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_jobs_job_kind"), "jobs", type_="check")
    op.create_check_constraint(op.f("ck_jobs_job_kind"), "jobs", f"kind IN ({kinds})")


def upgrade() -> None:
    _kinds(f"{KINDS}, 'skonto_reminder'")
    # One row per invoice and deadline is what keeps a mail from being sent twice. The app
    # role gets data rights through the default privileges of migration 0014.
    op.create_table(
        "skonto_reminders",
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=False),
        sa.Column("recipient", sa.String(length=255), nullable=False),
        sa.Column(
            "sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_skonto_reminders_invoice_id_invoices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("invoice_id", "deadline", name=op.f("pk_skonto_reminders")),
    )


def downgrade() -> None:
    op.drop_table("skonto_reminders")
    op.execute("DELETE FROM jobs WHERE kind = 'skonto_reminder'")
    _kinds(KINDS)
