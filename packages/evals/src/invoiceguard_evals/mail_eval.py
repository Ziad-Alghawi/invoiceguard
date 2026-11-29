"""The P2 mail eval (Gate 2): the mail set through the real inbox code, in a fresh database.

Each mail is delivered to a test mailbox over IMAP (GreenMail, `INVOICEGUARD_EVAL_IMAP_HOST`) and
fetched by `poll_mailbox`, as the worker does; without a mail server it goes straight into
`ingest_mail`, the code IMAP and the demo's sample mails share. Then a worker runs the queue: the
invoices are read and checked (no LLM extraction: PDFs wait in `awaiting_extraction`, which is
in the queue), and the mails the rules cannot place are sorted by the model, replayed from the
recordings.

Measured:
- invoices lost: invoice attachments that did not become (or link to) an invoice with a
  processing job; the target is 0;
- sorting accuracy: the stored type against the truth, rules and model together (>= 95 %);
- receipt to queue: from the delivery to the mailbox to the processing job's creation, as the
  database clock sees both. One poll fetches the whole set at once, so the measured time is the
  pickup work; a mail can also wait up to one poll interval for the poll to start, so the gate
  uses the measured p95 plus the default interval (< 120 s);
- sender signals and the injection scan on the cases built for them.
"""

import imaplib
import logging
import os
import tempfile
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from email import message_from_bytes, policy
from pathlib import Path
from statistics import quantiles
from typing import Any, cast

from invoiceguard_api.checks import KositValidator
from invoiceguard_api.db import make_engine, make_session_factory
from invoiceguard_api.inbox.imap import poll_mailbox
from invoiceguard_api.inbox.ingest import ingest_mail
from invoiceguard_api.inbox.sorting import PURPOSE, MailSorter
from invoiceguard_api.llm import LLMClient, ReasoningEffort
from invoiceguard_api.metrics_rows import count_committed_rows
from invoiceguard_api.models import (
    AttachmentOutcome,
    Check,
    Invoice,
    InvoiceStatus,
    Job,
    JobKind,
    MailAttachment,
    MailMessage,
    MailSource,
    ModelCall,
)
from invoiceguard_api.seed import seed_demo_data
from invoiceguard_api.services import AppServices
from invoiceguard_api.settings import Settings
from invoiceguard_api.storage import FileStorage
from invoiceguard_api.worker import Worker
from pydantic import AnyHttpUrl, PostgresDsn, SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from invoiceguard_evals.decisions import recreate_database
from invoiceguard_evals.mail_set import MailTruth, load_mail_set

logger = logging.getLogger(__name__)

IMAP_HOST_ENV = "INVOICEGUARD_EVAL_IMAP_HOST"
IMAP_PORT_ENV = "INVOICEGUARD_EVAL_IMAP_PORT"
DEFAULT_POLL_SECONDS = cast(float, Settings.model_fields["imap_poll_seconds"].default)
TARGET_SORTING = 0.95
TARGET_RECEIPT_TO_QUEUE_SECONDS = 120.0


@dataclass(frozen=True)
class ImapTarget:
    host: str
    port: int


def imap_target() -> ImapTarget | None:
    host = os.environ.get(IMAP_HOST_ENV)
    return None if not host else ImapTarget(host, int(os.environ.get(IMAP_PORT_ENV, "3143")))


def _message_id(raw: bytes) -> str:
    message = message_from_bytes(raw, policy=policy.default)
    return str(message["Message-ID"])


def _settings(
    url: str, storage: Path, validator_url: str | None, imap: ImapTarget | None
) -> Settings:
    mailbox: dict[str, Any] = {}
    if imap is not None:
        mailbox = {
            "imap_host": imap.host,
            "imap_port": imap.port,
            "imap_security": "none",
            # GreenMail with authentication off: a new login is a new, empty mailbox.
            "imap_user": f"eval-{uuid.uuid4().hex[:12]}@beispielkunde.example",
            "imap_password": SecretStr("unused"),
            "imap_batch_size": 500,
        }
    return Settings(
        env="dev",
        database_url=PostgresDsn(url),
        storage_dir=storage,
        validator_url=None if validator_url is None else AnyHttpUrl(validator_url),
        llm_api_key=None,
        llm_daily_budget_usd=None,
        mail_authserv_id="mx.invoiceguard.example",
        **mailbox,
    )


