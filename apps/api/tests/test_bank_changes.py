"""The bank change workflow (P3c, ADR-035): a new IBAN of a known supplier is never saved
silently, blocks payment until a second person confirms it after a call-back, and stays blocked
when rejected."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from conftest import FinishedInvoice, add_user, logged_in, poll_until_done, session_for
from invoiceguard_api import processing
from invoiceguard_api.models import (
    AuditEvent,
    BankChangeRequest,
    SecurityEvent,
    Supplier,
    SupplierBankAccount,
    User,
    UserRole,
)

pytestmark = pytest.mark.usefixtures("seeded")

NEW_IBAN = "DE58876543210000000099"  # pragma: allowlist secret
KNOWN_IBAN = "DE60123456780000000003"  # pragma: allowlist secret
MASTER_PHONE = "+49 30 23125 103"
CALL = {"contact_name": "Frau Schulz, Buchhaltung", "note": "Account confirmed on the phone."}


def _upload(client: TestClient, finished: FinishedInvoice, content: bytes) -> dict[str, Any]:
    response = client.post("/invoices", files={"file": ("neue-iban.xml", content, "text/xml")})
    assert response.status_code == 202, response.text
    return finished(response.headers["location"])


@pytest.fixture
def uploaded(
    client: TestClient, finished: FinishedInvoice, samples: dict[str, bytes]
) -> dict[str, Any]:
    """The changed-IBAN invoice, uploaded by the reviewer, who is so the requester."""
    return _upload(client, finished, samples["ubl_fraud_iban"])


@pytest.fixture
def second_approver_client(
    client: TestClient, engine: Engine, reviewer_password_hash: str
) -> TestClient:
    other = add_user(
        engine, "zoe.koch@example.com", "Zoe Koch", reviewer_password_hash, UserRole.APPROVER
    )
    return logged_in(client, session_for(engine, other))


def _url(invoice: dict[str, Any], action: str) -> str:
    return f"/invoices/{invoice['id']}/bank-changes/{invoice['bank_changes'][0]['id']}/{action}"


def _accounts(db_session: Session) -> set[str]:
    db_session.expire_all()
    return set(
        db_session.scalars(
            select(SupplierBankAccount.iban)
            .join(Supplier)
            .where(Supplier.vat_id == "DE999000033", SupplierBankAccount.verified)
        )
    )


def _events(db_session: Session) -> list[str]:
    db_session.expire_all()
    return list(
        db_session.scalars(
            select(SecurityEvent.type)
            .where(SecurityEvent.type != "forbidden")
            .order_by(SecurityEvent.id)
        )
    )


def _audit(db_session: Session, invoice_id: str) -> list[AuditEvent]:
    db_session.expire_all()
    return list(
        db_session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity_id == invoice_id,
                AuditEvent.action.like("invoice.bank_change%"),
            )
            .order_by(AuditEvent.id)
        )
    )


def _detail(client: TestClient, invoice: dict[str, Any]) -> dict[str, Any]:
    detail: dict[str, Any] = client.get(f"/invoices/{invoice['id']}").json()
    return detail


def _rerun(client: TestClient, url: str) -> dict[str, Any]:
    """The invoice once the queued rerun has turned it ready."""
    return poll_until_done(client, url, frozenset({"blocked", "processing", "received"}))


def test_a_new_iban_opens_a_request_and_saves_nothing(
    client: TestClient, uploaded: dict[str, Any], db_session: Session, reviewer: User
) -> None:
    [change] = uploaded["bank_changes"]

    assert uploaded["status"] == "blocked"
    assert (change["status"], change["iban"], change["phone"]) == ("open", NEW_IBAN, MASTER_PHONE)
    assert change["requested_by"] == reviewer.email
    assert _accounts(db_session) == {KNOWN_IBAN}
    assert [e.action for e in _audit(db_session, uploaded["id"])] == [
        "invoice.bank_change_requested"
    ]
    assert client.get("/invoices").json()[0]["bank_change_open"] is True
    supplier_id = change["supplier_id"]
    supplier = client.get(f"/suppliers/{supplier_id}").json()
    assert [r["iban"] for r in supplier["bank_changes"]] == [NEW_IBAN]


def test_an_open_request_blocks_approval_and_override(
    client: TestClient, uploaded: dict[str, Any]
) -> None:
    for path, body in (("approve", {}), ("override", {"reason": "The supplier moved banks."})):
        response = client.post(f"/invoices/{uploaded['id']}/{path}", json=body)

        assert response.status_code == 409, path
        assert "bank" in response.json()["detail"]
    assert _detail(client, uploaded)["status"] == "blocked"


def test_decide_refuses_the_override_even_without_the_endpoint(
    client: TestClient, uploaded: dict[str, Any], reviewer: User
) -> None:
    decision: processing.Decision = {
        "action": "request_override",
        "user_id": str(reviewer.id),
        "actor": reviewer.email,
        "status_before": "blocked",
        "reason": "The supplier moved banks.",
    }
    services = client.app.state.services  # type: ignore[attr-defined]

    with pytest.raises(processing.PaymentBlocked):
        processing.apply_decision(services.processing, uuid.UUID(uploaded["id"]), decision)

    assert _detail(client, uploaded)["status"] == "blocked"


def test_the_requester_cannot_confirm_their_own_request(
    approver_client: TestClient,
    finished: FinishedInvoice,
    samples: dict[str, bytes],
    db_session: Session,
) -> None:
    response = approver_client.post(
        "/invoices", files={"file": ("neue-iban.xml", samples["ubl_fraud_iban"], "text/xml")}
    )
    invoice = finished(response.headers["location"])

    response = approver_client.post(_url(invoice, "confirm"), json=CALL)

    assert response.status_code == 403
    assert "four eyes" in response.json()["detail"]
    assert _events(db_session) == ["self_approval_attempt"]
    assert _accounts(db_session) == {KNOWN_IBAN}


def test_a_reviewer_can_neither_confirm_nor_reject(
    client: TestClient, uploaded: dict[str, Any], db_session: Session
) -> None:
    assert client.post(_url(uploaded, "confirm"), json=CALL).status_code == 403
    assert client.post(_url(uploaded, "reject"), json={"reason": "no"}).status_code == 403
    assert _accounts(db_session) == {KNOWN_IBAN}


def test_a_confirmed_request_saves_the_iban_and_runs_the_checks_again(
    client: TestClient,
    approver_client: TestClient,
    uploaded: dict[str, Any],
    finished: FinishedInvoice,
    db_session: Session,
    approver: User,
) -> None:
    response = approver_client.post(_url(uploaded, "confirm"), json=CALL)

    assert response.status_code == 200, response.text
    [change] = response.json()
    assert change["status"] == "confirmed"
    assert change["decided_by"] == approver.email
    assert (change["contact_name"], change["called_phone"]) == (CALL["contact_name"], MASTER_PHONE)
    assert _accounts(db_session) == {KNOWN_IBAN, NEW_IBAN}
    audit = _audit(db_session, uploaded["id"])[-1]
    assert (audit.action, audit.reason) == ("invoice.bank_change_confirmed", CALL["note"])
    assert audit.details["called_phone"] == MASTER_PHONE
    assert _events(db_session) == ["bank_change_confirmed"]

    # Blocked until the worker has run the checks again, then ready and payable.
    url = f"/invoices/{uploaded['id']}"
    rerun = _rerun(client, url)
    assert [c["status"] for c in rerun["checks"] if c["type"] == "iban"] == ["passed"]
    assert client.post(f"{url}/approve", json={}).status_code == 200


def test_a_rejected_request_keeps_the_block(
    client: TestClient,
    approver_client: TestClient,
    uploaded: dict[str, Any],
    db_session: Session,
) -> None:
    response = approver_client.post(
        _url(uploaded, "reject"), json={"reason": "The supplier knows nothing about it."}
    )

    assert response.status_code == 200, response.text
    assert response.json()[0]["status"] == "rejected"
    assert _accounts(db_session) == {KNOWN_IBAN}
    assert _audit(db_session, uploaded["id"])[-1].action == "invoice.bank_change_rejected"
    assert _events(db_session) == ["bank_change_rejected"]
    override = client.post(f"/invoices/{uploaded['id']}/override", json={"reason": "still pay"})
    assert override.status_code == 409
    assert "rejected" in override.json()["detail"]
    assert approver_client.post(_url(uploaded, "confirm"), json=CALL).status_code == 409
    assert _detail(client, uploaded)["status"] == "blocked"


def test_a_reopened_invoice_keeps_its_rejected_request(
    client: TestClient,
    approver_client: TestClient,
    uploaded: dict[str, Any],
    finished: FinishedInvoice,
) -> None:
    url = f"/invoices/{uploaded['id']}"
    approver_client.post(_url(uploaded, "reject"), json={"reason": "Not theirs."})
    assert client.post(f"{url}/reject", json={"reason": "Fraud."}).status_code == 200
    assert client.get("/invoices").json()[0]["bank_change_open"] is False

    assert client.post(f"{url}/reopen", json={"reason": "Look again."}).status_code == 200
    again = finished(url)

    assert [c["status"] for c in again["bank_changes"]] == ["rejected"]
    assert client.post(f"{url}/override", json={"reason": "pay"}).status_code == 409


def test_without_an_uploader_one_user_requests_and_another_confirms(
    approver_client: TestClient,
    second_approver_client: TestClient,
    uploaded: dict[str, Any],
    db_session: Session,
) -> None:
    # As for a mailed or demo invoice: nobody uploaded it.
    db_session.execute(update(BankChangeRequest).values(requested_by=None))
    db_session.commit()

    unrequested = second_approver_client.post(_url(uploaded, "confirm"), json=CALL)
    assert unrequested.status_code == 409
    assert approver_client.post(_url(uploaded, "submit")).status_code == 200
    assert second_approver_client.post(_url(uploaded, "submit")).status_code == 409
    assert approver_client.post(_url(uploaded, "confirm"), json=CALL).status_code == 403
    assert second_approver_client.post(_url(uploaded, "confirm"), json=CALL).status_code == 200


def test_the_phone_number_comes_from_the_master_data_as_it_was(
    approver_client: TestClient, uploaded: dict[str, Any], db_session: Session
) -> None:
    db_session.execute(update(Supplier).values(phone="+49 1512 0000000"))
    db_session.commit()

    with_phone = approver_client.post(
        _url(uploaded, "confirm"), json={**CALL, "phone": "+49 1512 0000000"}
    )
    assert with_phone.status_code == 422

    [change] = approver_client.post(_url(uploaded, "confirm"), json=CALL).json()
    assert change["called_phone"] == MASTER_PHONE


def test_without_a_master_data_number_nothing_is_confirmed(
    client: TestClient,
    approver_client: TestClient,
    finished: FinishedInvoice,
    samples: dict[str, bytes],
    db_session: Session,
) -> None:
    db_session.execute(update(Supplier).values(phone=None))
    db_session.commit()
    invoice = _upload(client, finished, samples["ubl_fraud_iban"])

    response = approver_client.post(_url(invoice, "confirm"), json=CALL)

    assert response.status_code == 409
    assert "phone number" in response.json()["detail"]
    assert _accounts(db_session) == {KNOWN_IBAN}


def test_confirming_settles_other_invoices_with_the_same_new_iban(
    client: TestClient,
    approver_client: TestClient,
    uploaded: dict[str, Any],
    finished: FinishedInvoice,
    samples: dict[str, bytes],
) -> None:
    second = _upload(
        client,
        finished,
        samples["ubl_fraud_iban"].replace(b"2026-IT-0816", b"2026-IT-0899"),
    )

    assert approver_client.post(_url(uploaded, "confirm"), json=CALL).status_code == 200

    rerun = _rerun(client, f"/invoices/{second['id']}")
    assert [c["status"] for c in rerun["bank_changes"]] == ["confirmed"]


def test_an_iban_with_wrong_check_digits_opens_no_request(
    client: TestClient, finished: FinishedInvoice, samples: dict[str, bytes]
) -> None:
    content = samples["ubl_fraud_iban"].replace(NEW_IBAN.encode(), b"DE59876543210000000099")

    invoice = _upload(client, finished, content)

    assert (invoice["status"], invoice["bank_changes"]) == ("blocked", [])


def test_a_supplier_without_a_verified_account_gets_a_request_too(
    client: TestClient,
    finished: FinishedInvoice,
    samples: dict[str, bytes],
    db_session: Session,
) -> None:
    db_session.execute(delete(SupplierBankAccount))
    db_session.commit()

    invoice = _upload(client, finished, samples["ubl_fraud_iban"])

    assert invoice["status"] == "blocked"
    assert [c["status"] for c in invoice["bank_changes"]] == ["open"]
    assert _accounts(db_session) == set()
