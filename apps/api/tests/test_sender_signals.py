"""Sender signals (P2): SPF, DKIM and DMARC from the receiving server's Authentication-Results,
and lookalike sender domains against the supplier's known domains. A lookalike is a warning and
a security event; it blocks only together with an IBAN problem."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import FIXTURES, drain
from invoiceguard_api.inbox.ingest import ingest_mail
from invoiceguard_api.inbox.signals import (
    authenticated,
    authentication,
    is_same_or_subdomain,
    match_domain,
)
from invoiceguard_api.models import Check, Invoice, InvoiceStatus, MailSource, SecurityEvent
from invoiceguard_api.services import AppServices
from test_inbox import mail

KNOWN = ("demo-it-service.example",)
OURS = "mx.invoiceguard.example"
CLEAN = (FIXTURES / "ubl_xrechnung.xml").read_bytes()
CHANGED_IBAN = (FIXTURES / "ubl_fraud_iban.xml").read_bytes()


# --- Authentication-Results ---------------------------------------------------------------------


def test_the_topmost_header_counts_and_comments_are_ignored() -> None:
    headers = (
        f"{OURS}; spf=fail (sender IP is 203.0.113.9) smtp.mailfrom=x.example; "
        "dkim=pass header.d=x.example; dkim=fail header.d=other.example; dmarc=fail",
        "forged.example; spf=pass; dkim=pass; dmarc=pass",
    )

    result = authentication(headers, None)

    assert result is not None
    assert (result.authserv_id, result.spf, result.dkim, result.dmarc) == (
        OURS,
        "fail",
        "pass",
        "fail",
    )
    assert not authenticated(result)


def test_with_an_authserv_id_only_that_servers_header_counts() -> None:
    forged = "mx.invoiceguard.example.evil; spf=pass; dkim=pass; dmarc=pass"
    ours = f"{OURS.upper()}; spf=pass; dkim=none; dmarc=pass"

    result = authentication((forged, ours), OURS)

    assert result is not None and result.authserv_id == OURS
    assert authenticated(result)
    assert authentication((forged,), OURS) is None
    assert authentication((), None) is None
    assert authentication((";;",), None) is None


def test_without_dmarc_spf_and_dkim_must_both_pass() -> None:
    both = authentication((f"{OURS}; spf=pass; dkim=pass",), None)
    one = authentication((f"{OURS}; spf=pass; dkim=fail",), None)

    assert authenticated(both) and not authenticated(one) and not authenticated(None)


# --- Lookalike domains --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("domain", "reason"),
    [
        ("demo-it-service.example", None),
        ("mail.demo-it-service.example", None),
        ("DEMO-IT-SERVICE.example.", None),
        ("demo-it-servlce.example", "characters"),
        ("dem0-it-service.example", "characters"),
        ("demoitservice.example", "characters"),
        ("demo-it-s\u0435rvice.example", "characters"),
        ("demo-it-service.co", "tld"),
        ("demo-it-servcie.example", "edit_distance"),
        ("demo-it-servicee.example", "edit_distance"),
        ("demo-it-service-billing.example", "words_added"),
    ],
)
def test_lookalikes_of_a_known_domain(domain: str, reason: str | None) -> None:
    match = match_domain(domain, KNOWN)

    assert match is not None and (match.known, match.lookalike) == (KNOWN[0], reason)


@pytest.mark.parametrize(
    "domain",
    ["beispiel-logistik.example", "gmail.example", "it-service.example", "evil-demo.example"],
)
def test_unrelated_domains_are_no_lookalikes(domain: str) -> None:
    assert match_domain(domain, KNOWN) is None


def test_a_subdomain_must_end_at_a_dot() -> None:
    assert is_same_or_subdomain("a.demo-it-service.example", KNOWN[0])
    assert not is_same_or_subdomain("xdemo-it-service.example", KNOWN[0])


# --- The checks on a mailed invoice -------------------------------------------------------------


def results_header(spf: str, dkim: str, dmarc: str) -> str:
    return f"{OURS}; spf={spf} smtp.mailfrom=x; dkim={dkim} header.d=x; dmarc={dmarc}"


def receive(services: AppServices, sender: str, invoice: bytes, auth: str | None) -> uuid.UUID:
    headers: dict[str, str] = {} if auth is None else {"Authentication_Results": auth}
    raw = mail(
        sender=sender, attachments=(("rechnung.xml", invoice, "application/xml"),), **headers
    )
    with services.session_factory() as session:
        ingested = ingest_mail(
            session,
            services.storage,
            services.settings,
            raw,
            MailSource.IMAP,
            sort_with_model=False,
        )
        session.commit()
    drain(services)
    with services.session_factory() as session:
        invoice_id: uuid.UUID = session.scalars(
            select(Invoice.id).where(Invoice.mail_id == ingested.mail_id)
        ).one()
    return invoice_id


def checks(session: Session, invoice_id: uuid.UUID) -> dict[str, tuple[str, dict[str, Any]]]:
    session.expire_all()
    rows = session.scalars(select(Check).where(Check.invoice_id == invoice_id))
    return {row.type: (row.status.value, row.evidence) for row in rows}


def status(session: Session, invoice_id: uuid.UUID) -> InvoiceStatus:
    return session.get_one(Invoice, invoice_id).status


@pytest.mark.usefixtures("seeded")
def test_a_known_authenticated_sender_passes(
    app_services: AppServices, db_session: Session
) -> None:
    invoice_id = receive(
        app_services,
        "Demo IT-Service GmbH <buchhaltung@demo-it-service.example>",
        CLEAN,
        results_header("pass", "pass", "pass"),
    )

    found = checks(db_session, invoice_id)
    assert found["sender_authentication"][0] == "passed"
    assert found["sender_domain"][0] == "passed"
    assert found["sender_domain"][1]["known_domains"] == ["demo-it-service.example"]
    assert status(db_session, invoice_id) is InvoiceStatus.READY


@pytest.mark.usefixtures("seeded")
def test_a_lookalike_with_the_verified_iban_is_a_warning_and_a_security_event(
    app_services: AppServices, db_session: Session
) -> None:
    invoice_id = receive(
        app_services,
        "Demo IT-Service GmbH <buchhaltung@demo-it-servlce.example>",
        CLEAN,
        results_header("pass", "none", "fail"),
    )

    found = checks(db_session, invoice_id)
    assert found["sender_authentication"][0] == "warning"
    assert found["sender_authentication"][1]["dmarc"] == "fail"
    domain_status, evidence = found["sender_domain"]
    assert domain_status == "warning"
    assert (evidence["lookalike"], evidence["imitates"]) == (
        "characters",
        "demo-it-service.example",
    )
    assert status(db_session, invoice_id) is InvoiceStatus.READY
    event = db_session.scalars(
        select(SecurityEvent).where(SecurityEvent.type == "lookalike_sender_domain")
    ).one()
    assert (event.invoice_id, event.details["blocked"]) == (invoice_id, False)


@pytest.mark.usefixtures("seeded")
def test_a_lookalike_with_a_changed_iban_blocks(
    app_services: AppServices, db_session: Session
) -> None:
    invoice_id = receive(
        app_services,
        "Demo IT-Service GmbH <buchhaltung@demo-it-service.co>",
        CHANGED_IBAN,
        None,
    )

    found = checks(db_session, invoice_id)
    assert found["sender_authentication"][0] == "warning"
    assert found["sender_domain"][0] == "failed"
    assert found["sender_domain"][1]["iban_checks"] == ["iban"]
    assert status(db_session, invoice_id) is InvoiceStatus.BLOCKED
    invoice = db_session.get_one(Invoice, invoice_id)
    assert invoice.status_reason is not None and "sender_domain" in invoice.status_reason


@pytest.mark.usefixtures("seeded")
def test_an_unrelated_sender_domain_is_a_warning(
    app_services: AppServices, db_session: Session
) -> None:
    invoice_id = receive(
        app_services,
        "Someone <rechnung@freemail.example>",
        CLEAN,
        results_header("pass", "pass", "pass"),
    )

    found = checks(db_session, invoice_id)
    assert found["sender_domain"][0] == "warning"
    assert "lookalike" not in found["sender_domain"][1]
    assert db_session.scalars(select(SecurityEvent)).all() == []


def test_without_known_domains_the_domain_check_is_skipped(
    app_services: AppServices, db_session: Session
) -> None:
    invoice_id = receive(app_services, "x@demo-it-servlce.example", CLEAN, None)

    assert checks(db_session, invoice_id)["sender_domain"][0] == "skipped"


@pytest.mark.usefixtures("seeded")
def test_an_upload_has_no_sender_checks(app_services: AppServices, db_session: Session) -> None:
    from invoiceguard_api.invoices import receive_file

    with app_services.session_factory() as session:
        received = receive_file(
            session, app_services.storage, app_services.settings, "r.xml", CLEAN, actor="test"
        )
        session.commit()
    drain(app_services)

    assert received.invoice is not None
    found = checks(db_session, received.invoice.id)
    assert "sender_domain" not in found and "sender_authentication" not in found
