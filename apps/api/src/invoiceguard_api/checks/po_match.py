"""Purchase-order match: the invoice references an order (BT-13) of the same supplier, and does
not charge more than was ordered (ADR-039).

Each invoice line is paired with an order line by the first of: the order line it references
(BT-132), the article number (BT-155 or BT-156), the most similar description, or the only open
order line with the same unit and unit price. Several invoice lines may share an order line (a
split delivery); their quantities are added up. The evidence lists the result per line under
`lines`.

Severity: charging more than ordered (higher total, price, quantity, another unit, or lines not
on the order) or an order of another supplier → failed. Charging less (partial delivery, lower
price) or a missing or unknown order reference, or a unit price that could not be read →
warning. A credit note charges nothing: skipped (ADR-034).
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from typing import Any, Literal

from invoiceguard_api.checks.model import (
    TOLERANCE,
    CheckContext,
    CheckResult,
    Order,
    OrderLine,
)
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import CREDIT_NOTE_TYPE, ParsedInvoice, ParsedLine

CHECK_TYPE = "po_match"
CENT = Decimal("0.01")
UNREADABLE_PRICE = "unit price not readable"
# difflib's ratio, 0..1, on lower-cased descriptions.
MIN_SIMILARITY = 0.8

MatchedBy = Literal["order_line", "article", "description", "price"]


@dataclass(frozen=True)
class Pairing:
    """The order line an invoice line belongs to, and how it was found."""

    ordered: OrderLine
    matched_by: MatchedBy


def _referenced(line: ParsedLine, order: Order) -> OrderLine | None:
    reference = (line.order_line_reference or "").strip()
    if not reference.isdecimal():
        return None
    return next((o for o in order.lines if o.line_no == int(reference)), None)


def _same_article(line: ParsedLine, order: Order) -> OrderLine | None:
    numbers = {line.seller_item_id, line.buyer_item_id} - {None}
    return next((o for o in order.lines if o.article_number in numbers), None)


def _similarity(line: ParsedLine, ordered: OrderLine) -> float:
    name, description = (
        " ".join(text.casefold().split()) for text in (line.item_name, ordered.description)
    )
    return SequenceMatcher(None, name, description, autojunk=False).ratio()


def _same_price(line: ParsedLine, ordered: OrderLine) -> bool:
    return (
        line.unit_code == ordered.unit_code
        and line.net_price is not None
        and abs(line.net_price - ordered.unit_price) <= TOLERANCE
    )


def _similar(line: ParsedLine, order: Order) -> OrderLine | None:
    # Of equally similar descriptions the one with the same price, then the first.
    scored = [(_similarity(line, o), _same_price(line, o), -o.line_no, o) for o in order.lines]
    best = max(scored, key=lambda entry: entry[:3], default=None)
    return None if best is None or best[0] < MIN_SIMILARITY else best[3]


def pair_lines(lines: tuple[ParsedLine, ...], order: Order) -> list[Pairing | None]:
    """The pairing of each invoice line, in the invoice's order; None: not on the order."""
    pairs: list[Pairing | None] = []
    for line in lines:
        if ordered := _referenced(line, order):
            pairs.append(Pairing(ordered, "order_line"))
        elif ordered := _same_article(line, order):
            pairs.append(Pairing(ordered, "article"))
        elif ordered := _similar(line, order):
            pairs.append(Pairing(ordered, "description"))
        else:
            pairs.append(None)
    # Last resort, and only when it is unambiguous both ways: one open order line, one invoice
    # line that fits it.
    taken = {pair.ordered.line_no for pair in pairs if pair}
    open_lines = [o for o in order.lines if o.line_no not in taken]
    unpaired = [index for index, pair in enumerate(pairs) if pair is None]
    for index in unpaired:
        fits = [o for o in open_lines if _same_price(lines[index], o)]
        if len(fits) == 1 and sum(_same_price(lines[i], fits[0]) for i in unpaired) == 1:
            pairs[index] = Pairing(fits[0], "price")
    return pairs


