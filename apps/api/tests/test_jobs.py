"""The PostgreSQL job queue and the worker (ADR-030): claims, retries with backoff, the attempt
limit, leases, deferral, two workers at once, "run again" and the approvers' jobs list."""

import threading
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from conftest import (
    PROCESSING_TIMEOUT_SECONDS,
    FinishedInvoice,
    poll_until_done,
    serving,
    wait_for_jobs,
)
from fakes import FakeLLMClient, reply_text
from invoiceguard_api import jobs
from invoiceguard_api.auth import SESSION_COOKIE
from invoiceguard_api.jobs import ClaimedJob, QueueSettings, enqueue
from invoiceguard_api.main import create_app
from invoiceguard_api.models import (
    AuditEvent,
    Check,
    CheckStatus,
    Invoice,
    InvoiceStatus,
    Job,
    JobKind,
    JobStatus,
    ModelCall,
    ModelCallStatus,
    SecurityEvent,
    SourceType,
)
from invoiceguard_api.services import AppServices
from invoiceguard_api.settings import Settings
from invoiceguard_api.worker import Deferred, Worker, next_utc_midnight

QUEUE = QueueSettings(max_attempts=3, backoff_seconds=30, lease_seconds=60)


def add_job(session: Session, kind: JobKind = JobKind.EMBED, max_attempts: int = 3) -> int:
    session.add(Job(kind=kind, payload={}, attempts=0, max_attempts=max_attempts))
    session.commit()
    job_id: int = session.scalar(select(func.max(Job.id)))  # type: ignore[assignment]
    return job_id


def job_row(session: Session, job_id: int) -> Job:
    session.expire_all()
    return session.get_one(Job, job_id)


def make_due(session: Session, job_id: int) -> None:
    """Skip the backoff, as if its time had come."""
    session.execute(update(Job).where(Job.id == job_id).values(run_after=func.now()))
    session.commit()


def worker_with(services: AppServices, handler: Any) -> Worker:
    return Worker(services, 0, handlers={kind: handler for kind in JobKind})


def test_a_failing_job_retries_with_backoff_and_then_shows_as_failed(
    app_services: AppServices, db_session: Session
) -> None:
    """Gate 2: a failing job is queued again after 30 s, then 60 s, and after its third attempt
    it is `failed` with the error, in the list approvers see."""
    job_id = add_job(db_session)
    attempts: list[int] = []

    def broken(_: AppServices, job: ClaimedJob) -> None:
        attempts.append(job.attempt)
        raise RuntimeError("validator exploded")

    worker = worker_with(replace(app_services), broken)
    waits = []
    for _ in range(3):
        before = datetime.now(UTC)
        assert worker.run_once()
        row = job_row(db_session, job_id)
        waits.append(round((row.run_after - before).total_seconds() / 10) * 10)
        if row.status is JobStatus.QUEUED:
            assert not worker.run_once(), "not due before its backoff"
            make_due(db_session, job_id)

    row = job_row(db_session, job_id)
    assert attempts == [1, 2, 3]
    assert waits[:2] == [30, 60]
    assert (row.status, row.attempts) == (JobStatus.FAILED, 3)
    assert row.last_error == "RuntimeError: validator exploded"
    assert row.finished_at is not None and row.locked_until is None
    assert not worker.run_once()


def test_a_job_that_succeeds_on_its_second_attempt_is_done(
    app_services: AppServices, db_session: Session
) -> None:
    job_id = add_job(db_session)

    def flaky(_: AppServices, job: ClaimedJob) -> None:
        if job.attempt == 1:
            raise ConnectionError("database away")

    worker = worker_with(app_services, flaky)
    assert worker.run_once()
    make_due(db_session, job_id)
    assert worker.run_once()

    row = job_row(db_session, job_id)
    assert (row.status, row.attempts, row.last_error) == (
        JobStatus.DONE,
        2,
        "ConnectionError: database away",
    )


