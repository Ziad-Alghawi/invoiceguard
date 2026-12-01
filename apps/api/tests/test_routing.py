"""Approval routing (ADR-037): which rule applies, who may approve, the two-person approval, and
that four eyes and the bank change block still hold."""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from conftest import FinishedInvoice, add_user, logged_in, session_for
from invoiceguard_api.models import ApprovalRule, AuditEvent, SecurityEvent, User, UserRole
from invoiceguard_api.payments import today
from invoiceguard_api.routing import Scope, matching_rule

REASON = "Confirmed with the supplier by phone."


def rule(centre: str | None, above: str) -> ApprovalRule:
    return ApprovalRule(
        id=uuid.uuid4(),
        cost_centre=centre,
        above_amount=Decimal(above),
        approver_id=uuid.uuid4(),
    )


ALL_100, ALL_5000, IT_1000 = rule(None, "100"), rule(None, "5000"), rule("IT", "1000")


@pytest.mark.parametrize(
    ("centre", "amount", "expected"),
    [
        (None, "50", None),
        (None, "100", None),  # "above" the amount, not from it
        (None, "100.01", ALL_100),
        (None, "9000", ALL_5000),
        ("IT", "2000", IT_1000),  # the cost centre's rule before the general ones
        ("IT", "9000", IT_1000),
        ("IT", "500", ALL_100),  # below the cost centre's rule: the general ones
        ("LOGISTIK", "200", ALL_100),
        ("IT", "-2000", IT_1000),  # a credit note by its size
        (None, None, ALL_5000),  # not comparable: the strictest
        ("IT", None, IT_1000),
    ],
)
def test_which_rule_applies(
    centre: str | None, amount: str | None, expected: ApprovalRule | None
) -> None:
    scope = Scope(centre, None if amount is None else Decimal(amount))

    assert matching_rule([ALL_100, ALL_5000, IT_1000], scope) is expected


@pytest.fixture
def second(engine: Engine, reviewer_password_hash: str) -> User:
    return add_user(
        engine, "zoe.koch@example.com", "Zoe Koch", reviewer_password_hash, UserRole.APPROVER
    )


@pytest.fixture
def second_client(client: TestClient, engine: Engine, second: User) -> TestClient:
    return logged_in(client, session_for(engine, second))


@pytest.fixture
def ready_id(
    client: TestClient, finished: FinishedInvoice, samples: dict[str, bytes], seeded: None
) -> str:
    """A clean invoice of the demo IT supplier (cost centre IT), 5,137.23 EUR gross."""
    response = client.post(
        "/invoices", files={"file": ("rechnung.xml", samples["ubl_xrechnung"], "text/plain")}
    )
    detail = finished(response.headers["location"])
    assert detail["status"] == "ready", detail
    return str(detail["id"])


