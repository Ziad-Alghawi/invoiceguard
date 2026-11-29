"""VIES check (ADR-033): recorded replies, the client against a local stand-in, the cache, the
check, and one invoice through the app. Nothing here calls VIES itself.

The fixtures in tests/fixtures/vies are real replies, recorded on 2026-11-30: three from the
official test service (`check-vat-test-service`: 100 valid, 200 invalid, 600 an error) and one
from `check-vat-number` for a made-up demo VAT ID while Germany's service was down.
"""

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from conftest import poll_until_done, serving
from invoiceguard_api.auth import SESSION_COOKIE
from invoiceguard_api.checks import final_status, vies
from invoiceguard_api.checks.model import CheckContext, Validation, VatIdCheck
from invoiceguard_api.main import create_app
from invoiceguard_api.models import CheckStatus, InvoiceStatus, ViesResult
from invoiceguard_api.parsing import ParsedInvoice, read_invoice_xml
from invoiceguard_api.settings import Settings
from invoiceguard_api.vies import ViesClient, check_vat_id, read_reply

RECORDED = Path(__file__).parent / "fixtures" / "vies"
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
VAT_ID = "DE999000050"


def recorded(name: str) -> bytes:
    return (RECORDED / f"{name}.json").read_bytes()


@dataclass
class Stand:
    body: bytes = b""
    status: int = 200
    requests: list[dict[str, Any]] = field(default_factory=list)


@pytest.fixture
def stand_in() -> Iterator[tuple[str, Stand]]:
    """A VIES stand-in on a free local port that answers with a recorded reply."""
    stand = Stand(recorded("test_valid"))

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            stand.requests.append({"path": self.path, **json.loads(body)})
            self.send_response(stand.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(stand.body)))
            self.end_headers()
            self.wfile.write(stand.body)

        def log_message(self, format: str, *args: object) -> None:
            """Keep the test output quiet."""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/rest-api/", stand
    server.shutdown()
    server.server_close()


# --- Recorded replies ----------------------------------------------------------------------------


def test_recorded_valid_reply() -> None:
    answer = read_reply(recorded("test_valid"), "DE100", NOW)
    assert (answer.outcome, answer.name, answer.address) == (
        "valid",
        "John Doe",
        "123 Main St, Anytown, UK",
    )


def test_recorded_invalid_reply_drops_the_placeholders() -> None:
    answer = read_reply(recorded("test_invalid"), "DE200", NOW)
    assert (answer.outcome, answer.name, answer.address) == ("invalid", None, None)


@pytest.mark.parametrize(
    ("name", "reason"),
    [("test_ms_unavailable", "MS_MAX_CONCURRENT_REQ"), ("live_invalid_demo", "MS_UNAVAILABLE")],
)
def test_recorded_error_replies_are_not_checkable(name: str, reason: str) -> None:
    answer = read_reply(recorded(name), VAT_ID, NOW)
    assert (answer.outcome, answer.reason) == ("not_checkable", reason)


def test_a_reply_that_is_no_json_is_not_checkable() -> None:
    assert read_reply(b"<html>", VAT_ID, NOW).outcome == "not_checkable"


# --- The client ----------------------------------------------------------------------------------


def test_client_posts_country_and_number(stand_in: tuple[str, Stand]) -> None:
    url, stand = stand_in
    answer = ViesClient(url, 2, 7).ask(VAT_ID, NOW)
    assert answer.outcome == "valid"
    assert stand.requests == [
        {"path": "/rest-api/check-vat-number", "countryCode": "DE", "vatNumber": "999000050"}
    ]


def test_client_http_error_is_not_checkable(stand_in: tuple[str, Stand]) -> None:
    url, stand = stand_in
    stand.status, stand.body = 503, b""
    answer = ViesClient(url, 2, 7).ask(VAT_ID, NOW)
    assert (answer.outcome, answer.reason) == ("not_checkable", "VIES answered HTTP 503.")


def test_client_unreachable_is_not_checkable() -> None:
    answer = ViesClient("http://127.0.0.1:9/", 0.5, 7).ask(VAT_ID, NOW)
    assert answer.outcome == "not_checkable"
    assert answer.reason is not None and answer.reason.startswith("VIES is not reachable")


def test_client_does_not_send_what_is_no_vat_id(stand_in: tuple[str, Stand]) -> None:
    url, stand = stand_in
    answer = ViesClient(url, 2, 7).ask("143/123/45678", NOW)
    assert (answer.outcome, answer.reason) == ("not_checkable", "Not a VAT ID format.")
    assert stand.requests == []


