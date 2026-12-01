"""Learned supplier rules (ADR-039): the key, the suggestion from corrections, accepting,
switching off and deleting a rule, what it pre-fills, and that it changes nothing else."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import FinishedInvoice
from invoiceguard_api.booking.rules import Correction, rule_key, suggest
from invoiceguard_api.models import AuditEvent, Booking, SecurityEvent, Supplier, SupplierRule

IT_SERVICE = "DE999000033"
NOTEBOOK_KEY = "notebook 14 zoll, 32 gb ram"
ACCOUNT = "0420"


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("IT-Support-Pauschale Oktober 2026", "it-support-pauschale"),
        ("IT-Support-Pauschale November 2026", "it-support-pauschale"),
        ("Wartung 01.10.2026 - 31.10.2026", "wartung"),
        ("Miete 10/2026", "miete"),
        ("Notebook 14 Zoll, 32 GB RAM", NOTEBOOK_KEY),
        # A size stays: it names another thing.
        ("Toner 2000 Seiten", "toner 2000 seiten"),
        ("Oktober 2026", "oktober 2026"),
    ],
)
def test_the_key_leaves_out_the_period_only(text: str, key: str) -> None:
    assert rule_key(text) == key


def booked(account: str, suggested: str | None, invoice: int, text: str = "Miete") -> Correction:
    return Correction(uuid.UUID(int=invoice), text, account, suggested)


def test_two_invoices_with_one_correction_are_suggested() -> None:
    [found] = suggest([booked("4210", "4210", 2), booked("4210", "4900", 1)])

    assert (found.line_key, found.account, found.invoices, found.corrections) == (
        "miete",
        "4210",
        2,
        1,
    )


@pytest.mark.parametrize(
    "newest_first",
    [
        # One invoice only.
        [booked("4210", "4900", 1)],
        # Two lines of one invoice are one invoice.
        [booked("4210", "4900", 1), booked("4210", "4900", 1)],
        # Never corrected: the vote already gets it right.
        [booked("4210", "4210", 2), booked("4210", "4210", 1)],
        [booked("4210", None, 2), booked("4210", None, 1)],
        # The newest invoice booked something else.
        [booked("4900", "4210", 3), booked("4210", "4900", 2), booked("4210", "4900", 1)],
    ],
)
def test_nothing_else_is_suggested(newest_first: list[Correction]) -> None:
    assert suggest(newest_first) == []


@pytest.fixture
def supplier_id(db_session: Session, seeded: None) -> str:
    return str(db_session.scalars(select(Supplier.id).where(Supplier.vat_id == IT_SERVICE)).one())


Uploader = Any


@pytest.fixture
def invoice(client: TestClient, finished: FinishedInvoice, samples: dict[str, bytes]) -> Uploader:
    """Uploads the clean IT-Service invoice with its own number; returns its id."""

    def upload(number: str) -> str:
        xml = samples["ubl_xrechnung"].replace(b"2026-IT-0815", number.encode())
        response = client.post("/invoices", files={"file": (f"{number}.xml", xml, "text/xml")})
        assert response.status_code == 202, response.text
        return str(finished(response.headers["location"])["id"])

    return upload


def lines_of(client: TestClient, invoice_id: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = client.get(f"/invoices/{invoice_id}/bookings").json()["lines"]
    return lines


def approve(client: TestClient, invoice_id: str, first_line: str) -> None:
    """Approve with `first_line` for the notebooks and the pre-filled choice for the rest."""
    response = client.post(
        f"/invoices/{invoice_id}/approve",
        json={
            "bookings": [
                {"line_no": 1, "account": first_line},
                {"line_no": 2, "account": "4806"},
            ]
        },
    )
    assert response.status_code == 200, response.text


@pytest.fixture
def corrected(client: TestClient, invoice: Uploader, supplier_id: str, db_session: Session) -> None:
    """Two approved invoices whose notebook line a person put on ACCOUNT."""
    for number in ("R-1", "R-2"):
        approve(client, invoice(number), ACCOUNT)
    # Without history nothing was suggested for the first: record that something else was.
    for booking in db_session.scalars(select(Booking).where(Booking.line_no == 1)):
        booking.suggested_account = "0410"
    db_session.commit()


def rules_url(supplier_id: str) -> str:
    return f"/suppliers/{supplier_id}/rules"


def accept(client: TestClient, supplier_id: str, account: str = ACCOUNT) -> Any:
    return client.post(rules_url(supplier_id), json={"line_key": NOTEBOOK_KEY, "account": account})


def test_a_correction_repeated_is_suggested_not_applied(
    client: TestClient, invoice: Uploader, supplier_id: str, corrected: None
) -> None:
    body = client.get(rules_url(supplier_id)).json()

    assert body["rules"] == []
    [found] = body["suggestions"]
    assert (found["line_key"], found["account"], found["invoices"]) == (NOTEBOOK_KEY, ACCOUNT, 2)
    # Not accepted: nothing is applied.
    assert [line["rule"] for line in lines_of(client, invoice("R-3"))] == [None, None]


def test_an_accepted_rule_prefills_and_is_recorded(
    client: TestClient,
    approver_client: TestClient,
    invoice: Uploader,
    supplier_id: str,
    corrected: None,
    db_session: Session,
) -> None:
    response = accept(approver_client, supplier_id)
    assert response.status_code == 201, response.text
    [rule] = response.json()["rules"]
    assert (rule["version"], rule["active"], rule["accepted_by"]) == (1, True, "Paul Wagner")
    assert response.json()["suggestions"] == []

    third = invoice("R-3")
    first, second = lines_of(client, third)
    assert first["rule"] == {"account": ACCOUNT, "name": "Büroeinrichtung", "version": 1}
    assert second["rule"] is None
    approve(client, third, ACCOUNT)

    first, second = lines_of(client, third)
    assert (first["booked"]["rule_version"], first["booked"]["suggested_account"]) == (1, ACCOUNT)
    assert second["booked"]["rule_version"] is None
    assert db_session.scalars(
        select(AuditEvent.action).where(AuditEvent.entity_type == "supplier")
    ).all() == ["supplier_rule.accepted"]


def test_another_choice_than_the_rule_is_not_marked(
    client: TestClient,
    approver_client: TestClient,
    invoice: Uploader,
    supplier_id: str,
    corrected: None,
) -> None:
    accept(approver_client, supplier_id)
    third = invoice("R-3")

    approve(client, third, "4980")

    booked_line = lines_of(client, third)[0]["booked"]
    assert (booked_line["account"], booked_line["rule_version"]) == ("4980", None)


def test_only_an_approver_changes_rules(
    client: TestClient, supplier_id: str, corrected: None, db_session: Session
) -> None:
    assert accept(client, supplier_id).status_code == 403
    missing = f"{rules_url(supplier_id)}/{uuid.uuid4()}"
    assert client.patch(missing, json={"active": False}).status_code == 403
    assert client.delete(missing).status_code == 403

    assert db_session.scalars(select(SupplierRule)).all() == []
    assert len(db_session.scalars(select(SecurityEvent)).all()) == 3


def test_only_an_open_suggestion_can_be_accepted(
    approver_client: TestClient, supplier_id: str, corrected: None
) -> None:
    assert accept(approver_client, supplier_id, "4900").status_code == 409
    assert accept(approver_client, supplier_id).status_code == 201
    assert accept(approver_client, supplier_id).status_code == 409


def test_switching_off_stops_the_rule_and_a_new_account_is_a_new_version(
    client: TestClient,
    approver_client: TestClient,
    invoice: Uploader,
    supplier_id: str,
    corrected: None,
) -> None:
    rule_id = accept(approver_client, supplier_id).json()["rules"][0]["id"]
    url = f"{rules_url(supplier_id)}/{rule_id}"

    assert approver_client.patch(url, json={"active": False}).json()["suggestions"] == []
    assert lines_of(client, invoice("R-3"))[0]["rule"] is None
    approver_client.patch(url, json={"active": True})

    # Two people's later choices of another account suggest version 2.
    for number in ("R-4", "R-5"):
        approve(client, invoice(number), "4980")
    body = accept(approver_client, supplier_id, "4980").json()

    assert [(r["version"], r["account"], r["active"]) for r in body["rules"]] == [
        (2, "4980", True),
        (1, ACCOUNT, False),
    ]
    assert lines_of(client, invoice("R-6"))[0]["rule"]["version"] == 2
    # Switching version 1 on again switches version 2 off.
    body = approver_client.patch(url, json={"active": True}).json()
    assert [r["active"] for r in body["rules"]] == [False, True]

    body = approver_client.delete(url).json()
    assert [r["version"] for r in body["rules"]] == [2]


def test_unknown_supplier_and_rule(approver_client: TestClient, supplier_id: str) -> None:
    assert approver_client.get(rules_url(str(uuid.uuid4()))).status_code == 404
    url = f"{rules_url(supplier_id)}/{uuid.uuid4()}"
    assert approver_client.delete(url).status_code == 404


def test_a_flagged_invoice_teaches_nothing(
    client: TestClient, supplier_id: str, corrected: None, db_session: Session
) -> None:
    for booking in db_session.scalars(select(Booking)):
        booking.searchable = False
    db_session.commit()

    assert client.get(rules_url(supplier_id)).json()["suggestions"] == []


def test_a_rule_changes_no_check_amount_or_iban(
    client: TestClient,
    approver_client: TestClient,
    invoice: Uploader,
    supplier_id: str,
    corrected: None,
) -> None:
    def seen(invoice_id: str) -> tuple[Any, ...]:
        detail = client.get(f"/invoices/{invoice_id}").json()
        fields = {
            (field["code"], field["line_no"]): field["value"]
            for field in detail["fields"]
            if field["code"] != "BT-1"
        }
        checks = {
            check["type"]: check["status"]
            for check in detail["checks"]
            # The earlier uploads are duplicate candidates of each other.
            if check["type"] != "duplicate"
        }
        return detail["status"], fields, checks

    before = seen(invoice("R-3"))
    accept(approver_client, supplier_id)

    assert seen(invoice("R-4")) == before
