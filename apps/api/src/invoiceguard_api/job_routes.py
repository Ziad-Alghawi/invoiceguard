"""The job queue for approvers (ADR-030): list jobs (failed ones by default) and queue a failed
job again. Reviewers get 403 and a security event, as for the security events."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from invoiceguard_api.auth import CurrentUser, ErrorOut
from invoiceguard_api.db import DbSession
from invoiceguard_api.jobs import AlreadyOpen, retry_failed
from invoiceguard_api.models import AuditEvent, Job, JobKind, JobStatus, User, UserRole
from invoiceguard_api.security import forbidden_event, refuse

router = APIRouter(prefix="/jobs", tags=["jobs"])

NOT_FAILED = "Only a failed job can be queued again."
ALREADY_OPEN = "A job of this kind is already queued or running for the invoice."


def require_approver(request: Request, session: DbSession, user: CurrentUser) -> User:
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can see and retry jobs.",
        )
    return user


Approver = Annotated[User, Depends(require_approver)]


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: JobKind
    status: JobStatus
    invoice_id: uuid.UUID | None
    # A sorting job's mail (ADR-031).
    mail_id: uuid.UUID | None
    attempts: int
    max_attempts: int
    run_after: datetime
    # The last failed attempt's error (an exception's type and message, no document text).
    last_error: str | None
    created_at: datetime
    finished_at: datetime | None


@router.get(
    "",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorOut, "description": "Not logged in"},
        status.HTTP_403_FORBIDDEN: {"model": ErrorOut, "description": "Not an approver"},
    },
)
def list_jobs(
    session: DbSession,
    response: Response,
    _: Approver,
    job_status: Annotated[list[JobStatus] | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[JobOut]:
    """Jobs, newest first (approvers only); `status` defaults to `failed` and can be repeated.
    `X-Total-Count` holds the number of matches."""
    statuses = job_status or [JobStatus.FAILED]
    where = Job.status.in_(statuses)
    response.headers["X-Total-Count"] = str(session.scalar(select(func.count(Job.id)).where(where)))
    jobs = session.scalars(
        select(Job).where(where).order_by(Job.id.desc()).limit(limit).offset(offset)
    )
    return [JobOut.model_validate(job) for job in jobs]


@router.post(
    "/{job_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_403_FORBIDDEN: {"model": ErrorOut, "description": "Not an approver"},
        status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown job"},
        status.HTTP_409_CONFLICT: {"model": ErrorOut, "description": "Not failed, or one open"},
    },
)
def retry_job(job_id: int, session: DbSession, user: Approver, request: Request) -> JobOut:
    """Queue a failed job again with fresh attempts (approvers only); the audit log records it."""
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    details: dict[str, Any] = {"job_id": job.id, "kind": job.kind.value}
    entity = ("invoice", str(job.invoice_id)) if job.invoice_id else ("job", str(job.id))
    try:
        retried = retry_failed(session, job_id, request.app.state.settings.job_max_attempts)
    except AlreadyOpen:
        raise HTTPException(status.HTTP_409_CONFLICT, ALREADY_OPEN) from None
    if not retried:
        raise HTTPException(status.HTTP_409_CONFLICT, NOT_FAILED)
    session.add(
        AuditEvent(
            actor=user.email,
            user_id=user.id,
            action="job.retried",
            entity_type=entity[0],
            entity_id=entity[1],
            details=details,
        )
    )
    session.commit()
    session.refresh(job)
    return JobOut.model_validate(job)
