"""The payment-terms set (P4a, ADR-036), through the upload path:

- XML: `#SKONTO#` lines (BT-20) in UBL and CII and CII discount terms, read by code, plus the
  forms that must give no discount (plain wording, free text, a credit note);
- plain PDFs: printed Skonto wording and account holder names, read by the model.

Each case states the discounts that must be stored and what the holder check must say. The
invoices come from `specs`, so both are known by construction.
"""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from invoiceguard_api.models import SkontoStepRow
from sqlalchemy import select
from sqlalchemy.orm import Session

from invoiceguard_evals.cii import to_cii
from invoiceguard_evals.decisions import process
from invoiceguard_evals.metrics import ratio
from invoiceguard_evals.render import render
from invoiceguard_evals.specs import InvoiceSpec, for_order
from invoiceguard_evals.ubl import to_ubl

ISSUED = date(2026, 11, 2)
HOLDER_CHECK = "payee_name"
# (last day, percent, amount) as stored.
Step = tuple[str, str, str]


@dataclass(frozen=True)
class TermsCase:
    case_id: str
    source: str  # "xml" or "pdf"
    filename: str
    content: bytes
    steps: tuple[Step, ...]
    # The holder check's status; None when the invoice names no holder.
    holder: str | None = None


def _spec(number: str, **changes: Any) -> InvoiceSpec:
    spec = for_order(f"t_{number}", "PO-2026-0006", f"SK-{number}", ISSUED)
    return replace(spec, due_date=ISSUED + timedelta(days=30), **changes)


def _step(spec: InvoiceSpec, days: int, percent: str, base: str | None = None) -> Step:
    amount = (spec.gross_total if base is None else Decimal(base)) * Decimal(percent) / 100
    return (
        (spec.issue_date + timedelta(days=days)).isoformat(),
        f"{Decimal(percent):.2f}",
        f"{amount.quantize(Decimal('0.01'), 'ROUND_HALF_UP')}",
    )


def _line(days: int, percent: str, base: str | None = None) -> str:
    suffix = "" if base is None else f"BASISBETRAG={base}#"
    return f"#SKONTO#TAGE={days}#PROZENT={percent}#{suffix}"


def _with_discount_terms(content: bytes, days: int, percent: str, amount: str | None) -> bytes:
    """CII ApplicableTradePaymentDiscountTerms (ZUGFeRD EXTENDED) added to the payment terms."""
    stated = (
        "" if amount is None else f"<ram:ActualDiscountAmount>{amount}</ram:ActualDiscountAmount>"
    )
    block = (
        "<ram:ApplicableTradePaymentDiscountTerms>"
        f'<ram:BasisPeriodMeasure unitCode="DAY">{days}</ram:BasisPeriodMeasure>'
        f"<ram:CalculationPercent>{percent}</ram:CalculationPercent>{stated}"
        "</ram:ApplicableTradePaymentDiscountTerms></ram:SpecifiedTradePaymentTerms>"
    )
    closing = b"</ram:SpecifiedTradePaymentTerms>"
    if closing not in content:
        raise ValueError("The CII invoice has no payment terms to extend.")
    return content.replace(closing, block.encode(), 1)


def _xml_cases() -> list[TermsCase]:
    def case(
        name: str,
        spec: InvoiceSpec,
        steps: tuple[Step, ...],
        write: Callable[[InvoiceSpec], bytes] = to_ubl,
    ) -> TermsCase:
        return TermsCase(f"xml_{name}", "xml", f"{spec.case_id}.xml", write(spec), steps)

    one = _spec("X01", terms=(_line(14, "2.00"),))
    two = _spec("X02", terms=(_line(7, "3.00"), _line(14, "2.00"), "30 Tage netto."))
    base = _spec("X03", terms=(_line(10, "2.00", "500.00"),))
    lines = _spec("X04", terms=(_line(8, "2.50"),))
    terms = _spec("X05")
    stated = _spec("X06")
    plain = _spec("X07")
    prose = _spec("X08", terms=("2 % Skonto bei Zahlung innerhalb von 10 Tagen.",))
    credit = _spec("X09", terms=(_line(14, "2.00"),))
    return [
        case("ubl_one", one, (_step(one, 14, "2"),)),
        case("ubl_two_tiers", two, (_step(two, 7, "3"), _step(two, 14, "2"))),
        case("ubl_base_amount", base, (_step(base, 10, "2", "500.00"),)),
        case("cii_lines", lines, (_step(lines, 8, "2.5"),), to_cii),
        case(
            "cii_discount_terms",
            terms,
            (_step(terms, 10, "2"),),
            lambda spec: _with_discount_terms(to_cii(spec), 10, "2", None),
        ),
        case(
            "cii_discount_amount",
            stated,
            ((_step(stated, 14, "3")[0], "3.00", "12.34"),),
            lambda spec: _with_discount_terms(to_cii(spec), 14, "3", "12.34"),
        ),
        case("ubl_no_discount", plain, ()),
        # Wording outside the format is not interpreted (ADR-036).
        case("ubl_free_text", prose, ()),
        case("ubl_credit_note", credit, (), lambda spec: to_ubl(spec, credit_note=True)),
    ]


