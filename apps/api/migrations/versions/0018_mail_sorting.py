"""Mail sorting (P2): the type of each mail and who set it, the `sort_mail` job kind with the
mail it is for, and the mail of a sorting model call.

model_calls.mail_id has no foreign key, like security_events.invoice_id: the costs stay when the
demo reset deletes mails.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPEN_JOB = "status IN ('queued', 'running')"
KINDS = "'process', 'extract', 'embed', 'investigate', 'rerun'"


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=20)


def upgrade() -> None:
    op.add_column(
        "mail_messages",
        sa.Column(
            "mail_type",
            _enum("mail_type", "invoice", "reminder", "order_confirmation", "question", "other"),
            nullable=True,
        ),
    )
    op.add_column(
        "mail_messages",
        sa.Column("type_source", _enum("mail_type_source", "rule", "model"), nullable=True),
    )
    op.add_column("mail_messages", sa.Column("type_rule", sa.String(length=50), nullable=True))
    op.drop_constraint(op.f("ck_jobs_job_kind"), "jobs", type_="check")
    op.create_check_constraint(op.f("ck_jobs_job_kind"), "jobs", f"kind IN ({KINDS}, 'sort_mail')")
    op.add_column("jobs", sa.Column("mail_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_jobs_mail_id_mail_messages"),
        "jobs",
        "mail_messages",
        ["mail_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "uq_jobs_kind_mail_id_open",
        "jobs",
        ["kind", "mail_id"],
        unique=True,
        postgresql_where=sa.text(OPEN_JOB),
    )
    op.add_column("model_calls", sa.Column("mail_id", sa.Uuid(), nullable=True))


def downgrade() -> None:
    op.drop_column("model_calls", "mail_id")
    op.drop_index("uq_jobs_kind_mail_id_open", table_name="jobs")
    op.drop_constraint(op.f("fk_jobs_mail_id_mail_messages"), "jobs", type_="foreignkey")
    op.drop_column("jobs", "mail_id")
    op.execute("DELETE FROM jobs WHERE kind = 'sort_mail'")
    op.drop_constraint(op.f("ck_jobs_job_kind"), "jobs", type_="check")
    op.create_check_constraint(op.f("ck_jobs_job_kind"), "jobs", f"kind IN ({KINDS})")
    op.drop_column("mail_messages", "type_rule")
    op.drop_column("mail_messages", "type_source")
    op.drop_column("mail_messages", "mail_type")