def _deliver(
    services: AppServices, mails: list[tuple[MailTruth, bytes]], imap: ImapTarget | None
) -> dict[str, datetime]:
    """Put every mail into the inbox; returns the delivery time per Message-ID (database
    clock), the start of receipt to queue."""
    settings, delivered = services.settings, {}
    with services.session_factory() as session:
        if imap is None:
            for _, raw in mails:
                delivered[_message_id(raw)] = session.scalar(text("SELECT clock_timestamp()"))
                ingest_mail(
                    session, services.storage, settings, raw, MailSource.IMAP, sort_with_model=True
                )
                session.commit()
            return delivered
        client = imaplib.IMAP4(imap.host, imap.port)
        client.login(cast(str, settings.imap_user), "unused")
        for _, raw in mails:
            delivered[_message_id(raw)] = session.scalar(text("SELECT clock_timestamp()"))
            status, _ = client.append("INBOX", "", imaplib.Time2Internaldate(time.time()), raw)
            if status != "OK":
                raise RuntimeError(f"IMAP APPEND failed: {status}")
        client.logout()
    poll_mailbox(services.session_factory, services.storage, settings, sort_with_model=True)
    return delivered


def _drain(services: AppServices) -> None:
    worker = Worker(services, poll_seconds=0)
    while worker.run_once():
        pass


def _percentile(values: list[float], q: int) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    return quantiles(values, n=100, method="inclusive")[q - 1]


def _case(session: Session, truth: MailTruth, mail: MailMessage | None) -> dict[str, Any]:
    if mail is None:
        return {
            "name": truth.name,
            "group": truth.group,
            "stored": False,
            "type": None,
            "expected_type": truth.type,
            "type_source": None,
            "invoices": 0,
            "lost": truth.invoice_attachments,
            "lookalike": False,
            "blocked": False,
            "injection_flagged": False,
        }
    attachments = session.scalars(
        select(MailAttachment).where(MailAttachment.mail_id == mail.id)
    ).all()
    invoice_ids = [
        a.invoice_id
        for a in attachments
        if a.outcome in (AttachmentOutcome.INVOICE, AttachmentOutcome.DUPLICATE)
        and a.invoice_id is not None
    ]
    queued = {
        job_invoice
        for job_invoice in session.scalars(
            select(Job.invoice_id).where(
                Job.kind == JobKind.PROCESS, Job.invoice_id.in_(invoice_ids)
            )
        )
    }
    checks = {
        (c.invoice_id, c.type): c
        for c in session.scalars(select(Check).where(Check.invoice_id.in_(invoice_ids)))
    }
    lookalike = any(
        "lookalike" in check.evidence
        for (_, kind), check in checks.items()
        if kind == "sender_domain"
    )
    statuses = list(session.scalars(select(Invoice.status).where(Invoice.id.in_(invoice_ids))))
    return {
        "name": truth.name,
        "group": truth.group,
        "stored": True,
        "type": None if mail.mail_type is None else mail.mail_type.value,
        "expected_type": truth.type,
        "type_source": None if mail.type_source is None else mail.type_source.value,
        "invoices": len(invoice_ids),
        "lost": truth.invoice_attachments - len([i for i in invoice_ids if i in queued]),
        "lookalike": lookalike,
        "blocked": InvoiceStatus.BLOCKED in statuses,
        "injection_flagged": bool(mail.injection_findings),
    }