def test_two_workers_never_take_the_same_job(
    app_services: AppServices, db_session: Session
) -> None:
    """SELECT ... FOR UPDATE SKIP LOCKED: every job is claimed exactly once, and neither worker
    waits for the other's locked row."""
    ids = {add_job(db_session) for _ in range(40)}
    claimed: dict[str, list[int]] = {"a": [], "b": []}
    start = threading.Barrier(2)

    def take(name: str) -> None:
        start.wait(timeout=5)
        while (job := jobs.claim(app_services.session_factory, name, 60)) is not None:
            claimed[name].append(job.id)

    threads = [threading.Thread(target=take, args=(name,)) for name in claimed]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    taken = claimed["a"] + claimed["b"]
    assert sorted(taken) == sorted(ids)
    assert len(set(taken)) == len(taken)
    assert claimed["a"] and claimed["b"], "both workers took jobs"
    statuses = db_session.scalars(select(Job.status).distinct())
    assert set(statuses) == {JobStatus.RUNNING}


def test_a_job_whose_worker_stopped_is_taken_back(
    app_services: AppServices, db_session: Session
) -> None:
    last = add_job(db_session, max_attempts=1)
    retried = add_job(db_session)
    for _ in (last, retried):
        assert jobs.claim(app_services.session_factory, "stopped-worker", 60) is not None
    db_session.execute(update(Job).values(locked_until=datetime.now(UTC) - timedelta(seconds=1)))
    db_session.commit()

    assert jobs.requeue_expired(app_services.session_factory) == 2

    assert job_row(db_session, last).status is JobStatus.FAILED
    row = job_row(db_session, retried)
    assert (row.status, row.attempts) == (JobStatus.QUEUED, 1)
    assert row.last_error == jobs.INTERRUPTED_ERROR
    # The stopped worker can no longer finish it: the outcome is not its to write.
    stale = ClaimedJob(retried, JobKind.EMBED, None, None, {}, 1, 3)
    jobs.complete(app_services.session_factory, stale, "stopped-worker")
    assert job_row(db_session, retried).status is JobStatus.QUEUED


def test_a_deferred_job_waits_without_using_an_attempt(
    app_services: AppServices, db_session: Session
) -> None:
    job_id = add_job(db_session)
    midnight = next_utc_midnight()

    def over_budget(_: AppServices, __: ClaimedJob) -> None:
        raise Deferred(midnight)

    assert worker_with(app_services, over_budget).run_once()

    row = job_row(db_session, job_id)
    assert (row.status, row.attempts, row.run_after) == (JobStatus.QUEUED, 0, midnight)


def test_next_utc_midnight() -> None:
    evening = datetime(2026, 11, 28, 23, 59, tzinfo=UTC)
    assert next_utc_midnight(evening) == datetime(2026, 11, 29, tzinfo=UTC)


def test_one_open_job_per_kind_and_invoice(
    app_services: AppServices, db_session: Session, engine: Engine
) -> None:
    invoice = Invoice(
        source_type=SourceType.XML,
        original_filename="x.xml",
        sha256="a" * 64,
        size_bytes=1,
        storage_path="x",
    )
    db_session.add(invoice)
    db_session.commit()

    added = [enqueue(db_session, JobKind.PROCESS, 3, invoice_id=invoice.id) for _ in range(2)]
    added.append(enqueue(db_session, JobKind.EMBED, 3, invoice_id=invoice.id))
    db_session.commit()

    assert added == [True, False, True]
    db_session.execute(update(Job).values(status=JobStatus.DONE))
    db_session.commit()
    # A finished job does not count: the next one can be added.
    assert enqueue(db_session, JobKind.PROCESS, 3, invoice_id=invoice.id)


def test_an_upload_and_its_processing_job_commit_together(
    client: TestClient, finished: FinishedInvoice, samples: dict[str, bytes], engine: Engine
) -> None:
    response = client.post(
        "/invoices", files={"file": ("r.xml", samples["ubl_xrechnung"], "application/xml")}
    )
    finished(response.headers["location"])
    wait_for_jobs(engine)

    with Session(engine) as session:
        rows = session.execute(select(Job.kind, Job.status, Job.attempts)).all()
    assert rows == [(JobKind.PROCESS, JobStatus.DONE, 1)]


# --- Run again ----------------------------------------------------------------------------------


