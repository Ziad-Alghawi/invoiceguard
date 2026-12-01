"""The Skonto reminder (ADR-038), with a fake mailer: who is mailed, only once per invoice and
deadline, what the mail holds, and the daily job."""

import smtplib
import uuid
from dataclasses import replace
from datetime import date, timedelta
from email.message import EmailMessage

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from conftest import add_user, drain
from invoiceguard_api.db import make_session_factory
from invoiceguard_api.mailer import SmtpMailer
from invoiceguard_api.models import (
    ApprovalRule,
    AuditEvent,
    Deputy,
    FieldSource,
    Invoice,
    InvoiceField,
    InvoiceStatus,
    Job,
    JobKind,
    SkontoReminder,
    SkontoStepRow,
    SourceType,
    User,
    UserRole,
)
from invoiceguard_api.payments import today
from invoiceguard_api.reminders import send_reminders
from invoiceguard_api.services import AppServices
from invoiceguard_api.worker import Worker


class FakeMailer:
    def __init__(self, broken: str | None = None) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.broken = broken

    def send(self, to: str, subject: str, body: str) -> None:
        if to == self.broken:
            raise ConnectionError("mail server away")
        self.sent.append((to, subject, body))


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def paul(engine: Engine, reviewer_password_hash: str) -> User:
    return add_user(
        engine, "paul@example.com", "Paul Wagner", reviewer_password_hash, UserRole.APPROVER
    )


@pytest.fixture
def zoe(engine: Engine, reviewer_password_hash: str) -> User:
    return add_user(
        engine, "zoe@example.com", "Zoe Koch", reviewer_password_hash, UserRole.APPROVER
    )


def approved_invoice(
    session: Session,
    approver: User,
    *ends_in_days: int,
    status: InvoiceStatus = InvoiceStatus.APPROVED,
    number: str = "RE-7",
) -> uuid.UUID:
    invoice = Invoice(
        id=uuid.uuid4(),
        status=status,
        source_type=SourceType.XML,
        original_filename="rechnung.xml",
        sha256=uuid.uuid4().hex * 2,
        size_bytes=1,
        storage_path="x",
    )
    session.add(invoice)
    session.flush()
    terms = {
        "BT-1": number,
        "BT-2": today().isoformat(),
        "BT-3": "380",
        "BT-5": "EUR",
        "BT-27": "Evil Text http://evil.example",
        "BT-115": "1190.00",
        "BT-112": "1190.00",
    }
    session.add_all(
        InvoiceField(invoice_id=invoice.id, code=code, value=value, source=FieldSource.XML)
        for code, value in terms.items()
    )
    session.add_all(
        SkontoStepRow(
            invoice_id=invoice.id,
            until=today() + timedelta(days=days),
            percent=2,
            amount=23.80,
        )
        for days in ends_in_days
    )
    session.add(
        AuditEvent(
            actor=approver.email,
            user_id=approver.id,
            action="invoice.approved",
            entity_type="invoice",
            entity_id=str(invoice.id),
        )
    )
    session.commit()
    return invoice.id


def run(session_factory: sessionmaker[Session], mailer: FakeMailer, day: date | None = None) -> int:
    return send_reminders(session_factory, mailer, day or today(), 3, "https://app.example/")


def test_the_approver_is_mailed_once_per_invoice_and_deadline(
    session_factory: sessionmaker[Session], db_session: Session, paul: User
) -> None:
    invoice_id = approved_invoice(db_session, paul, 3, 10)
    mailer = FakeMailer()

    assert run(session_factory, mailer) == 1
    assert run(session_factory, mailer) == 0
    ((to, subject, body),) = mailer.sent
    assert to == "paul@example.com"
    assert subject == f"Skonto bis {today() + timedelta(days=3):%d.%m.%Y}: 23,80 EUR"
    assert f"https://app.example/invoices/{invoice_id}" in body
    assert "1.190,00 EUR" in body
    # The second deadline comes into the window later: its own mail.
    assert run(session_factory, mailer, today() + timedelta(days=7)) == 1
    assert len(db_session.scalars(select(SkontoReminder)).all()) == 2