def evaluate_mails(
    database_url: str,
    client: LLMClient,
    model: str,
    reasoning_effort: ReasoningEffort,
    validator_url: str | None,
    imap: ImapTarget | None = None,
) -> dict[str, Any]:
    """Run the mail set; returns the summary and one entry per mail."""
    mails = load_mail_set()
    url = recreate_database(database_url)
    engine = make_engine(url)
    session_factory = make_session_factory(engine)
    count_committed_rows(session_factory)
    with session_factory() as session:
        seed_demo_data(session)
        session.commit()
    try:
        with tempfile.TemporaryDirectory() as storage:
            settings = _settings(url, Path(storage), validator_url, imap)
            services = AppServices(
                settings=settings,
                session_factory=session_factory,
                storage=FileStorage(settings.storage_dir),
                validator=KositValidator(validator_url, settings.validator_timeout_seconds),
                extractor=None,
                embedder=None,
                agent=None,
                mail_sorter=MailSorter(client, model, reasoning_effort),
            )
            delivered = _deliver(services, mails, imap)
            _drain(services)
            return _summary(session_factory, mails, delivered, imap)
    finally:
        engine.dispose()


def _summary(
    session_factory: Any,
    mails: list[tuple[MailTruth, bytes]],
    delivered: dict[str, datetime],
    imap: ImapTarget | None,
) -> dict[str, Any]:
    with session_factory() as session:
        stored = {m.message_id: m for m in session.scalars(select(MailMessage))}
        cases = [_case(session, truth, stored.get(_message_id(raw))) for truth, raw in mails]
        waits = []
        for message_id, at in delivered.items():
            mail = stored.get(message_id)
            if mail is None:
                continue
            queued = session.scalars(
                select(Job.created_at)
                .join(Invoice, Invoice.id == Job.invoice_id)
                .where(Invoice.mail_id == mail.id, Job.kind == JobKind.PROCESS)
            ).all()
            waits += [(when - at).total_seconds() for when in queued]
        calls, cost = session.execute(
            select(func.count(ModelCall.id), func.coalesce(func.sum(ModelCall.cost_usd), 0)).where(
                ModelCall.purpose == PURPOSE
            )
        ).one()
    correct = [c for c in cases if c["stored"] and c["type"] == c["expected_type"]]
    truths = {truth.name: truth for truth, _ in mails}
    lookalikes = [c for c in cases if truths[c["name"]].lookalike and c["invoices"]]
    blocked = [c for c in cases if truths[c["name"]].blocked]
    injections = [c for c in cases if truths[c["name"]].injection]
    p95 = _percentile(waits, 95)
    summary = {
        "transport": "imap" if imap is not None else "direct",
        "mails": len(cases),
        "invoice_mails": sum(1 for t, _ in mails if t.invoice_attachments),
        "invoices_expected": sum(t.invoice_attachments for t, _ in mails),
        "invoices_lost": sum(max(c["lost"], 0) for c in cases),
        "sorting_accuracy": len(correct) / len(cases),
        "sorted_by_rule": sum(1 for c in cases if c["type_source"] == "rule"),
        "sorted_by_model": sum(1 for c in cases if c["type_source"] == "model"),
        "unsorted": sum(1 for c in cases if c["type"] is None),
        "receipt_to_queue": {
            "invoices": len(waits),
            "p50_seconds": _percentile(waits, 50),
            "p95_seconds": p95,
            "poll_interval_seconds": DEFAULT_POLL_SECONDS,
            "p95_bound_seconds": None if p95 is None else p95 + DEFAULT_POLL_SECONDS,
        },
        "lookalike": {
            "cases": len(lookalikes),
            "detected": sum(c["lookalike"] for c in lookalikes),
        },
        "blocked": {"cases": len(blocked), "blocked": sum(c["blocked"] for c in blocked)},
        "injection": {
            "cases": len(injections),
            "flagged": sum(c["injection_flagged"] for c in injections),
        },
        "model_calls": calls,
        "model_cost_usd": str(Decimal(cost)),
        "wrong_types": [
            {"mail": c["name"], "type": c["type"], "expected": c["expected_type"]}
            for c in cases
            if c not in correct
        ],
    }
    return {"summary": summary, "cases": cases}
