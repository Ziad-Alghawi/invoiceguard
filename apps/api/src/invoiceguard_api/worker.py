"""The worker (ADR-030): claims jobs from the PostgreSQL queue and runs them, one at a time.

Run it with `invoiceguard-worker`, from the api image, as its own process (a Compose service, a
Kubernetes Deployment); several workers may run at once. On start it recovers what a stopped
process left behind (`recover_unfinished`). In its loop it touches a heartbeat file (liveness),
polls the mailbox when one is configured (ADR-031), adds the day's Skonto reminder job when a mail
server is configured (ADR-038), takes back the jobs of stopped workers, and
runs the next due job; idle, it waits `worker_poll_seconds`.

Each job kind has one handler. Handlers that read an invoice add its follow-up jobs: an
extraction for a PDF that waits for one, then embedding and, for a blocked invoice, the
exception agent. An exception from a handler is a failed attempt (retried with a backoff); work
that ends the invoice in `failed` itself (a parse error, a failed extraction) is a finished job.
"""

import logging
import os
import signal
import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import FrameType
from typing import cast

from prometheus_client import start_http_server
from sqlalchemy import select

from invoiceguard_api import jobs
from invoiceguard_api.agent.service import (
    fail_interrupted,
    investigate_if_blocked,
    run_investigation,
)
from invoiceguard_api.booking.embedding import embed_invoice_lines
from invoiceguard_api.inbox.imap import poll_mailbox
from invoiceguard_api.inbox.sorting import sort_stored_mail
from invoiceguard_api.jobs import ClaimedJob
from invoiceguard_api.logging import configure_logging
from invoiceguard_api.metrics import JOBS_FINISHED, make_registry
from invoiceguard_api.models import Job, JobKind, JobStatus
from invoiceguard_api.payments import today
from invoiceguard_api.processing import (
    Decision,
    RerunRefused,
    StaleDecision,
    extract_invoice,
    process_invoice,
    recover_unfinished,
    rerun_invoice,
    reset_interrupted,
)
from invoiceguard_api.reminders import send_reminders
from invoiceguard_api.services import AppServices, add_follow_ups, build_services
from invoiceguard_api.settings import Settings, get_settings

logger = logging.getLogger(__name__)

# How often a worker looks for jobs whose lease ran out.
REQUEUE_INTERVAL_SECONDS = 30.0


class Deferred(Exception):
    """The job cannot run before `until` (the daily LLM budget); not a failed attempt."""

    def __init__(self, until: datetime) -> None:
        super().__init__(until.isoformat())
        self.until = until