def add_rule(client: TestClient, approver: User, second: User | None = None, **fields: str) -> str:
    body = {"above_amount": "1000", "approver_id": str(approver.id), **fields}
    if second is not None:
        body["second_approver_id"] = str(second.id)
    response = client.post("/approval-rules", json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def routing(client: TestClient, invoice_id: str) -> dict[str, object]:
    return dict(client.get(f"/invoices/{invoice_id}/routing").json())


def audit_actions(db_session: Session, invoice_id: str) -> list[str]:
    db_session.expire_all()
    return list(
        db_session.scalars(
            select(AuditEvent.action)
            .where(AuditEvent.entity_id == invoice_id, AuditEvent.user_id.is_not(None))
            .order_by(AuditEvent.id)
        )
    )


def test_only_approvers_change_rules_and_a_rule_names_approvers(
    client: TestClient, approver_client: TestClient, approver: User, reviewer: User
) -> None:
    body = {"above_amount": "1000", "approver_id": str(approver.id)}
    assert client.post("/approval-rules", json=body).status_code == 403
    assert (
        approver_client.post(
            "/approval-rules", json={**body, "approver_id": str(reviewer.id)}
        ).status_code
        == 422
    )
    assert (
        approver_client.post(
            "/approval-rules", json={**body, "second_approver_id": str(approver.id)}
        ).status_code
        == 422
    )

    created = approver_client.post("/approval-rules", json=body)
    assert created.status_code == 201, created.text
    # The same cost centre ("all") and amount again.
    assert approver_client.post("/approval-rules", json=body).status_code == 409
    listed = client.get("/approval-rules").json()
    assert [item["approver"]["name"] for item in listed["rules"]] == ["Paul Wagner"]
    assert [person["name"] for person in listed["approvers"]] == ["Paul Wagner"]

    url = f"/approval-rules/{created.json()['id']}"
    assert client.delete(url).status_code == 403
    assert approver_client.delete(url).status_code == 204
    assert approver_client.delete(url).status_code == 404


def test_a_rule_lets_only_the_named_approver_approve(
    client: TestClient,
    approver_client: TestClient,
    second_client: TestClient,
    approver: User,
    ready_id: str,
) -> None:
    add_rule(approver_client, approver, cost_centre="IT")

    assert routing(client, ready_id)["refusal"] == "not_routed"
    assert client.post(f"/invoices/{ready_id}/approve", json={}).status_code == 403
    assert second_client.post(f"/invoices/{ready_id}/approve", json={}).status_code == 403
    response = approver_client.post(f"/invoices/{ready_id}/approve", json={})
    assert response.json()["status"] == "approved", response.text


def test_a_rule_of_another_cost_centre_or_a_higher_amount_changes_nothing(
    client: TestClient, approver_client: TestClient, approver: User, ready_id: str
) -> None:
    add_rule(approver_client, approver, cost_centre="LOGISTIK")
    add_rule(approver_client, approver, above_amount="6000")

    assert routing(client, ready_id)["steps"] == []
    assert client.post(f"/invoices/{ready_id}/approve", json={}).json()["status"] == "approved"


def test_two_approvers_approve_one_after_the_other(
    client: TestClient,
    approver_client: TestClient,
    second_client: TestClient,
    approver: User,
    second: User,
    ready_id: str,
    db_session: Session,
) -> None:
    add_rule(approver_client, approver, second)
    url = f"/invoices/{ready_id}/approve"
    view = routing(approver_client, ready_id)
    assert (view["can_approve"], view["final"]) == (True, False)
    # Accounts belong to the final approval.
    booking = {"bookings": [{"line_no": 1, "account": "4900"}]}
    assert approver_client.post(url, json=booking).status_code == 422

    first = approver_client.post(url, json={})
    assert first.json()["status"] == "ready", first.text
    assert approver_client.post(url, json={}).status_code == 403
    assert routing(approver_client, ready_id)["refusal"] == "already_approved"
    view = routing(second_client, ready_id)
    assert view["final"] is True
    assert [step["approved_by"] is not None for step in view["steps"]] == [True, False]  # type: ignore[attr-defined]

    assert second_client.post(url, json={}).json()["status"] == "approved"
    assert audit_actions(db_session, ready_id) == [
        "invoice.received",
        "invoice.approval_step",
        "invoice.approved",
    ]


def test_a_rejected_and_reopened_invoice_needs_both_approvals_again(
    client: TestClient,
    approver_client: TestClient,
    second_client: TestClient,
    approver: User,
    second: User,
    ready_id: str,
) -> None:
    add_rule(approver_client, approver, second)
    approver_client.post(f"/invoices/{ready_id}/approve", json={})
    client.post(f"/invoices/{ready_id}/reject", json={"reason": REASON})
    reopened = client.post(f"/invoices/{ready_id}/reopen", json={"reason": REASON})
    assert reopened.json()["status"] == "ready", reopened.text

    again = second_client.post(f"/invoices/{ready_id}/approve", json={})
    assert again.json()["status"] == "ready", again.text


def test_the_override_of_a_blocked_invoice_needs_the_routed_approvers(
    client: TestClient,
    finished: FinishedInvoice,
    samples: dict[str, bytes],
    seeded: None,
    approver_client: TestClient,
    second_client: TestClient,
    approver: User,
    second: User,
    engine: Engine,
    reviewer_password_hash: str,
) -> None:
    response = client.post(
        "/invoices", files={"file": ("betrug.xml", samples["ubl_invalid_iban"], "text/plain")}
    )
    detail = finished(response.headers["location"])
    assert detail["status"] == "blocked"
    base = f"/invoices/{detail['id']}"
    third = add_user(
        engine, "max.roth@example.com", "Max Roth", reviewer_password_hash, UserRole.APPROVER
    )
    third_client = logged_in(client, session_for(engine, third))
    add_rule(approver_client, approver, second)
    body = {"reason": REASON}

    # A named approver cannot request: they could then not confirm.
    assert approver_client.post(f"{base}/override", json=body).status_code == 409
    assert client.post(f"{base}/override", json=body).status_code == 200
    assert third_client.post(f"{base}/override/confirm", json=body).status_code == 403
    first = approver_client.post(f"{base}/override/confirm", json=body)
    assert first.json()["status"] == "override_requested", first.text
    assert approver_client.post(f"{base}/override/confirm", json=body).status_code == 403
    done = second_client.post(f"{base}/override/confirm", json=body)
    assert done.json()["status"] == "approved", done.text


def test_a_bank_change_blocks_the_routed_approver_too(
    client: TestClient,
    finished: FinishedInvoice,
    samples: dict[str, bytes],
    seeded: None,
    approver_client: TestClient,
    approver: User,
) -> None:
    response = client.post(
        "/invoices", files={"file": ("neu.xml", samples["ubl_fraud_iban"], "text/plain")}
    )
    detail = finished(response.headers["location"])
    add_rule(approver_client, approver)

    url = f"/invoices/{detail['id']}/override"
    refused = client.post(url, json={"reason": REASON})
    assert refused.status_code == 409
    assert "bank account" in refused.json()["detail"]


def set_deputy(client: TestClient, deputy: User, first: int = 0, last: int = 7) -> None:
    body = {
        "deputy_id": str(deputy.id),
        "starts_on": (today() + timedelta(days=first)).isoformat(),
        "ends_on": (today() + timedelta(days=last)).isoformat(),
    }
    response = client.put("/deputy", json=body)
    assert response.status_code == 200, response.text


def test_an_approver_sets_and_removes_their_own_deputy(
    client: TestClient,
    approver_client: TestClient,
    approver: User,
    second: User,
    reviewer: User,
) -> None:
    day = today().isoformat()
    body = {"deputy_id": str(second.id), "starts_on": day, "ends_on": day}
    assert client.put("/deputy", json=body).status_code == 403
    for deputy in (approver, reviewer):
        refused = approver_client.put("/deputy", json={**body, "deputy_id": str(deputy.id)})
        assert refused.status_code == 422
    past = (today() - timedelta(days=1)).isoformat()
    over = {**body, "starts_on": past, "ends_on": past}
    assert approver_client.put("/deputy", json=over).status_code == 422
    assert approver_client.put("/deputy", json={**body, "ends_on": past}).status_code == 422

    set_deputy(approver_client, second)
    set_deputy(approver_client, second, 1, 2)  # replaces it
    listed = client.get("/deputies").json()
    assert [(d["deputy"]["name"], d["active"]) for d in listed] == [("Zoe Koch", False)]

    assert approver_client.delete("/deputy").status_code == 204
    assert client.get("/deputies").json() == []


def test_the_deputy_approves_during_the_date_range_only(
    client: TestClient,
    approver_client: TestClient,
    second_client: TestClient,
    approver: User,
    second: User,
    ready_id: str,
    db_session: Session,
) -> None:
    add_rule(approver_client, approver)
    url = f"/invoices/{ready_id}/approve"
    set_deputy(approver_client, second, 1, 5)  # starts tomorrow
    assert second_client.post(url, json={}).status_code == 403

    set_deputy(approver_client, second, 0, 0)
    view = routing(second_client, ready_id)
    assert view["can_approve"] is True
    assert view["steps"][0]["deputy"]["name"] == "Zoe Koch"  # type: ignore[index]
    assert second_client.post(url, json={}).json()["status"] == "approved"
    approved = db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "invoice.approved")
    ).one()
    assert (approved.user_id, approved.details["approval_for"]) == (second.id, str(approver.id))


