"""The supplier screen's API (P3c): everyone reads, only approvers edit, never bank accounts."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import FinishedInvoice
from invoiceguard_api.models import AuditEvent, SecurityEvent

IT_SERVICE = "Demo IT-Service GmbH"


pytestmark = pytest.mark.usefixtures("seeded")


def _it_service(client: TestClient) -> dict[str, Any]:
    return next(s for s in client.get("/suppliers").json() if s["name"] == IT_SERVICE)


def _edit(supplier: dict[str, Any], **changes: Any) -> dict[str, Any]:
    fields = (
        *("name", "street", "postal_code", "city", "country_code"),
        *("contact_email", "phone", "email_domains", "cost_centre"),
    )
    return {name: supplier[name] for name in fields} | changes


def test_a_reviewer_reads_the_list_and_a_detail_with_history_and_findings(
    client: TestClient, samples: dict[str, bytes], finished: FinishedInvoice
) -> None:
    uploaded = client.post(
        "/invoices", files={"file": ("betrug.xml", samples["ubl_fraud_iban"], "text/xml")}
    ).json()
    finished(f"/invoices/{uploaded['id']}")

    supplier = _it_service(client)
    detail = client.get(f"/suppliers/{supplier['id']}").json()

    assert supplier["invoice_count"] == 1
    assert detail["phone"] == "+49 30 23125 103"
    assert [a["iban"] for a in detail["bank_accounts"]] == ["DE60123456780000000003"]
    assert [i["id"] for i in detail["invoices"]] == [uploaded["id"]]
    assert "iban" in {f["type"] for f in detail["findings"] if f["status"] == "failed"}


def test_an_approver_edits_the_master_data_with_an_audit_row(
    approver_client: TestClient, db_session: Session
) -> None:
    supplier = _it_service(approver_client)

    response = approver_client.put(
        f"/suppliers/{supplier['id']}",
        json=_edit(supplier, phone="+49 89 1234567", email_domains=["Demo-IT.example"]),
    )

    assert response.status_code == 200, response.text
    assert response.json()["email_domains"] == ["demo-it.example"]
    event = db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "supplier.updated")
    ).one()
    assert event.details["changes"]["phone"] == ["+49 30 23125 103", "+49 89 1234567"]


def test_a_reviewer_cannot_edit_a_supplier(client: TestClient, db_session: Session) -> None:
    supplier = _it_service(client)

    response = client.put(f"/suppliers/{supplier['id']}", json=_edit(supplier, city="Bremen"))

    assert response.status_code == 403
    assert _it_service(client)["city"] == "München"
    assert db_session.scalars(select(SecurityEvent.type)).all() == ["forbidden"]


@pytest.mark.parametrize(
    "changes",
    [
        {"iban": "DE58876543210000000099"},  # pragma: allowlist secret
        {"bank_accounts": []},
        {"vat_id": "DE000000000"},
        {"phone": "call me"},
        {"name": "  "},
    ],
)
def test_bank_accounts_the_vat_id_and_bad_values_are_refused(
    approver_client: TestClient, changes: dict[str, Any]
) -> None:
    supplier = _it_service(approver_client)

    response = approver_client.put(f"/suppliers/{supplier['id']}", json=_edit(supplier, **changes))

    assert response.status_code == 422


def test_an_unknown_supplier_is_not_found(client: TestClient) -> None:
    assert client.get("/suppliers/00000000-0000-0000-0000-000000000000").status_code == 404