@pytest.fixture
def ready_without_kosit(
    client: TestClient, finished: FinishedInvoice, samples: dict[str, bytes], engine: Engine
) -> str:
    """The tests run without a validator, so the KoSIT check is skipped: eligible to run again."""
    response = client.post(
        "/invoices", files={"file": ("r.xml", samples["ubl_xrechnung"], "application/xml")}
    )
    detail = finished(response.headers["location"])
    wait_for_jobs(engine)
    kosit = next(check for check in detail["checks"] if check["type"] == "kosit")
    assert kosit["status"] == CheckStatus.SKIPPED.value
    invoice_id: str = detail["id"]
    return invoice_id


def test_an_approver_runs_an_invoice_again(
    approver_client: TestClient,
    ready_without_kosit: str,
    finished: FinishedInvoice,
    engine: Engine,
) -> None:
    response = approver_client.post(f"/invoices/{ready_without_kosit}/rerun")

    assert response.status_code == 202, response.text
    wait_for_jobs(engine)
    detail = finished(f"/invoices/{ready_without_kosit}")
    assert detail["status"] == "ready"
    with Session(engine) as session:
        actions = session.scalars(
            select(AuditEvent.action)
            .where(AuditEvent.entity_id == ready_without_kosit)
            .order_by(AuditEvent.id)
        ).all()
        kinds = session.scalars(select(Job.kind).order_by(Job.id)).all()
    rerun = actions.index("invoice.rerun_requested")
    # The worker's decision, then read and checks again: processing, then ready.
    assert actions[rerun:] == [
        "invoice.rerun_requested",
        "invoice.rerun",
        "invoice.status_changed",
    ]
    assert kinds == [JobKind.PROCESS, JobKind.RERUN]


def test_a_reviewer_may_not_run_an_invoice_again(
    client: TestClient, ready_without_kosit: str, engine: Engine
) -> None:
    response = client.post(f"/invoices/{ready_without_kosit}/rerun")

    assert response.status_code == 403
    with Session(engine) as session:
        assert session.scalar(select(func.count(SecurityEvent.id))) == 1
        assert session.scalar(select(func.count(Job.id)).where(Job.kind == JobKind.RERUN)) == 0


def test_only_a_skipped_kosit_check_or_a_failed_invoice_runs_again(
    approver_client: TestClient, ready_without_kosit: str, engine: Engine
) -> None:
    with Session(engine) as session:
        session.execute(
            update(Check)
            .where(Check.invoice_id == uuid.UUID(ready_without_kosit), Check.type == "kosit")
            .values(status=CheckStatus.PASSED)
        )
        session.commit()

    refused = approver_client.post(f"/invoices/{ready_without_kosit}/rerun")
    assert refused.status_code == 409
    assert "KoSIT check was skipped" in refused.json()["detail"]

    with Session(engine) as session:
        session.execute(
            update(Invoice)
            .where(Invoice.id == uuid.UUID(ready_without_kosit))
            .values(status=InvoiceStatus.FAILED)
        )
        session.commit()
    assert approver_client.post(f"/invoices/{ready_without_kosit}/rerun").status_code == 202


def test_a_second_request_while_queued_is_refused(
    approver_client: TestClient, ready_without_kosit: str, engine: Engine
) -> None:
    # The worker thread may take a queued job at once; an open job that stays running holds
    # the place instead.
    with Session(engine) as session:
        session.add(
            Job(
                kind=JobKind.RERUN,
                status=JobStatus.RUNNING,
                invoice_id=uuid.UUID(ready_without_kosit),
                payload={},
                attempts=1,
                max_attempts=3,
                locked_until=datetime.now(UTC) + timedelta(minutes=5),
            )
        )
        session.commit()

    response = approver_client.post(f"/invoices/{ready_without_kosit}/rerun")

    assert response.status_code == 409
    assert response.json()["detail"] == "The invoice is already queued to run again."


# --- The approvers' jobs list -------------------------------------------------------------------


