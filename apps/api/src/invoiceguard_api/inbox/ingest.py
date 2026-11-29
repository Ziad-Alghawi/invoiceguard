"""Storing a received mail (ADR-031): the one code path for IMAP mails and sample mails.

`ingest_mail` stores the raw message under its SHA-256, the mail with its untrusted headers and
text, and one row per attachment. A PDF or XML attachment becomes an invoice through
`receive_file`, the upload path: the same size limit, type check, demo rule and SHA-256
duplicate check, and its processing job in the same transaction. One invoice per attachment,
linked to its mail. The subject and text get the prompt-injection scan; findings are a security
event. The sorting rules run here; a mail they cannot place gets a sorting job. Everything commits
at once, so a mail is stored with all its invoices and jobs or not at all.
"""

import hashlib
import logging
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from invoiceguard_api.archive import archive_file
from invoiceguard_api.inbox.parse import ParsedMail, UnreadableMail, parse_mail
from invoiceguard_api.inbox.signals import authentication
from invoiceguard_api.inbox.sorting import rule_type
from invoiceguard_api.injection import scan_text
from invoiceguard_api.invoices import FileRefused, receive_file
from invoiceguard_api.jobs import enqueue
from invoiceguard_api.models import (
    ArchiveKind,
    ArchiveSource,
    AttachmentOutcome,
    JobKind,
    MailAttachment,
    MailMessage,
    MailSource,
    MailStatus,
    MailTypeSource,
    SecuritySeverity,
)
from invoiceguard_api.security import INJECTION, security_event
from invoiceguard_api.settings import Settings
from invoiceguard_api.storage import FileStorage

logger = logging.getLogger(__name__)

MAIL_ACTOR = "mail"
TOO_MANY_ATTACHMENTS = "More attachments than INVOICEGUARD_MAIL_MAX_ATTACHMENTS; not read."
REFUSAL_OUTCOME = {
    "too_large": AttachmentOutcome.TOO_LARGE,
    "unsupported": AttachmentOutcome.NOT_INVOICE,
    "needs_xml": AttachmentOutcome.REFUSED,
}


@dataclass(frozen=True)
class Ingested:
    mail_id: uuid.UUID
    # False: the same raw message was stored before; nothing was written.
    new: bool


def _find(session: Session, sha256: str) -> uuid.UUID | None:
    return session.scalar(select(MailMessage.id).where(MailMessage.sha256 == sha256))


def _attachment_rows(
    session: Session,
    storage: FileStorage,
    settings: Settings,
    mail: MailMessage,
    parsed: ParsedMail,
) -> list[MailAttachment]:
    rows = []
    for position, attachment in enumerate(parsed.attachments, start=1):
        row = MailAttachment(
            mail_id=mail.id,
            position=position,
            filename=attachment.filename,
            content_type=attachment.content_type,
            size_bytes=len(attachment.content),
            sha256=hashlib.sha256(attachment.content).hexdigest(),
            outcome=AttachmentOutcome.REFUSED,
            detail=TOO_MANY_ATTACHMENTS,
        )
        rows.append(row)
        if position > settings.mail_max_attachments:
            continue
        try:
            received = receive_file(
                session,
                storage,
                settings,
                attachment.filename,
                attachment.content,
                actor=MAIL_ACTOR,
                mail_id=mail.id,
                received_at=mail.received_at,
            )
        except FileRefused as refused:
            row.outcome, row.detail = REFUSAL_OUTCOME[refused.reason], str(refused)
            continue
        if received.invoice is not None:
            row.outcome, row.detail, row.invoice_id = (
                AttachmentOutcome.INVOICE,
                None,
                received.invoice.id,
            )
        else:
            row.outcome, row.invoice_id = AttachmentOutcome.DUPLICATE, received.duplicate_of
            row.detail = "The same file is already an invoice."
    return rows


def ingest_mail(
    session: Session,
    storage: FileStorage,
    settings: Settings,
    raw: bytes,
    source: MailSource,
    *,
    sort_with_model: bool,
    declared_size: int | None = None,
) -> Ingested:
    """Store one mail, turn its invoice attachments into invoices and sort it; the caller
    commits.

    The rules sort it at once; a mail they cannot place gets a sorting job when
    `sort_with_model` (a model is configured), else it stays unsorted. `declared_size` is the
    size the mailbox reports when only the headers were downloaded (`raw` is then the header
    block): such a mail is stored as `too_large`.
    """
    sha256 = hashlib.sha256(raw).hexdigest()
    if (existing := _find(session, sha256)) is not None:
        return Ingested(existing, new=False)
    too_large = declared_size is not None and declared_size > settings.mail_max_bytes
    mail = MailMessage(
        id=uuid.uuid4(),
        source=source,
        sha256=sha256,
        size_bytes=declared_size or len(raw),
        status=MailStatus.TOO_LARGE if too_large else MailStatus.RECEIVED,
        received_at=datetime.now(UTC),
    )
    session.add(mail)
    if not too_large:
        # The mail as it arrived, with every attachment (ADR-032).
        archive_file(
            session,
            ArchiveKind.MAIL,
            ArchiveSource.MAIL,
            f"{mail.id}.eml",
            "message/rfc822",
            raw,
            mail.received_at,
            mail_id=mail.id,
        )
    try:
        parsed = parse_mail(raw, headers_only=too_large)
    except UnreadableMail as error:
        mail.status = MailStatus.UNREADABLE
        mail.storage_path = storage.save(sha256, "eml", raw)
        logger.warning("Mail %s is unreadable: %s", mail.id, error)
        return Ingested(mail.id, new=True)
    mail.message_id, mail.subject, mail.sent_at = parsed.message_id, parsed.subject, parsed.sent_at
    mail.from_address, mail.from_domain = parsed.from_address, parsed.from_domain
    mail.from_name, mail.reply_to = parsed.from_name, parsed.reply_to
    mail.body_text = parsed.text or None
    verdicts = authentication(parsed.authentication_results, settings.mail_authserv_id)
    mail.authentication = None if verdicts is None else verdicts.as_dict()
    if not too_large:
        mail.storage_path = storage.save(sha256, "eml", raw)
    findings = scan_text(f"{parsed.subject or ''}\n{parsed.text}")
    mail.injection_findings = [asdict(finding) for finding in findings]
    if findings:
        session.add(
            security_event(
                INJECTION,
                SecuritySeverity.HIGH,
                mail_id=str(mail.id),
                sources=["mail_text"],
                findings=mail.injection_findings,
            )
        )
    session.flush()
    session.add_all(_attachment_rows(session, storage, settings, mail, parsed))
    if (by_rule := rule_type(parsed)) is not None:
        mail.mail_type, mail.type_source, mail.type_rule = (
            by_rule.type,
            MailTypeSource.RULE,
            by_rule.rule,
        )
    elif sort_with_model and not too_large:
        enqueue(session, JobKind.SORT_MAIL, settings.job_max_attempts, mail_id=mail.id)
    return Ingested(mail.id, new=True)