def _order_net(order: Order) -> Decimal:
    return sum(
        ((line.quantity * line.unit_price).quantize(CENT, ROUND_HALF_UP) for line in order.lines),
        Decimal("0"),
    )


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _difference(
    severity: CheckStatus, what: str, line: int | None, ordered: object, invoiced: object
) -> dict[str, Any]:
    return {
        "severity": severity.value,
        "what": what,
        "line": line,
        "ordered": _text(ordered),
        "invoiced": _text(invoiced),
    }


def _more_or_less(invoiced: Decimal, ordered: Decimal, tolerance: Decimal) -> CheckStatus | None:
    if invoiced - ordered > tolerance:
        return CheckStatus.FAILED
    if ordered - invoiced > tolerance:
        return CheckStatus.WARNING
    return None


class _LineTable:
    """The differences, and the row per invoice line (and per order line not invoiced)."""

    def __init__(self, invoice: ParsedInvoice) -> None:
        self.differences: list[dict[str, Any]] = []
        self.rows: list[dict[str, Any]] = [
            {
                "line_no": line_no,
                "item": line.item_name,
                "order_line": None,
                "matched_by": None,
                "results": [],
                "severity": CheckStatus.PASSED.value,
                "ordered_quantity": None,
                "invoiced_quantity": str(line.quantity),
                "ordered_price": None,
                "invoiced_price": _text(line.net_price),
            }
            for line_no, line in enumerate(invoice.lines, start=1)
        ]

    def mark(self, row: dict[str, Any], result: str, severity: CheckStatus) -> None:
        row["results"].append(result)
        if row["severity"] != CheckStatus.FAILED.value:
            row["severity"] = severity.value

    def compare(self, ordered: OrderLine, group: list[tuple[int, ParsedLine]]) -> None:
        """One order line against the invoice lines paired with it."""
        for line_no, line in group:
            row = self.rows[line_no - 1]
            if line.unit_code != ordered.unit_code:
                self.differences.append(
                    _difference(
                        CheckStatus.FAILED, "unit", line_no, ordered.unit_code, line.unit_code
                    )
                )
                self.mark(row, "unit", CheckStatus.FAILED)
            if line.net_price is None:
                self.differences.append(
                    _difference(
                        CheckStatus.WARNING, UNREADABLE_PRICE, line_no, ordered.unit_price, None
                    )
                )
                self.mark(row, "price_unreadable", CheckStatus.WARNING)
            elif severity := _more_or_less(line.net_price, ordered.unit_price, TOLERANCE):
                self.differences.append(
                    _difference(severity, "unit price", line_no, ordered.unit_price, line.net_price)
                )
                self.mark(row, "price", severity)
        quantity = sum((line.quantity for _, line in group), Decimal("0"))
        if severity := _more_or_less(quantity, ordered.quantity, Decimal("0")):
            self.differences.append(
                _difference(severity, "quantity", group[0][0], ordered.quantity, quantity)
            )
            for line_no, _ in group:
                self.mark(self.rows[line_no - 1], "quantity", severity)