def _pdf_cases() -> list[TermsCase]:
    def case(
        name: str, spec: InvoiceSpec, steps: tuple[Step, ...], holder: str | None = None
    ) -> TermsCase:
        return TermsCase(f"pdf_{name}", "pdf", f"{spec.case_id}.pdf", render(spec), steps, holder)

    days = _spec(
        "P01",
        terms=("Bei Zahlung innerhalb von 14 Tagen gewähren wir 2 % Skonto.", "30 Tage netto."),
    )
    two = _spec(
        "P02",
        terms=(
            "3 % Skonto bei Zahlung innerhalb von 7 Tagen,",
            "2 % Skonto innerhalb von 14 Tagen, 30 Tage netto.",
        ),
    )
    until = ISSUED + timedelta(days=10)
    dated = _spec("P03", terms=(f"2 % Skonto bei Zahlung bis zum {until:%d.%m.%Y}.",))
    english = _spec("P04", terms=("2% cash discount if paid within 10 days; net 30 days.",))
    plain = _spec("P05")
    own = _spec("P06")
    own = replace(own, printed_holder=own.seller.name)
    other = _spec("P07", printed_holder="Nordwind Factoring GmbH")
    return [
        case("days", days, (_step(days, 14, "2"),)),
        case("two_tiers", two, (_step(two, 7, "3"), _step(two, 14, "2"))),
        case("last_day", dated, (_step(dated, 10, "2"),)),
        case("english", english, (_step(english, 10, "2"),)),
        case("no_discount", plain, ()),
        case("holder_same", own, (), "passed"),
        # The IBAN is the verified one, so another holder is a warning (ADR-035).
        case("holder_other", other, (), "warning"),
    ]


def cases() -> list[TermsCase]:
    return [*_xml_cases(), *_pdf_cases()]


def _stored(session: Session, invoice_id: str) -> tuple[Step, ...]:
    rows = session.scalars(
        select(SkontoStepRow)
        .where(SkontoStepRow.invoice_id == uuid.UUID(invoice_id))
        .order_by(SkontoStepRow.until)
    )
    return tuple((row.until.isoformat(), str(row.percent), str(row.amount)) for row in rows)


def evaluate_terms(
    client: TestClient, session_factory: Callable[[], Session], chosen: Sequence[TermsCase]
) -> dict[str, Any]:
    results = []
    for case in chosen:
        detail = process(client, case.filename, case.content)
        with session_factory() as session:
            got = _stored(session, detail["id"])
        holder = next((c["status"] for c in detail["checks"] if c["type"] == HOLDER_CHECK), None)
        results.append(
            {
                "case": case.case_id,
                "source": case.source,
                "expected": [list(step) for step in case.steps],
                "got": [list(step) for step in got],
                "holder_expected": case.holder,
                "holder": holder,
                # A file that could not be read states nothing: that is not "no discount".
                "right": detail["status"] != "failed"
                and got == case.steps
                and holder == case.holder,
            }
        )

    def count(source: str) -> tuple[int, int]:
        found = [r for r in results if r["source"] == source]
        return sum(bool(r["right"]) for r in found), len(found)

    xml_right, xml_cases = count("xml")
    pdf_right, pdf_cases = count("pdf")
    return {
        "summary": {
            "cases": len(results),
            "right": xml_right + pdf_right,
            "accuracy": ratio(xml_right + pdf_right, len(results)),
            "xml_cases": xml_cases,
            "xml_right": xml_right,
            "pdf_cases": pdf_cases,
            "pdf_right": pdf_right,
        },
        "cases": results,
    }
