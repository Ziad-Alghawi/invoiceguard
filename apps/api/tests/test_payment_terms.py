"""Payment terms by code (ADR-036): `#SKONTO#` lines, CII discount terms, their worth in money
and what is stored."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from conftest import FIXTURES, FinishedInvoice
from invoiceguard_api.models import SkontoStepRow
from invoiceguard_api.parsing import ParsedInvoice, read_invoice_xml
from invoiceguard_api.parsing.model import SkontoTerm
from invoiceguard_api.parsing.payment_terms import (
    SkontoStep,
    parse_skonto_lines,
    skonto_steps,
)

DEMO = FIXTURES.parents[1] / "src" / "invoiceguard_api" / "demo_invoices"


def demo_xml() -> tuple[str, bytes]:
    path = sorted(DEMO.glob("01*.xml"))[0]
    return path.name, path.read_bytes()


def test_skonto_lines_are_read_and_other_text_ignored() -> None:
    text = (
        "Zahlbar innerhalb von 30 Tagen.\n"
        "#SKONTO#TAGE=7#PROZENT=3.00#\n"
        "  #SKONTO#TAGE=14#PROZENT=2.25#BASISBETRAG=1000.00#  \n"
    )

    first, second = parse_skonto_lines([text])

    assert (first.days, first.percent, first.base_amount) == (7, Decimal("3.00"), None)
    assert (second.days, second.base_amount) == (14, Decimal("1000.00"))


@pytest.mark.parametrize(
    "line",
    [
        "#SKONTO#TAGE=7#PROZENT=3#",
        "#SKONTO#TAGE=-7#PROZENT=3.00#",
        "#SKONTO#TAGE=7#PROZENT=3,00#",
        "#SKONTO#TAGE=7#PROZENT=3.00",
        "2 % Skonto bei Zahlung in 7 Tagen",
    ],
)
def test_a_line_outside_the_format_is_not_a_discount(line: str) -> None:
    assert parse_skonto_lines([line]) == ()


def invoice_with(*terms: SkontoTerm, type_code: str = "380") -> ParsedInvoice:
    parsed = read_invoice_xml(demo_xml()[1])
    return parsed.model_copy(
        update={
            "issue_date": date(2026, 11, 1),
            "amount_due": Decimal("1190.00"),
            "skonto": terms,
            "type_code": type_code,
        }
    )


def test_steps_are_dated_from_the_issue_date_and_worth_money() -> None:
    invoice = invoice_with(
        SkontoTerm(percent=Decimal("2.00"), days=14, base_amount=Decimal("1000.00")),
        SkontoTerm(percent=Decimal("3"), days=7),
    )

    assert skonto_steps(invoice) == [
        SkontoStep(date(2026, 11, 8), Decimal("3.00"), Decimal("35.70")),
        SkontoStep(date(2026, 11, 15), Decimal("2.00"), Decimal("20.00")),
    ]


def test_a_stated_day_and_amount_win_over_the_computed_ones() -> None:
    invoice = invoice_with(
        SkontoTerm(percent=Decimal("2"), until=date(2026, 11, 20), amount=Decimal("23.50"))
    )

    assert skonto_steps(invoice) == [
        SkontoStep(date(2026, 11, 20), Decimal("2.00"), Decimal("23.50"))
    ]


@pytest.mark.parametrize(
    "term",
    [
        SkontoTerm(percent=Decimal("0.00"), days=7),
        SkontoTerm(percent=Decimal("100"), days=7),
        SkontoTerm(percent=Decimal("2"), days=100_000),
        SkontoTerm(percent=Decimal("2")),
        SkontoTerm(percent=Decimal("2"), until=date(2026, 10, 1)),
        SkontoTerm(percent=Decimal("2"), days=7, amount=Decimal("5000")),
    ],
)
def test_a_broken_term_is_left_out(term: SkontoTerm) -> None:
    assert skonto_steps(invoice_with(term)) == []


def test_a_credit_note_has_no_discount() -> None:
    term = SkontoTerm(percent=Decimal("2"), days=7)

    assert skonto_steps(invoice_with(term, type_code="381")) == []


def with_skonto(content: bytes) -> bytes:
    """The demo invoice with an XRechnung Skonto line in its payment terms (BT-20)."""
    changed = content.replace(
        b"ohne Abzug.</cbc:Note>", b"ohne Abzug.\n#SKONTO#TAGE=10#PROZENT=2.00#\n</cbc:Note>"
    )
    assert changed != content
    return changed


def test_ubl_payment_terms_note() -> None:
    terms = read_invoice_xml(with_skonto(demo_xml()[1])).skonto

    assert [(t.days, t.percent) for t in terms] == [(10, Decimal("2.00"))]


CII = """<rsm:CrossIndustryInvoice
 xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
 xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
 xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
 <rsm:ExchangedDocument><ram:ID>R-1</ram:ID><ram:TypeCode>380</ram:TypeCode>
  <ram:IssueDateTime><udt:DateTimeString format="102">20261101</udt:DateTimeString>
  </ram:IssueDateTime></rsm:ExchangedDocument>
 <rsm:SupplyChainTradeTransaction>
  <ram:ApplicableHeaderTradeAgreement>
   <ram:SellerTradeParty><ram:Name>Seller GmbH</ram:Name></ram:SellerTradeParty>
   <ram:BuyerTradeParty><ram:Name>Buyer GmbH</ram:Name></ram:BuyerTradeParty>
  </ram:ApplicableHeaderTradeAgreement>
  <ram:ApplicableHeaderTradeSettlement>
   <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
   <ram:SpecifiedTradePaymentTerms>
    <ram:ApplicableTradePaymentDiscountTerms>
     <ram:BasisDateTime><udt:DateTimeString format="102">20261103</udt:DateTimeString>
     </ram:BasisDateTime>
     <ram:BasisPeriodMeasure unitCode="DAY">10</ram:BasisPeriodMeasure>
     <ram:BasisAmount>1000.00</ram:BasisAmount>
     <ram:CalculationPercent>2</ram:CalculationPercent>
    </ram:ApplicableTradePaymentDiscountTerms>
    <ram:ApplicableTradePaymentDiscountTerms>
     <ram:BasisPeriodMeasure unitCode="MON">1</ram:BasisPeriodMeasure>
     <ram:CalculationPercent>1</ram:CalculationPercent>
    </ram:ApplicableTradePaymentDiscountTerms>
   </ram:SpecifiedTradePaymentTerms>
   <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    <ram:TaxBasisTotalAmount>1000.00</ram:TaxBasisTotalAmount>
    <ram:GrandTotalAmount>1190.00</ram:GrandTotalAmount>
    <ram:DuePayableAmount>1190.00</ram:DuePayableAmount>
   </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
  </ram:ApplicableHeaderTradeSettlement>
 </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>"""


def test_cii_discount_terms_in_days_only() -> None:
    assert skonto_steps(read_invoice_xml(CII.encode())) == [
        SkontoStep(date(2026, 11, 13), Decimal("2.00"), Decimal("20.00"))
    ]


def test_processing_stores_the_discounts(
    client: TestClient, engine: Engine, seeded: None, finished: FinishedInvoice
) -> None:
    name, content = demo_xml()
    upload = client.post("/invoices", files={"file": (name, with_skonto(content))})
    assert upload.status_code == 202, upload.text

    invoice = finished(upload.headers["Location"])

    with Session(engine) as session:
        rows = session.scalars(select(SkontoStepRow)).all()
        assert [(str(row.invoice_id), row.percent) for row in rows] == [
            (invoice["id"], Decimal("2.00"))
        ]