def test_a_deputy_never_approves_their_own_upload(
    client: TestClient,
    approver_client: TestClient,
    second_client: TestClient,
    approver: User,
    second: User,
    samples: dict[str, bytes],
    finished: FinishedInvoice,
    seeded: None,
    db_session: Session,
) -> None:
    response = second_client.post(
        "/invoices", files={"file": ("eigene.xml", samples["ubl_xrechnung"], "text/plain")}
    )
    invoice_id = finished(response.headers["location"])["id"]
    add_rule(approver_client, approver)
    set_deputy(approver_client, second)

    assert routing(second_client, invoice_id)["refusal"] == "own_invoice"
    refused = second_client.post(f"/invoices/{invoice_id}/approve", json={})
    assert refused.status_code == 403, refused.text
    event = db_session.scalars(
        select(SecurityEvent).where(SecurityEvent.type == "self_approval_attempt")
    ).one()
    assert event.user_id == second.id
    # The named approver is not affected.
    approved = approver_client.post(f"/invoices/{invoice_id}/approve", json={})
    assert approved.json()["status"] == "approved"


def test_one_person_cannot_give_both_approvals_as_deputy(
    client: TestClient,
    approver_client: TestClient,
    second_client: TestClient,
    approver: User,
    second: User,
    ready_id: str,
) -> None:
    add_rule(approver_client, approver, second)
    set_deputy(approver_client, second)
    url = f"/invoices/{ready_id}/approve"

    assert second_client.post(url, json={}).json()["status"] == "ready"
    assert second_client.post(url, json={}).status_code == 403
    # The approver who set the deputy may still approve for themselves.
    assert approver_client.post(url, json={}).json()["status"] == "approved"
