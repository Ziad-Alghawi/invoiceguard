"""The PostgreSQL job queue (ADR-030): add, claim, finish, retry.

- `enqueue` adds a job in the caller's transaction, so a job exists exactly when the data it works
  on was committed (an upload and its processing job commit together). One open job per kind and
  invoice (a partial unique index): adding it again is a no-op.
- `claim` takes the oldest due job with `SELECT ... FOR UPDATE SKIP LOCKED`, marks it `running`
  with a lease and counts the attempt, in one short transaction. Two workers never get the same
  job; neither waits for the other.
- A failed attempt is queued again after an exponential backoff until `max_attempts`, then the
  job is `failed` and stays in the table for approvers. A job whose lease ran out (its worker was
  stopped) counts as a failed attempt (`requeue_expired`).
- A deferred job (the daily LLM budget) waits until a given time without using an attempt.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api.models import OPEN_JOB, Job, JobKind, JobStatus

logger = logging.getLogger(__name__)

INTERRUPTED_ERROR = "Interrupted: the worker stopped before the job finished."
# An error message is for people reading the jobs list; a traceback stays in the worker's log.
MAX_ERROR_CHARS = 500


@dataclass(frozen=True)
class QueueSettings:
    max_attempts: int
    # The wait after the first failed attempt; it doubles after each further one.
    backoff_seconds: float
    # How long a claimed job may run before another worker may take it again.
    lease_seconds: float


@dataclass(frozen=True)
class ClaimedJob:
    id: int
    kind: JobKind
    invoice_id: uuid.UUID | None
    mail_id: uuid.UUID | None
    payload: dict[str, Any]
    # This attempt's number, from 1.
    attempt: int
    max_attempts: int


def enqueue(
    session: Session,
    kind: JobKind,
    max_attempts: int,
    *,
    invoice_id: uuid.UUID | None = None,
    mail_id: uuid.UUID | None = None,
    payload: dict[str, Any] | None = None,
) -> bool:
    """Add a job for an invoice or a mail in the caller's transaction (the caller commits);
    False when the same kind is already open for it."""
    target = "invoice_id" if mail_id is None else "mail_id"
    statement = (
        insert(Job)
        .values(
            kind=kind,
            status=JobStatus.QUEUED,
            invoice_id=invoice_id,
            mail_id=mail_id,
            payload=payload or {},
            attempts=0,
            max_attempts=max_attempts,
        )
        .on_conflict_do_nothing(index_elements=["kind", target], index_where=text(OPEN_JOB))
        .returning(Job.id)
    )
    return session.execute(statement).scalar_one_or_none() is not None


def set_queued_payload(
    session: Session, kind: JobKind, invoice_id: uuid.UUID, payload: dict[str, Any]
) -> bool:
    """Give the queued job of this kind for the invoice a new payload (the caller commits);
    False when none is queued (it is running, or there is none)."""
    changed = session.execute(
        update(Job)
        .where(Job.kind == kind, Job.invoice_id == invoice_id, Job.status == JobStatus.QUEUED)
        .values(payload=payload)
        .returning(Job.id)
    ).scalar_one_or_none()
    return changed is not None


def claim(
    session_factory: sessionmaker[Session], worker_id: str, lease_seconds: float
) -> ClaimedJob | None:
    """Mark the oldest due queued job `running` for this worker; None when nothing is due."""
    due = (
        select(Job.id)
        .where(Job.status == JobStatus.QUEUED, Job.run_after <= func.now())
        .order_by(Job.run_after, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    with session_factory() as session:
        row = session.execute(
            update(Job)
            .where(Job.id == due)
            .values(
                status=JobStatus.RUNNING,
                attempts=Job.attempts + 1,
                locked_by=worker_id,
                locked_until=func.now() + timedelta(seconds=lease_seconds),
            )
            .returning(
                Job.id,
                Job.kind,
                Job.invoice_id,
                Job.mail_id,
                Job.payload,
                Job.attempts,
                Job.max_attempts,
            )
        ).one_or_none()
        session.commit()
    if row is None:
        return None
    return ClaimedJob(
        row.id, row.kind, row.invoice_id, row.mail_id, row.payload, row.attempts, row.max_attempts
    )


def _mine(job: ClaimedJob, worker_id: str) -> Any:
    # A worker whose lease ran out must not overwrite the outcome of the worker that took over.
    return (Job.id == job.id) & (Job.status == JobStatus.RUNNING) & (Job.locked_by == worker_id)


def complete(session_factory: sessionmaker[Session], job: ClaimedJob, worker_id: str) -> None:
    with session_factory() as session:
        session.execute(
            update(Job)
            .where(_mine(job, worker_id))
            .values(status=JobStatus.DONE, locked_until=None, finished_at=func.now())
        )
        session.commit()


def backoff(settings: QueueSettings, attempt: int) -> timedelta:
    """The wait after failed attempt number `attempt`: base, 2 x base, 4 x base, ..."""
    return timedelta(seconds=settings.backoff_seconds * 2 ** (attempt - 1))


def fail_attempt(
    session_factory: sessionmaker[Session],
    job: ClaimedJob,
    worker_id: str,
    error: str,
    settings: QueueSettings,
) -> JobStatus:
    """Queue the job again after its backoff, or mark it `failed` after its last attempt."""
    failed = job.attempt >= job.max_attempts
    values: dict[str, Any] = {"locked_until": None, "last_error": error[:MAX_ERROR_CHARS]}
    if failed:
        values |= {"status": JobStatus.FAILED, "finished_at": func.now()}
    else:
        values |= {
            "status": JobStatus.QUEUED,
            "run_after": func.now() + backoff(settings, job.attempt),
        }
    with session_factory() as session:
        session.execute(update(Job).where(_mine(job, worker_id)).values(**values))
        session.commit()
    return JobStatus.FAILED if failed else JobStatus.QUEUED


def defer(
    session_factory: sessionmaker[Session], job: ClaimedJob, worker_id: str, until: datetime
) -> None:
    """Queue the job again for `until`; the attempt is not counted."""
    with session_factory() as session:
        session.execute(
            update(Job)
            .where(_mine(job, worker_id))
            .values(
                status=JobStatus.QUEUED,
                attempts=Job.attempts - 1,
                run_after=until,
                locked_until=None,
            )
        )
        session.commit()


def requeue_expired(session_factory: sessionmaker[Session]) -> int:
    """Running jobs whose lease ran out: queued again at once (the lease was the wait), or
    `failed` after their last attempt."""
    expired = (Job.status == JobStatus.RUNNING) & (Job.locked_until < func.now())
    with session_factory() as session:
        failed = session.execute(
            update(Job)
            .where(expired, Job.attempts >= Job.max_attempts)
            .values(
                status=JobStatus.FAILED,
                locked_until=None,
                last_error=INTERRUPTED_ERROR,
                finished_at=func.now(),
            )
            .returning(Job.id)
        ).all()
        queued = session.execute(
            update(Job)
            .where(expired)
            .values(
                status=JobStatus.QUEUED,
                locked_until=None,
                last_error=INTERRUPTED_ERROR,
                run_after=func.now(),
            )
            .returning(Job.id)
        ).all()
        session.commit()
    return len(failed) + len(queued)


class AlreadyOpen(Exception):
    """The same kind of job is already queued or running for the invoice."""


def retry_failed(session: Session, job_id: int, max_attempts: int) -> bool:
    """Queue a `failed` job again with fresh attempts (the caller commits); False when it is not
    failed (or unknown). Raises AlreadyOpen when another job of its kind is open for the
    invoice; the transaction is then rolled back."""
    try:
        retried = session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == JobStatus.FAILED)
            .values(
                status=JobStatus.QUEUED,
                attempts=0,
                max_attempts=max_attempts,
                run_after=func.now(),
                finished_at=None,
            )
            .returning(Job.id)
        ).scalar_one_or_none()
    except IntegrityError as error:
        session.rollback()
        raise AlreadyOpen(str(job_id)) from error
    return retried is not None
