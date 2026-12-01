"""Gate 4 end to end: an XRechnung with a Skonto is uploaded and approved, the daily job mails the
approver before the discount ends, and the mail arrives on the test mail server (GreenMail)."""

import email
import email.policy
import imaplib
import os
import uuid
from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import Engine

from conftest import add_user, drain, logged_in, poll_until_done, serving, session_for
from invoiceguard_api.mailer import SmtpMailer
from invoiceguard_api.main import create_app
from invoiceguard_api.models import UserRole
from invoiceguard_api.payments import today
from invoiceguard_api.services import AppServices
from invoiceguard_api.settings import Settings
from invoiceguard_api.worker import Worker

HOST_ENV = "INVOICEGUARD_TEST_IMAP_HOST"
IMAP_PORT_ENV = "INVOICEGUARD_TEST_IMAP_PORT"
# Issued this long ago with ten days of Skonto: three days are left, the reminder's window.
ISSUED_DAYS_AGO = 7


def test_the_reminder_arrives_before_the_skonto_date(
    settings: Settings,
    app_services: AppServices,
    samples: dict[str, bytes],
    engine: Engine,
    reviewer_password_hash: str,
    seeded: None,
) -> None:
    host = os.environ.get(HOST_ENV)
    if not host:
        pytest.skip(f"{HOST_ENV} is not set (GreenMail, see infra/docker-compose.yml)")
    # A new address is a new, empty mailbox.
    address = f"skonto-{uuid.uuid4().hex[:12]}@beispielkunde.example"
    approver = add_user(engine, address, "Paul Wagner", reviewer_password_hash, UserRole.APPROVER)
    issued = today() - timedelta(days=ISSUED_DAYS_AGO)
    deadline = issued + timedelta(days=10)
    xml = (
        samples["ubl_xrechnung"]
        .decode()
        .replace("<cbc:IssueDate>2026-11-05", f"<cbc:IssueDate>{issued.isoformat()}")
        .replace("ohne Abzug.", "ohne Abzug.\n#SKONTO#TAGE=10#PROZENT=2.00#\n")
    )
    assert "#SKONTO#" in xml and issued.isoformat() in xml

    token = session_for(engine, approver)
    # The app's own worker has no mail server and must not claim the reminder job, so the app
    # is stopped before that job is added.
    with serving(create_app(settings)) as app:
        client = logged_in(app, token)
        upload = client.post("/invoices", files={"file": ("skonto.xml", xml.encode(), "text/xml")})
        invoice = poll_until_done(client, upload.headers["location"])
        response = client.post(f"/invoices/{invoice['id']}/approve", json={})
        assert response.status_code == 200, response.text

    mailer = SmtpMailer(
        host,
        int(os.environ.get("INVOICEGUARD_TEST_SMTP_PORT", "3025")),
        "none",
        "invoiceguard@beispielkunde.example",
        None,
        10,
    )
    services = replace(app_services, mailer=mailer)
    Worker(services, poll_seconds=0).schedule_reminders()
    drain(services)

    with imaplib.IMAP4(host, int(os.environ.get(IMAP_PORT_ENV, "3143"))) as mailbox:
        mailbox.login(address, "unused")
        mailbox.select("INBOX")
        _, found = mailbox.search(None, "ALL")
        [number] = found[0].split()
        _, parts = mailbox.fetch(number, "(RFC822)")
    assert isinstance(parts[0], tuple)
    message = email.message_from_bytes(parts[0][1], policy=email.policy.default)

    assert str(message["Subject"]).startswith(f"Skonto bis {deadline:%d.%m.%Y}: ")
    assert f"Skonto: 102,74 EUR bei Zahlung bis {deadline:%d.%m.%Y}" in message.get_content()
    assert (deadline - today()).days == 3