# --- The cache -----------------------------------------------------------------------------------


def test_answers_are_cached_and_reused(db_session: Session, stand_in: tuple[str, Stand]) -> None:
    url, stand = stand_in
    client = ViesClient(url, 2, 7)
    first = check_vat_id(db_session, client, "de 999 000 050", NOW)
    db_session.commit()
    again = check_vat_id(db_session, client, VAT_ID, NOW + timedelta(days=6))
    assert (first.vat_id, first.cached, again.outcome, again.cached) == (
        VAT_ID,
        False,
        "valid",
        True,
    )
    assert len(stand.requests) == 1


def test_an_old_answer_is_asked_again_and_replaced(
    db_session: Session, stand_in: tuple[str, Stand]
) -> None:
    url, stand = stand_in
    client = ViesClient(url, 2, 7)
    check_vat_id(db_session, client, VAT_ID, NOW)
    db_session.commit()
    stand.body = recorded("test_invalid")
    later = NOW + timedelta(days=8)
    answer = check_vat_id(db_session, client, VAT_ID, later)
    db_session.commit()
    assert (answer.outcome, answer.cached, len(stand.requests)) == ("invalid", False, 2)
    row = db_session.scalars(select(ViesResult)).one()
    db_session.refresh(row)
    assert (row.valid, row.checked_at) == (False, later)


def test_not_checkable_is_not_cached(db_session: Session, stand_in: tuple[str, Stand]) -> None:
    url, stand = stand_in
    stand.body = recorded("live_invalid_demo")
    check_vat_id(db_session, ViesClient(url, 2, 7), VAT_ID, NOW)
    db_session.commit()
    assert db_session.scalars(select(ViesResult)).all() == []


# --- The check -----------------------------------------------------------------------------------


def _context(invoice: ParsedInvoice, answer: VatIdCheck | None) -> CheckContext:
    return CheckContext(
        invoice=invoice,
        validation=Validation(outcome="not_applicable"),
        supplier=None,
        order=None,
        other_invoices=(),
        vat_id_check=answer,
    )


@pytest.fixture
def invoice(samples: dict[str, bytes]) -> ParsedInvoice:
    return read_invoice_xml(samples["ubl_xrechnung"])


def test_no_vies_no_result(invoice: ParsedInvoice) -> None:
    assert vies.check(_context(invoice, None)) == []


@pytest.mark.parametrize(
    ("outcome", "status"),
    [
        ("valid", CheckStatus.PASSED),
        ("invalid", CheckStatus.WARNING),
        ("not_checkable", CheckStatus.WARNING),
    ],
)
def test_vies_never_blocks(invoice: ParsedInvoice, outcome: Any, status: CheckStatus) -> None:
    answer = VatIdCheck(VAT_ID, outcome, NOW, reason="MS_UNAVAILABLE")
    results = vies.check(_context(invoice, answer))
    assert [(r.type, r.status) for r in results] == [("vat_id_vies", status)]
    assert final_status(results) is InvoiceStatus.READY
    assert results[0].evidence["checked_at"] == NOW.isoformat()


def test_not_checkable_message_names_the_reason(invoice: ParsedInvoice) -> None:
    answer = VatIdCheck(VAT_ID, "not_checkable", NOW, reason="MS_UNAVAILABLE")
    [result] = vies.check(_context(invoice, answer))
    assert result.message == (
        "Not checkable: VIES gave no answer (MS_UNAVAILABLE). Not a reason to block."
    )


# --- Through the app -----------------------------------------------------------------------------


def test_an_upload_with_vies_down_is_ready_with_a_warning(
    settings: Settings,
    engine: Engine,
    session_token: str,
    seeded: None,
    samples: dict[str, bytes],
    stand_in: tuple[str, Stand],
) -> None:
    url, stand = stand_in
    stand.body = recorded("live_invalid_demo")
    configured = settings.model_copy(update={"vies_url": url})
    with serving(create_app(configured)) as client:
        client.cookies.set(SESSION_COOKIE, session_token)
        response = client.post(
            "/invoices", files={"file": ("rechnung.xml", samples["ubl_xrechnung"], "text/xml")}
        )
        detail = poll_until_done(client, response.headers["location"])
    checks = {check["type"]: check for check in detail["checks"]}
    assert detail["status"] == "ready"
    assert checks["vat_id_vies"]["status"] == "warning"
    assert checks["vat_id_vies"]["evidence"]["outcome"] == "not_checkable"
    assert len(stand.requests) == 1