def test_only_open_approved_invoices_within_the_window(
    session_factory: sessionmaker[Session], db_session: Session, paul: User
) -> None:
    approved_invoice(db_session, paul, 4)  # too far
    approved_invoice(db_session, paul, -1)  # over
    approved_invoice(db_session, paul, 1, status=InvoiceStatus.READY)

    assert run(session_factory, FakeMailer()) == 0


def test_the_mail_takes_no_free_text_from_the_invoice(
    session_factory: sessionmaker[Session], db_session: Session, paul: User
) -> None:
    approved_invoice(db_session, paul, 1, number="1\nBcc: x@evil.example http://evil.example")
    mailer = FakeMailer()

    run(session_factory, mailer)

    ((_, subject, body),) = mailer.sent
    assert "evil.example" not in subject + body
    assert "Rechnungsnummer: 1_Bcc_ x_evil_example http_//evil_" in body
    assert "Lieferant: nicht in den Stammdaten" in body


def test_the_routed_approver_or_their_deputy_is_mailed(
    session_factory: sessionmaker[Session],
    db_session: Session,
    paul: User,
    zoe: User,
    reviewer: User,
) -> None:
    db_session.add(ApprovalRule(id=uuid.uuid4(), above_amount=100, approver_id=paul.id))
    approved_invoice(db_session, reviewer, 1)
    mailer = FakeMailer()
    run(session_factory, mailer)
    assert [to for to, _, _ in mailer.sent] == ["paul@example.com"]

    db_session.add(Deputy(user_id=paul.id, deputy_id=zoe.id, starts_on=today(), ends_on=today()))
    approved_invoice(db_session, reviewer, 2)
    run(session_factory, mailer)
    assert [to for to, _, _ in mailer.sent][1:] == ["zoe@example.com"]


def test_a_failed_mail_is_tried_again_and_the_others_still_go_out(
    session_factory: sessionmaker[Session], db_session: Session, paul: User, zoe: User
) -> None:
    approved_invoice(db_session, paul, 1)
    approved_invoice(db_session, zoe, 2)

    with pytest.raises(ConnectionError):
        run(session_factory, FakeMailer(broken="paul@example.com"))
    mailer = FakeMailer()
    assert run(session_factory, mailer) == 1
    assert [to for to, _, _ in mailer.sent] == ["paul@example.com"]


def test_the_worker_adds_one_reminder_job_a_day_and_runs_it(
    app_services: AppServices, db_session: Session, paul: User
) -> None:
    approved_invoice(db_session, paul, 1)
    mailer = FakeMailer()
    services = replace(app_services, mailer=mailer)

    Worker(services, poll_seconds=0).schedule_reminders()
    drain(services)
    # Another worker, or the same one after a restart, on the same day.
    Worker(services, poll_seconds=0).schedule_reminders()
    drain(services)

    assert len(mailer.sent) == 1
    jobs = db_session.scalars(select(Job).where(Job.kind == JobKind.SKONTO_REMINDER)).all()
    assert [job.payload for job in jobs] == [{"day": today().isoformat()}]


def test_without_a_mail_server_there_is_no_reminder_job(
    app_services: AppServices, db_session: Session
) -> None:
    Worker(app_services, poll_seconds=0).schedule_reminders()

    assert db_session.scalars(select(Job)).all() == []


def test_the_smtp_mailer_sends_a_plain_automatic_mail(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            calls.append((host, port))

        def __enter__(self) -> "FakeSmtp":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def starttls(self, context: object) -> None:
            calls.append("starttls")

        def login(self, user: str, password: str) -> None:
            calls.append(("login", user))

        def send_message(self, message: EmailMessage) -> None:
            calls.append(message)

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    mailer = SmtpMailer("mail.example", 587, "starttls", "app@example.com", ("app", "pw"), 5)

    mailer.send("paul@example.com", "Skonto", "Bis morgen.")

    assert calls[:3] == [("mail.example", 587), "starttls", ("login", "app")]
    message = calls[3]
    assert isinstance(message, EmailMessage)
    assert (message["To"], message["From"], message["Auto-Submitted"]) == (
        "paul@example.com",
        "app@example.com",
        "auto-generated",
    )
    assert message.get_content().strip() == "Bis morgen."
