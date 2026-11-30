"""The Skonto and due view and the metric (ADR-036)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api import payments
from invoiceguard_api.metrics import make_registry
from invoiceguard_api.models import (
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
