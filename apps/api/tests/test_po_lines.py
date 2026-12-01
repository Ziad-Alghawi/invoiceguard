"""PO line matching (ADR-039): how invoice lines are paired with order lines, and what each
line shows: matched, price or quantity difference, not on the order, not invoiced."""

import uuid
from decimal import Decimal
from typing import Any

import pytest

from invoiceguard_api.checks import po_match
from invoiceguard_api.checks.model import (
    CheckContext,
    KnownSupplier,
    Order,
    OrderLine,
    Validation,
)
from invoiceguard_api.models import CheckStatus, SourceType
from invoiceguard_api.parsing import ParsedInvoice, ParsedLine, parse_invoice

SUPPLIER = KnownSupplier(uuid.UUID(int=1), "Lieferant", "DE999000017", ())
PAPER = "Kopierpapier A4, 80 g/m²"
FOLDER = "Ordner DIN A4, 8 cm, blau"
ORDER = Order(
    uuid.UUID(int=2),
    "PO-1",
    SUPPLIER.id,
    "EUR",
    (
        OrderLine(1, PAPER, Decimal("10"), "C62", Decimal("24.90"), "MB-KP-A4"),
        OrderLine(2, FOLDER, Decimal("50"), "C62", Decimal("2.35"), "MB-OR-A4"),
    ),
)


def line(name: str, quantity: str, price: str, **extra: Any) -> ParsedLine:
    return ParsedLine(
        line_id="1",
        item_name=name,
        quantity=Decimal(quantity),
        unit_code="C62",
        net_price=Decimal(price),
        net_amount=Decimal(quantity) * Decimal(price),
        vat_rate=Decimal("19"),
        **extra,
    )


def paper(quantity: str = "10", price: str = "24.90", **extra: Any) -> ParsedLine:
    return line(PAPER, quantity, price, **extra)


def folder(quantity: str = "50", price: str = "2.35", **extra: Any) -> ParsedLine:
    return line(FOLDER, quantity, price, **extra)


@pytest.fixture
def invoice(samples: dict[str, bytes]) -> ParsedInvoice:
    return parse_invoice(samples["ubl_xrechnung"], SourceType.XML)


def match(invoice: ParsedInvoice, *lines: ParsedLine) -> tuple[CheckStatus, list[Any]]:
    """The check's status and, per row, (invoice line, order line, results)."""
    changed = invoice.model_copy(
        update={
            "lines": lines,
            "order_reference": ORDER.number,
            "currency": "EUR",
            "net_total": sum((item.net_amount for item in lines), Decimal(0)),
        }
    )
    result = po_match.check(
        CheckContext(changed, Validation("accepted"), SUPPLIER, ORDER, other_invoices=())
    )
    return result.status, [
        (row["line_no"], row["order_line"], row["results"]) for row in result.evidence["lines"]
    ]


@pytest.mark.parametrize(
    "lines",
    [
        (paper(), folder()),
        # Reordered.
        (folder(), paper()),
        # Split into two deliveries.
        (paper("4"), folder(), paper("6")),
        # Another wording of the same item.
        (paper(), line("Ordner DIN A4 8 cm blau", "50", "2.35")),
    ],
)
def test_no_difference_for_reordered_split_or_reworded_lines(
    invoice: ParsedInvoice, lines: tuple[ParsedLine, ...]
) -> None:
    status, rows = match(invoice, *lines)

    assert status is CheckStatus.PASSED
    assert all(results == [] for _, _, results in rows)


@pytest.mark.parametrize(
    ("extra", "matched_by"),
    [
        ({"order_line_reference": "000002"}, "order_line"),
        ({"seller_item_id": "MB-OR-A4"}, "article"),
        ({"buyer_item_id": "MB-OR-A4"}, "article"),
        ({}, "price"),
    ],
)
def test_an_unrecognised_name_is_paired_by_reference_article_or_price(
    invoice: ParsedInvoice, extra: dict[str, str], matched_by: str
) -> None:
    renamed = line("Artikel 4711", "50", "2.35", **extra)

    [pair] = po_match.pair_lines((renamed,), ORDER)

    assert pair is not None
    assert (pair.ordered.line_no, pair.matched_by) == (2, matched_by)


