"""The Skonto and due view, the metric and the payment proposal list (ADR-036)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api import payments
from invoiceguard_api.metrics import make_registry
from invoiceguard_api.models import (
    AuditEvent,
    FieldSource,
    Invoice,
    InvoiceField,
    InvoiceStatus,
    SkontoStepRow,
    SourceType,
)

TODAY = payments.today()
VERIFIED_IBAN = "DE60123456780000000003"
VAT_ID = "DE999000033"


def add_invoice(
    engine: Engine,
    number: str,
    *,
    status: InvoiceStatus = InvoiceStatus.APPROVED,
    due: date | None = None,
    discounts: tuple[tuple[date, str, str], ...] = (),
    **terms: str | None,
) -> uuid.UUID:
    """A stored invoice with the terms the payment views read; `terms` replaces or, with None,
    removes one, keyed like BT_5."""
    values: dict[str, str | None] = {
        "BT-1": number,
        "BT-2": TODAY.isoformat(),
        "BT-3": "380",
        "BT-5": "EUR",
        "BT-9": None if due is None else due.isoformat(),
        "BT-27": "Supplier from the invoice",
        "BT-31": VAT_ID,
        "BT-84": VERIFIED_IBAN,
        "BT-115": "1190.00",
    }
    values.update({name.replace("_", "-"): value for name, value in terms.items()})
    invoice_id = uuid.uuid4()
    with Session(engine) as session:
        session.add(
            Invoice(
                id=invoice_id,
                status=status,
                source_type=SourceType.XML,
                original_filename=f"{number}.xml",
                sha256=uuid.uuid4().hex * 2,
                size_bytes=1,
                storage_path=f"{invoice_id}.xml",
            )
        )
        session.flush()
        session.add_all(
            InvoiceField(invoice_id=invoice_id, code=code, value=value, source=FieldSource.XML)
            for code, value in values.items()
            if value is not None
        )
        session.add_all(
            SkontoStepRow(
                invoice_id=invoice_id,
                until=until,
                percent=Decimal(percent),
                amount=Decimal(amount),
            )
            for until, percent, amount in discounts
        )
        session.commit()
    return invoice_id


def days(number: int) -> date:
    return TODAY + timedelta(days=number)


def test_best_open_discount_is_the_largest_not_yet_over() -> None:
    steps = [
        payments.Discount(days(-1), Decimal(5), Decimal(50)),
        payments.Discount(days(0), Decimal(3), Decimal(30)),
        payments.Discount(days(7), Decimal(2), Decimal(20)),
    ]

    assert payments.best_open(steps, TODAY) == steps[1]
    assert payments.best_open(steps, days(1)) == steps[2]
    assert payments.best_open(steps, days(8)) is None


def test_needs_a_login(anon_client: TestClient) -> None:
    assert anon_client.get("/payments/due").status_code == 401


def test_open_approved_invoices_with_what_is_at_stake(client: TestClient, engine: Engine) -> None:
    late = add_invoice(engine, "LATE", due=days(30), discounts=((days(9), "2", "23.80"),))
    soon = add_invoice(
        engine,
        "SOON",
        due=days(40),
        discounts=((days(-1), "3", "35.70"), (days(2), "2", "23.80")),
    )
    none = add_invoice(engine, "NONE", due=days(5), discounts=((days(-1), "2", "23.80"),))
    dollars = add_invoice(engine, "USD", discounts=((days(1), "2", "23.80"),), BT_5="USD")
    add_invoice(engine, "READY", status=InvoiceStatus.READY)
    add_invoice(engine, "CREDIT", BT_3="381")

    body = client.get("/payments/due").json()

    assert [row["id"] for row in body["invoices"]] == [str(i) for i in (dollars, soon, late, none)]
    # The missed 3 % does not count, nor do dollars.
    assert body["at_stake_eur"] == "47.60"
    assert body["invoices"][1]["skonto_date"] == days(2).isoformat()
    assert body["invoices"][3]["skonto_amount"] is None

    by_due = client.get("/payments/due", params={"sort": "due"}).json()["invoices"]
    assert [row["id"] for row in by_due] == [str(i) for i in (none, late, soon, dollars)]


def test_metric_is_the_euro_amount_at_stake(engine: Engine) -> None:
    add_invoice(engine, "A", discounts=((days(1), "2", "23.80"),))

    registry = make_registry(None, sessionmaker(engine))

    assert registry.get_sample_value("invoiceguard_skonto_at_risk_eur") == 23.8


def csv_rows(client: TestClient, url: str) -> list[list[str]]:
    download = client.get(url)
    assert download.status_code == 200, download.text
    assert download.content.startswith(b"\xef\xbb\xbf")
    return [line.split(";") for line in download.content.decode("utf-8-sig").splitlines()]


def test_payment_lists_are_for_approvers(client: TestClient) -> None:
    assert client.post("/payments/lists").status_code == 403
    assert client.get(f"/payments/lists/{uuid.uuid4()}/file").status_code == 403


def test_list_pays_the_registry_account_less_the_open_discount(
    approver_client: TestClient, engine: Engine, seeded: None
) -> None:
    spaced = "de60 1234 5678 0000 0000 03"
    discounted = add_invoice(
        engine, "=SUM(A1)", due=days(30), discounts=((days(3), "2", "23.80"),), BT_84=spaced
    )
    plain = add_invoice(engine, "PLAIN", due=days(5))

    created = approver_client.post("/payments/lists")

    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["invoice_count"], body["skipped"]) == (2, [])
    header, first, second = csv_rows(approver_client, body["file_url"])
    assert header[:3] == ["Empfänger", "IBAN", "Zahlbetrag"]
    # The master data's name and IBAN, whatever the invoice wrote; the discount is deducted.
    assert first[0] != "Supplier from the invoice"
    assert first[1:3] == [VERIFIED_IBAN, "1166,20"]
    assert first[4].startswith("'=SUM(A1) vom ")
    assert first[5] == f"{days(3):%d.%m.%Y}"
    assert second[1:3] == [VERIFIED_IBAN, "1190,00"]
    assert second[5] == f"{days(5):%d.%m.%Y}"
    # Listed once: gone from the view, and no second list.
    assert approver_client.get("/payments/due").json()["invoices"] == []
    assert approver_client.post("/payments/lists").status_code == 409
    with Session(engine) as session:
        actions = session.scalars(
            select(AuditEvent.action).where(
                AuditEvent.entity_id.in_([body["id"], str(discounted), str(plain)])
            )
        ).all()
    assert sorted(actions) == [
        "invoice.listed_for_payment",
        "invoice.listed_for_payment",
        "payment_list.created",
        "payment_list.downloaded",
    ]


def test_what_cannot_be_paid_safely_is_left_out_with_the_reason(
    approver_client: TestClient, engine: Engine, seeded: None
) -> None:
    add_invoice(engine, "NEW-IBAN", BT_84="DE02120300000000202051")
    add_invoice(engine, "DEBIT", BT_84=None)
    add_invoice(engine, "UNKNOWN", BT_31="DE999999999")
    add_invoice(engine, "PAID", BT_115="0.00")
    add_invoice(engine, "READY", status=InvoiceStatus.READY)

    response = approver_client.post("/payments/lists")

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["id"], body["invoice_count"]) == (None, 0)
    assert {row["invoice_number"]: row["reason"] for row in body["skipped"]} == {
        "NEW-IBAN": "iban_not_verified",
        "DEBIT": "no_payee_iban",
        "UNKNOWN": "unknown_supplier",
        "PAID": "nothing_to_pay",
    }


def test_unknown_payment_list_is_404(approver_client: TestClient) -> None:
    assert approver_client.get(f"/payments/lists/{uuid.uuid4()}/file").status_code == 404


def test_discounts_of_invoices_waiting_for_approval_are_listed_apart(
    client: TestClient, engine: Engine
) -> None:
    running = ((days(3), "2", "23.80"),)
    ready = add_invoice(engine, "READY", status=InvoiceStatus.READY, discounts=running)
    override = add_invoice(
        engine, "OVERRIDE", status=InvoiceStatus.OVERRIDE_REQUESTED, discounts=running
    )
    add_invoice(engine, "BLOCKED", status=InvoiceStatus.BLOCKED, discounts=running)
    add_invoice(engine, "OVER", status=InvoiceStatus.READY, discounts=((days(-1), "2", "1"),))
    add_invoice(engine, "PLAIN", status=InvoiceStatus.READY)

    body = client.get("/payments/due").json()

    assert {row["id"] for row in body["waiting"]} == {str(ready), str(override)}
    # Not approved, so neither listed as open nor at stake.
    assert (body["invoices"], body["at_stake_eur"]) == ([], "0.00")