def test_approvers_list_failed_jobs_and_queue_one_again(
    approver_client: TestClient, client: TestClient, db_session: Session
) -> None:
    job_id = add_job(db_session, max_attempts=1)
    db_session.execute(
        update(Job)
        .where(Job.id == job_id)
        .values(status=JobStatus.FAILED, attempts=1, last_error="RuntimeError: boom")
    )
    db_session.commit()

    assert client.get("/jobs").status_code == 403
    listed = approver_client.get("/jobs")
    assert listed.status_code == 200
    assert listed.headers["X-Total-Count"] == "1"
    (job,) = listed.json()
    assert (job["id"], job["kind"], job["last_error"]) == (job_id, "embed", "RuntimeError: boom")

    retried = approver_client.post(f"/jobs/{job_id}/retry")
    assert retried.status_code == 202, retried.text
    assert (retried.json()["status"], retried.json()["attempts"]) in {
        ("queued", 0),
        ("running", 1),
        ("done", 1),
    }
    assert approver_client.post(f"/jobs/{job_id}/retry").status_code in {409, 202}
    assert approver_client.post("/jobs/999999/retry").status_code == 404
    actions = db_session.scalars(select(AuditEvent.action)).all()
    assert "job.retried" in actions


def test_a_worker_runs_every_due_job_once(app_services: AppServices, db_session: Session) -> None:
    for _ in range(3):
        add_job(db_session)

    services = replace(app_services)
    worker = worker_with(services, lambda *_: None)
    ran = 0
    while worker.run_once():
        ran += 1

    assert ran == 3
    assert set(db_session.scalars(select(Job.status))) == {JobStatus.DONE}


def test_an_extraction_over_the_daily_budget_waits_for_midnight(
    settings: Settings, session_token: str, samples: dict[str, bytes], engine: Engine
) -> None:
    """The extraction job is deferred, not failed: it keeps its attempts and waits until the
    next midnight UTC, when the budget starts again."""
    with Session(engine) as session:
        session.add(
            ModelCall(
                purpose="extraction", model="m", status=ModelCallStatus.OK, cost_usd=1, latency_ms=1
            )
        )
        session.commit()
    capped = settings.model_copy(update={"llm_daily_budget_usd": Decimal("0.5")})
    with serving(create_app(capped, llm_client=FakeLLMClient(reply_text()))) as client:
        client.cookies.set(SESSION_COOKIE, session_token)
        response = client.post(
            "/invoices", files={"file": ("scan.pdf", samples["text_pdf"], "application/pdf")}
        )
        detail = poll_until_done(client, response.headers["location"])
        wait_for_jobs_due(engine)

    assert detail["status"] == "awaiting_extraction"
    with Session(engine) as session:
        job = session.scalars(select(Job).where(Job.kind == JobKind.EXTRACT)).one()
    assert (job.status, job.attempts, job.run_after) == (
        JobStatus.QUEUED,
        0,
        next_utc_midnight(),
    )


def wait_for_jobs_due(engine: Engine) -> None:
    """Wait until no job is running or due now (a deferred job waits for later)."""
    deadline = time.monotonic() + PROCESSING_TIMEOUT_SECONDS
    while True:
        with Session(engine) as session:
            busy = session.scalar(
                select(func.count(Job.id)).where(
                    (Job.status == JobStatus.RUNNING)
                    | ((Job.status == JobStatus.QUEUED) & (Job.run_after <= func.now()))
                )
            )
        if not busy:
            return
        assert time.monotonic() < deadline, "jobs still running"
        time.sleep(0.02)


def test_a_queued_job_can_take_a_new_payload(db_session: Session) -> None:
    invoice = Invoice(
        source_type=SourceType.XML,
        original_filename="x.xml",
        sha256="b" * 64,
        size_bytes=1,
        storage_path="x",
    )
    db_session.add(invoice)
    db_session.commit()
    enqueue(db_session, JobKind.INVESTIGATE, 3, invoice_id=invoice.id)
    db_session.commit()

    assert jobs.set_queued_payload(db_session, JobKind.INVESTIGATE, invoice.id, {"run_id": "r"})
    db_session.execute(update(Job).values(status=JobStatus.RUNNING))
    assert not jobs.set_queued_payload(db_session, JobKind.INVESTIGATE, invoice.id, {})
    db_session.commit()
    assert db_session.scalar(select(Job.payload)) == {"run_id": "r"}