def test_the_order_line_reference_beats_the_name(invoice: ParsedInvoice) -> None:
    [pair] = po_match.pair_lines((paper(order_line_reference="2"),), ORDER)

    assert pair is not None and pair.ordered.line_no == 2


@pytest.mark.parametrize(
    ("lines", "status", "rows"),
    [
        (
            (paper(price="26.00"), folder()),
            CheckStatus.FAILED,
            [(1, 1, ["price"]), (2, 2, [])],
        ),
        (
            (paper(), folder("60")),
            CheckStatus.FAILED,
            [(1, 1, []), (2, 2, ["quantity"])],
        ),
        # Partial delivery.
        (
            (paper("4"), folder()),
            CheckStatus.WARNING,
            [(1, 1, ["quantity"]), (2, 2, [])],
        ),
        (
            (paper(), folder(), line("Versandpauschale", "1", "9.90")),
            CheckStatus.FAILED,
            [(1, 1, []), (2, 2, []), (3, None, ["not_on_order"])],
        ),
        (
            (folder(),),
            CheckStatus.WARNING,
            [(1, 2, []), (None, 1, ["not_invoiced"])],
        ),
        # Billed twice: the quantities add up.
        (
            (paper(), paper(), folder()),
            CheckStatus.FAILED,
            [(1, 1, ["quantity"]), (2, 1, ["quantity"]), (3, 2, [])],
        ),
    ],
)
def test_each_difference_is_shown_on_its_line(
    invoice: ParsedInvoice,
    lines: tuple[ParsedLine, ...],
    status: CheckStatus,
    rows: list[Any],
) -> None:
    assert match(invoice, *lines) == (status, rows)


def test_a_reworded_name_is_paired_although_the_price_differs() -> None:
    [pair] = po_match.pair_lines((line("Ordner DIN A4 8 cm blau", "50", "2.60"),), ORDER)

    assert pair is not None
    assert (pair.ordered.line_no, pair.matched_by) == (2, "description")


def test_two_lines_that_fit_one_price_are_not_guessed(invoice: ParsedInvoice) -> None:
    unknown = (line("Artikel A", "50", "2.35"), line("Artikel B", "1", "2.35"))

    assert po_match.pair_lines(unknown, ORDER) == [None, None]


@pytest.mark.parametrize("sample", ["ubl_xrechnung", "cii_xrechnung"])
def test_item_and_order_line_ids_are_read(samples: dict[str, bytes], sample: str) -> None:
    xml = samples[sample]
    if sample.startswith("ubl"):
        xml = xml.replace(
            b"<cac:Item>",
            b"<cac:OrderLineReference><cbc:LineID>2</cbc:LineID></cac:OrderLineReference>"
            b"<cac:Item><cac:BuyersItemIdentification><cbc:ID>B-1</cbc:ID>"
            b"</cac:BuyersItemIdentification><cac:SellersItemIdentification>"
            b"<cbc:ID>S-1</cbc:ID></cac:SellersItemIdentification>",
            1,
        )
    else:
        xml = xml.replace(
            b"<ram:SpecifiedTradeProduct>",
            b"<ram:SpecifiedTradeProduct><ram:SellerAssignedID>S-1</ram:SellerAssignedID>"
            b"<ram:BuyerAssignedID>B-1</ram:BuyerAssignedID>",
            1,
        ).replace(
            b"<ram:SpecifiedLineTradeAgreement>",
            b"<ram:SpecifiedLineTradeAgreement><ram:BuyerOrderReferencedDocument>"
            b"<ram:LineID>2</ram:LineID></ram:BuyerOrderReferencedDocument>",
            1,
        )

    first = parse_invoice(xml, SourceType.XML).lines[0]

    assert (first.order_line_reference, first.seller_item_id, first.buyer_item_id) == (
        "2",
        "S-1",
        "B-1",
    )


def test_the_ids_survive_a_dump_and_are_left_out_when_absent() -> None:
    # The graph state carries the parsed invoice between the read and the checks node.
    given = paper(seller_item_id="S-1")

    assert ParsedLine.model_validate(given.model_dump(mode="json")) == given
    assert "order_line_reference" not in given.model_dump()