def next_utc_midnight(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


Handler = Callable[[AppServices, ClaimedJob], None]


def _invoice_id(job: ClaimedJob) -> uuid.UUID:
    if job.invoice_id is None:
        raise ValueError(f"Job {job.id} ({job.kind}) has no invoice")
    return job.invoice_id


def _process(services: AppServices, job: ClaimedJob) -> None:
    invoice_id = _invoice_id(job)
    # A failed earlier attempt may have left the invoice `processing` with its lock released.
    reset_interrupted(services.session_factory, [invoice_id])
    process_invoice(
        services.session_factory,
        services.storage,
        services.validator,
        services.extractor,
        invoice_id,
        vies=services.vies,
    )
    add_follow_ups(services, invoice_id)


def _extract(services: AppServices, job: ClaimedJob) -> None:
    invoice_id = _invoice_id(job)
    if services.extractor is None:
        logger.info("Invoice %s not extracted: no model key in this worker", invoice_id)
        return
    if reset_interrupted(services.session_factory, [invoice_id]):
        # A failed attempt stopped in the middle; read the invoice again first.
        process_invoice(
            services.session_factory,
            services.storage,
            services.validator,
            services.extractor,
            invoice_id,
            vies=services.vies,
        )
    outcome = extract_invoice(
        services.session_factory,
        services.storage,
        services.extractor,
        invoice_id,
        vies=services.vies,
    )
    if outcome == "deferred":
        raise Deferred(next_utc_midnight())
    if outcome == "extracted":
        add_follow_ups(services, invoice_id)


def _embed(services: AppServices, job: ClaimedJob) -> None:
    embed_invoice_lines(
        services.session_factory,
        services.embedder,
        services.settings.embedding_model,
        services.settings.llm_daily_budget_usd,
        _invoice_id(job),
    )


def _investigate(services: AppServices, job: ClaimedJob) -> None:
    run_id = job.payload.get("run_id")
    if run_id is None:
        investigate_if_blocked(services.session_factory, services.agent, _invoice_id(job))
        return
    run = uuid.UUID(run_id)
    # An earlier attempt started the run and stopped: its steps are half written.
    if job.attempt > 1 and fail_interrupted(services.session_factory, run):
        logger.info("Agent run %s was interrupted; marked failed", run)
        return
    if services.agent is None:
        fail_interrupted(services.session_factory, run)
        logger.warning("Agent run %s not run: the agent is off in this worker", run)
        return
    run_investigation(services.session_factory, services.agent, run)


def _rerun(services: AppServices, job: ClaimedJob) -> None:
    invoice_id = _invoice_id(job)
    decision = cast(Decision, job.payload["decision"])
    try:
        rerun_invoice(services.processing, invoice_id, decision)
    except (RerunRefused, StaleDecision) as error:
        # The invoice changed since the request (a decision, another run): nothing to do.
        logger.info("Invoice %s not run again: %s", invoice_id, error)
        return
    add_follow_ups(services, invoice_id)


def _sort_mail(services: AppServices, job: ClaimedJob) -> None:
    if job.mail_id is None:
        raise ValueError(f"Job {job.id} ({job.kind}) has no mail")
    if services.mail_sorter is None:
        logger.info("Mail %s not sorted: no model key in this worker", job.mail_id)
        return
    outcome = sort_stored_mail(
        services.session_factory,
        services.mail_sorter,
        services.settings.llm_daily_budget_usd,
        job.mail_id,
    )
    if outcome == "deferred":
        raise Deferred(next_utc_midnight())


def _remind(services: AppServices, job: ClaimedJob) -> None:
    settings = services.settings
    if services.mailer is None:
        logger.info("No reminders sent: no mail server in this worker")
        return
    sent = send_reminders(
        services.session_factory,
        services.mailer,
        today(),
        settings.skonto_reminder_days,
        None if settings.web_url is None else str(settings.web_url),
    )
    logger.info("Sent %d Skonto reminder(s)", sent)


HANDLERS: dict[JobKind, Handler] = {
    JobKind.PROCESS: _process,
    JobKind.EXTRACT: _extract,
    JobKind.EMBED: _embed,
    JobKind.INVESTIGATE: _investigate,
    JobKind.RERUN: _rerun,
    JobKind.SORT_MAIL: _sort_mail,
    JobKind.SKONTO_REMINDER: _remind,
}


def _worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


@dataclass
class Worker:
    services: AppServices
    poll_seconds: float
    handlers: dict[JobKind, Handler] = field(default_factory=lambda: dict(HANDLERS))
    worker_id: str = field(default_factory=_worker_id)
    # time.monotonic() of the next mailbox poll; the first loop polls.
    next_poll: float = 0.0
    # The day whose reminder job this worker has seen to.
    reminders_day: date | None = None

    def run_once(self) -> bool:
        """Claim and run one due job; False when none is due."""
        session_factory, queue = self.services.session_factory, self.services.queue
        job = jobs.claim(session_factory, self.worker_id, queue.lease_seconds)
        if job is None:
            return False
        logger.info("Job %s (%s) attempt %d of %d", job.id, job.kind, job.attempt, job.max_attempts)
        try:
            self.handlers[job.kind](self.services, job)
        except Deferred as deferred:
            jobs.defer(session_factory, job, self.worker_id, deferred.until)
            JOBS_FINISHED.labels(job.kind.value, "deferred").inc()
            logger.info("Job %s deferred until %s", job.id, deferred.until.isoformat())
        except Exception as error:
            logger.exception("Job %s (%s) attempt %d failed", job.id, job.kind, job.attempt)
            status = jobs.fail_attempt(
                session_factory, job, self.worker_id, f"{type(error).__name__}: {error}", queue
            )
            outcome = "failed" if status is JobStatus.FAILED else "retried"
            JOBS_FINISHED.labels(job.kind.value, outcome).inc()
        else:
            jobs.complete(session_factory, job, self.worker_id)
            JOBS_FINISHED.labels(job.kind.value, "done").inc()
        return True

    def recover(self) -> None:
        """What a stopped process left behind; the worker still starts when this fails (for
        example while the database is down) and recovers on its next start."""
        try:
            recover_unfinished(self.services.processing, self.services.settings.job_max_attempts)
        except Exception:
            logger.exception("Could not recover unfinished invoices on startup")

    def poll_inbox(self) -> None:
        """Fetch new mails when the inbox is configured and its interval has passed (ADR-031);
        a failed poll (the mail server away) is logged and tried again next interval."""
        settings = self.services.settings
        if not settings.inbox_enabled or time.monotonic() < self.next_poll:
            return
        self.next_poll = time.monotonic() + settings.imap_poll_seconds
        try:
            poll_mailbox(
                self.services.session_factory,
                self.services.storage,
                settings,
                sort_with_model=self.services.mail_sorter is not None,
            )
        except Exception:
            logger.exception(
                "Polling the mailbox failed; trying again in %ss", settings.imap_poll_seconds
            )

    def schedule_reminders(self) -> None:
        """Add the day's reminder job once (ADR-038). Two workers may both add one: the
        reminders are recorded per invoice and deadline, so nothing is mailed twice."""
        day = today()
        if self.services.mailer is None or self.reminders_day == day:
            return
        payload = {"day": day.isoformat()}
        with self.services.session_factory() as session:
            added = session.scalar(
                select(Job.id).where(Job.kind == JobKind.SKONTO_REMINDER, Job.payload == payload)
            )
            if added is None:
                jobs.enqueue(
                    session,
                    JobKind.SKONTO_REMINDER,
                    self.services.settings.job_max_attempts,
                    payload=payload,
                )
                session.commit()
        self.reminders_day = day

    def run(self, stop: threading.Event, heartbeat: Callable[[], None] | None = None) -> None:
        """Recover, then run jobs until `stop` is set."""
        self.recover()
        next_requeue = 0.0
        while not stop.is_set():
            if heartbeat is not None:
                heartbeat()
            self.poll_inbox()
            try:
                self.schedule_reminders()
                if time.monotonic() >= next_requeue:
                    if requeued := jobs.requeue_expired(self.services.session_factory):
                        logger.warning("Took back %d job(s) whose worker stopped", requeued)
                    next_requeue = time.monotonic() + REQUEUE_INTERVAL_SECONDS
                busy = self.run_once()
            except Exception:
                # The database is away: wait and try again; jobs stay in the queue.
                logger.exception("The worker loop failed; trying again")
                busy = False
            if not busy:
                stop.wait(self.poll_seconds)


@contextmanager
def worker_thread(services: AppServices, poll_seconds: float = 0.01) -> Iterator[Worker]:
    """A worker in a thread of this process, for tests and the eval harness; production runs
    `invoiceguard-worker`."""
    worker = Worker(services, poll_seconds)
    stop = threading.Event()
    thread = threading.Thread(target=worker.run, args=(stop,), name="worker", daemon=True)
    thread.start()
    try:
        yield worker
    finally:
        stop.set()
        thread.join()


def _touch(path: Path) -> Callable[[], None]:
    def heartbeat() -> None:
        path.touch()

    return heartbeat


def main(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    services = build_services(settings)
    if settings.worker_metrics_port is not None:
        validator_url = None if settings.validator_url is None else str(settings.validator_url)
        start_http_server(
            settings.worker_metrics_port,
            registry=make_registry(validator_url, services.session_factory),
        )
    stop = threading.Event()

    def request_stop(signum: int, _: FrameType | None) -> None:
        logger.info("Signal %d: stopping after the current job", signum)
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    worker = Worker(services, settings.worker_poll_seconds)
    logger.info("Worker %s started", worker.worker_id)
    worker.run(stop, _touch(settings.worker_heartbeat_path))
    logger.info("Worker %s stopped", worker.worker_id)
