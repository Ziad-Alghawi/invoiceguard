"""The PO-line set (P4c, ADR-039), through the upload path, by code and without a model.

Generated XML invoices against the seed orders: clean ones (also reordered, split, reworded and
CII), a higher price, a larger and a smaller quantity, an extra line and a missing one. Each case
states the check's status and what every row of the line table must say. A *false difference* is
a result reported on a line that should have none.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from invoiceguard_evals.cii import to_cii
from invoiceguard_evals.decisions import process
from invoiceguard_evals.metrics import ratio
from invoiceguard_evals.specs import InvoiceSpec, Line, for_order
from invoiceguard_evals.ubl import to_ubl

ISSUED = date(2026, 11, 3)
PO_CHECK = "po_match"
# Paper and folders; notebooks and setup; transport and storage.
ORDER = "PO-2026-0001"
IT_ORDER = "PO-2026-0005"
TRANSPORT_ORDER = "PO-2026-0003"
# (invoice line, order line, results); no results: matched.
Row = tuple[int | None, int | None, tuple[str, ...]]
MATCHED: tuple[Row, ...] = ((1, 1, ()), (2, 2, ()))


@dataclass(frozen=True)
class PoCase:
    case_id: str
    content: bytes
    status: str
    rows: tuple[Row, ...]


def _case(
    number: str,
    name: str,
    status: str,
    rows: tuple[Row, ...],
    order: str = ORDER,
    change: Callable[[tuple[Line, ...]], tuple[Line, ...]] = lambda lines: lines,
    write: Callable[[InvoiceSpec], bytes] = to_ubl,
) -> PoCase:
    spec = for_order(f"po_{name}", order, f"PL-{number}", ISSUED)
    return PoCase(name, write(replace(spec, lines=change(spec.lines))), status, rows)


def _first(**changes: Any) -> Callable[[tuple[Line, ...]], tuple[Line, ...]]:
    return lambda lines: (replace(lines[0], **changes), *lines[1:])


def _split(lines: tuple[Line, ...]) -> tuple[Line, ...]:
    first = lines[0]
    part = Decimal("4")
    return (
        replace(first, quantity=part),
        *lines[1:],
        replace(first, quantity=first.quantity - part),
    )


def _extra(lines: tuple[Line, ...]) -> tuple[Line, ...]:
    return (*lines, Line("Versandpauschale", Decimal(1), "C62", Decimal("9.90"), Decimal(19)))


def cases() -> list[PoCase]:
    reversed_rows: tuple[Row, ...] = ((1, 2, ()), (2, 1, ()))
    return [
        _case("01", "clean", "passed", MATCHED),
        _case("02", "clean_it", "passed", MATCHED, order=IT_ORDER),
        _case("03", "clean_cii", "passed", MATCHED, order=TRANSPORT_ORDER, write=to_cii),
        _case("04", "reordered", "passed", reversed_rows, change=lambda lines: lines[::-1]),
        _case("05", "split", "passed", (*MATCHED, (3, 1, ())), change=_split),
        _case(
            "06",
            "reworded",
            "passed",
            MATCHED,
            order=IT_ORDER,
            change=_first(description="Notebook 14 Zoll 32GB RAM"),
        ),
        _case(
            "07",
            "price_higher",
            "failed",
            ((1, 1, ("price",)), (2, 2, ())),
            change=_first(price=Decimal("27.40")),
        ),
        _case(
            "08",
            "price_higher_cii",
            "failed",
            ((1, 1, ("price",)), (2, 2, ())),
            order=TRANSPORT_ORDER,
            change=_first(price=Decimal("199.00")),
            write=to_cii,
        ),
        _case(
            "09",
            "quantity_more",
            "failed",
            ((1, 1, ("quantity",)), (2, 2, ())),
            change=_first(quantity=Decimal(12)),
        ),
        _case(
            "10",
            "quantity_less",
            "warning",
            ((1, 1, ("quantity",)), (2, 2, ())),
            change=_first(quantity=Decimal(6)),
        ),
        _case(
            "11", "extra_line", "failed", (*MATCHED, (3, None, ("not_on_order",))), change=_extra
        ),
        _case(
            "12",
            "missing_line",
            "warning",
            ((1, 1, ()), (None, 2, ("not_invoiced",))),
            change=lambda lines: lines[:1],
        ),
    ]


def _false_differences(expected: tuple[Row, ...], got: tuple[Row, ...]) -> int:
    """Rows with a result where none was expected for that invoice and order line."""
    wanted = {(line, order): set(results) for line, order, results in expected}
    return sum(
        bool(set(results) - wanted.get((line, order), set())) for line, order, results in got
    )


def evaluate_po(client: TestClient, chosen: Sequence[PoCase]) -> dict[str, Any]:
    results = []
    for case in chosen:
        detail = process(client, f"po_{case.case_id}.xml", case.content)
        check = next((c for c in detail["checks"] if c["type"] == PO_CHECK), None)
        status = None if check is None else check["status"]
        got: tuple[Row, ...] = tuple(
            (row["line_no"], row["order_line"], tuple(row["results"]))
            for row in ([] if check is None else check["evidence"].get("lines", []))
        )
        results.append(
            {
                "case": case.case_id,
                "expected": case.status,
                "status": status,
                "rows": [[line, order, list(found)] for line, order, found in got],
                "clean": case.status == "passed",
                "false_differences": _false_differences(case.rows, got),
                "right": status == case.status and got == case.rows,
            }
        )
    right = sum(bool(r["right"]) for r in results)
    return {
        "summary": {
            "cases": len(results),
            "right": right,
            "accuracy": ratio(right, len(results)),
            "clean_cases": sum(bool(r["clean"]) for r in results),
            "false_differences": sum(r["false_differences"] for r in results),
        },
        "cases": results,
    }
