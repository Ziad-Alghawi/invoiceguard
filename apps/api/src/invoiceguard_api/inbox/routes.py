"""The inbox for logged-in users (ADR-031): received mails with their attachments and the
invoices they became, and "send sample mail" where it is switched on (the demo).

A mail's headers, text and attachment names are untrusted: they go out as JSON strings, which
the web shows as text, never as markup.
"""

import uuid
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from importlib.resources import files
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.db import DbSession
from invoiceguard_api.inbox.ingest import ingest_mail
from invoiceguard_api.invoices import ErrorOut
from invoiceguard_api.models import (
    AttachmentOutcome,
    AuditEvent,
    MailMessage,
    MailSource,
    MailStatus,
    MailType,
    MailTypeSource,
)
from invoiceguard_api.storage import FileStorage

router = APIRouter(prefix="/mails", tags=["mails"], dependencies=[Depends(current_user)])

SAMPLES = files("invoiceguard_api") / "inbox" / "samples"
SAMPLE_SENT = "mail.sample_sent"
SAMPLES_OFF = "Sample mails are switched off here (INVOICEGUARD_MAIL_SAMPLES)."


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    position: int
    filename: str
    content_type: str
    size_bytes: int
    outcome: AttachmentOutcome
    # The invoice it became, or the existing invoice it duplicates.
    invoice_id: uuid.UUID | None
    detail: str | None


class MailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: MailSource
    status: MailStatus
    received_at: datetime
    sent_at: datetime | None
    from_address: str | None
    from_name: str | None
    subject: str | None
    # Null until sorted (no model key, the daily budget, or the model call is still queued).
    mail_type: MailType | None
    # `rule` or `model`, and the rule's name.
    type_source: MailTypeSource | None
    type_rule: str | None
    attachments: list[AttachmentOut]


class MailDetailOut(MailOut):
    reply_to: str | None
    message_id: str | None
    size_bytes: int
    # Plain text only; HTML mails are reduced to their text.
    body_text: str | None
    # The prompt-injection scan of subject and text: rule and snippet per finding.
    injection_findings: list[dict[str, Any]]


class SampleOut(BaseModel):
    name: str
    subject: str | None


def _mail_or_404(session: Session, mail_id: uuid.UUID) -> MailMessage:
    mail = session.scalar(
        select(MailMessage)
        .where(MailMessage.id == mail_id)
        .options(selectinload(MailMessage.attachments))
    )
    if mail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Mail not found.")
    return mail


@router.get("")
def list_mails(
    session: DbSession,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[MailOut]:
    """Received mails, newest first, each with its attachments and their invoices;
    `X-Total-Count` holds the number of mails."""
    response.headers["X-Total-Count"] = str(session.scalar(select(func.count(MailMessage.id))))
    mails = session.scalars(
        select(MailMessage)
        .options(selectinload(MailMessage.attachments))
        .order_by(MailMessage.received_at.desc(), MailMessage.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [MailOut.model_validate(mail) for mail in mails]


def _sample_names() -> list[str]:
    return sorted(entry.name for entry in SAMPLES.iterdir() if entry.name.endswith(".eml"))


def _require_samples(request: Request) -> None:
    if not request.app.state.settings.mail_samples:
        raise HTTPException(status.HTTP_404_NOT_FOUND, SAMPLES_OFF)


@router.get("/samples", responses={status.HTTP_404_NOT_FOUND: {"model": ErrorOut}})
def list_samples(request: Request) -> list[SampleOut]:
    """The packaged sample mails "send sample mail" can inject (404 where switched off)."""
    _require_samples(request)
    samples = []
    for name in _sample_names():
        message = message_from_bytes((SAMPLES / name).read_bytes(), policy=policy.default)
        subject = message.get("Subject")
        samples.append(SampleOut(name=name, subject=None if subject is None else str(subject)))
    return samples


def fresh_copy(raw: bytes, now: datetime) -> bytes:
    """The sample with a new Message-ID and Date: each send is a new mail, as when a supplier
    sends the same invoice again (its attachments are then duplicates of the first invoice)."""
    message = message_from_bytes(raw, policy=policy.default)
    assert isinstance(message, EmailMessage)
    del message["Message-ID"]
    del message["Date"]
    message["Message-ID"] = make_msgid(domain="samples.invoiceguard.example")
    message["Date"] = format_datetime(now)
    return message.as_bytes(policy=policy.SMTP)


def _check_sample_rate(session: Session, user_id: uuid.UUID, max_per_hour: int | None) -> None:
    if max_per_hour is None:
        return
    sent = session.scalar(
        select(func.count(AuditEvent.id)).where(
            AuditEvent.user_id == user_id,
            AuditEvent.action == SAMPLE_SENT,
            AuditEvent.at >= datetime.now(UTC) - timedelta(hours=1),
        )
    )
    if sent is not None and sent >= max_per_hour:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Sample limit reached: {max_per_hour} mails per hour. Try again later.",
        )


@router.post(
    "/samples/{name}",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Off, or no such sample"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorOut, "description": "Hourly limit"},
    },
)
def send_sample(name: str, session: DbSession, user: CurrentUser, request: Request) -> MailOut:
    """Inject a packaged sample mail into the inbox, through the same code as an IMAP mail
    (the demo runs no mail server). Its invoice attachments go to the queue like an upload's."""
    _require_samples(request)
    if name not in _sample_names():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such sample mail.")
    settings = request.app.state.settings
    _check_sample_rate(session, user.id, settings.upload_max_per_hour)
    storage: FileStorage = request.app.state.storage
    raw = fresh_copy((SAMPLES / name).read_bytes(), datetime.now(UTC))
    sort_with_model = request.app.state.services.mail_sorter is not None
    ingested = ingest_mail(
        session, storage, settings, raw, MailSource.SAMPLE, sort_with_model=sort_with_model
    )
    session.add(
        AuditEvent(
            actor=user.email,
            user_id=user.id,
            action=SAMPLE_SENT,
            entity_type="mail",
            entity_id=str(ingested.mail_id),
            details={"sample": name},
        )
    )
    session.commit()
    return MailOut.model_validate(_mail_or_404(session, ingested.mail_id))


@router.get(
    "/{mail_id}",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown mail"}},
)
def get_mail(mail_id: uuid.UUID, session: DbSession) -> MailDetailOut:
    """One mail with its plain text, attachments and injection findings."""
    return MailDetailOut.model_validate(_mail_or_404(session, mail_id))