def _match_lines(invoice: ParsedInvoice, order: Order) -> _LineTable:
    table = _LineTable(invoice)
    groups: dict[int, list[tuple[int, ParsedLine]]] = {}
    for line_no, (line, pair) in enumerate(
        zip(invoice.lines, pair_lines(invoice.lines, order), strict=True), start=1
    ):
        row = table.rows[line_no - 1]
        if pair is None:
            table.differences.append(
                _difference(
                    CheckStatus.FAILED, "line not on the order", line_no, None, line.item_name
                )
            )
            table.mark(row, "not_on_order", CheckStatus.FAILED)
            continue
        row |= {
            "order_line": pair.ordered.line_no,
            "matched_by": pair.matched_by,
            "ordered_quantity": str(pair.ordered.quantity),
            "ordered_price": str(pair.ordered.unit_price),
        }
        groups.setdefault(pair.ordered.line_no, []).append((line_no, line))
    for ordered in order.lines:
        if group := groups.get(ordered.line_no):
            table.compare(ordered, group)
            continue
        table.differences.append(
            _difference(
                CheckStatus.WARNING,
                "ordered line not invoiced",
                ordered.line_no,
                ordered.description,
                None,
            )
        )
        table.rows.append(
            {
                "line_no": None,
                "item": ordered.description,
                "order_line": ordered.line_no,
                "matched_by": None,
                "results": ["not_invoiced"],
                "severity": CheckStatus.WARNING.value,
                "ordered_quantity": str(ordered.quantity),
                "invoiced_quantity": None,
                "ordered_price": str(ordered.unit_price),
                "invoiced_price": None,
            }
        )
    return table


def check(context: CheckContext) -> CheckResult:
    invoice = context.invoice
    reference = invoice.order_reference
    if invoice.type_code == CREDIT_NOTE_TYPE:
        return CheckResult(
            CHECK_TYPE,
            CheckStatus.SKIPPED,
            "A credit note charges nothing, so it is not matched to an order.",
            {} if reference is None else {"order_reference": reference},
        )
    if reference is None:
        return CheckResult(
            CHECK_TYPE,
            CheckStatus.WARNING,
            "The invoice has no order reference (BT-13); it cannot be matched to an order.",
            {},
        )
    order = context.order
    if order is None:
        return CheckResult(
            CHECK_TYPE,
            CheckStatus.WARNING,
            f"Order {reference} is not in the order data.",
            {"order_reference": reference},
        )

    evidence: dict[str, Any] = {
        "order_reference": reference,
        "order_id": str(order.id),
        "tolerance": str(TOLERANCE),
    }
    supplier = context.supplier
    if supplier is None or supplier.id != order.supplier_id:
        return CheckResult(
            CHECK_TYPE,
            CheckStatus.FAILED,
            f"Order {reference} belongs to another supplier than the seller of this invoice.",
            evidence,
        )

    order_net = _order_net(order)
    differences: list[dict[str, Any]] = []
    if invoice.currency != order.currency:
        differences.append(
            _difference(CheckStatus.FAILED, "currency", None, order.currency, invoice.currency)
        )
    if severity := _more_or_less(invoice.net_total, order_net, TOLERANCE):
        differences.append(_difference(severity, "net total", None, order_net, invoice.net_total))
    # A profile without lines (MINIMUM, BASIC WL) is compared by its totals only.
    table = _match_lines(invoice, order) if invoice.lines else None
    if table:
        differences.extend(table.differences)
    evidence |= {
        "ordered_net": str(order_net),
        "invoiced_net": str(invoice.net_total),
        "differences": differences,
        "lines": table.rows if table else [],
    }

    failed = [d["what"] for d in differences if d["severity"] == CheckStatus.FAILED.value]
    if failed:
        return CheckResult(
            CHECK_TYPE,
            CheckStatus.FAILED,
            f"The invoice does not match order {reference}: {', '.join(dict.fromkeys(failed))}.",
            evidence,
        )
    if differences:
        less = dict.fromkeys(d["what"] for d in differences if d["what"] != UNREADABLE_PRICE)
        messages = []
        if less:
            messages.append(
                f"The invoice charges less than order {reference} (partial delivery?): "
                f"{', '.join(less)}."
            )
        if any(d["what"] == UNREADABLE_PRICE for d in differences):
            messages.append(
                f"A unit price is not readable, so it was not compared with order {reference}."
            )
        return CheckResult(CHECK_TYPE, CheckStatus.WARNING, " ".join(messages), evidence)
    return CheckResult(
        CHECK_TYPE, CheckStatus.PASSED, f"The invoice matches order {reference}.", evidence
    )
