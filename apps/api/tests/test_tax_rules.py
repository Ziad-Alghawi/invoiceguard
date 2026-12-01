"""The tax-rule check (ADR-033): one test per required detail, the small-amount list, §13b, and
the PDF path whose schema cannot show every detail."""

from decimal import Decimal
from typing import Any

import pytest

from invoiceguard_api.checks import tax
from invoiceguard_api.checks.model import CheckContext, CheckResult, Validation, ValidationMessage
from invoiceguard_api.models import CheckStatus, SourceType
from invoiceguard_api.parsing import (
    Address,
    Exemption,
    ParsedInvoice,
    VatBreakdown,
    parse_invoice,
)
from invoiceguard_api.parsing import cii as cii_reader
from invoiceguard_api.parsing import ubl as ubl_reader
from invoiceguard_api.parsing.safe_xml import parse_xml

NOT_VALIDATED = Validation(outcome="not_applicable")
NOTE_13B = "Steuerschuldnerschaft des Leistungsempfängers"


@pytest.fixture
def clean(samples: dict[str, bytes]) -> ParsedInvoice:
    return parse_invoice(samples["ubl_xrechnung"], SourceType.XML)


def _context(invoice: ParsedInvoice) -> CheckContext:
    return CheckContext(
        invoice=invoice, validation=NOT_VALIDATED, supplier=None, order=None, other_invoices=()
    )


def _with_tax(invoice: ParsedInvoice, **update: Any) -> ParsedInvoice:
    assert invoice.tax is not None
    return invoice.model_copy(update={"tax": invoice.tax.model_copy(update=update)})


def _items(invoice: ParsedInvoice) -> list[str]:
    found, _ = tax.findings(_context(invoice))
    return [finding.item for finding in found]


def _group(invoice: ParsedInvoice, **update: Any) -> tuple[VatBreakdown, ...]:
    return tuple(group.model_copy(update=update) for group in invoice.vat_breakdown)


def _reverse_charge(invoice: ParsedInvoice, **update: Any) -> ParsedInvoice:
    """The invoice as a §13b invoice: one AE group without VAT, with the note."""
    groups = (
        VatBreakdown(
            category_code="AE",
            rate=Decimal(0),
            taxable_amount=invoice.net_total,
            tax_amount=Decimal(0),
        ),
    )
    lines = tuple(line.model_copy(update={"vat_rate": Decimal(0)}) for line in invoice.lines)
    changed = invoice.model_copy(
        update={"vat_breakdown": groups, "lines": lines, "tax_total": Decimal(0), **update}
    )
    if changed.tax is None:
        return changed
    return _with_tax(changed, exemptions=(_note("AE", NOTE_13B),))


def _note(category: str, reason: str | None = None, code: str | None = None) -> Exemption:
    return Exemption(category_code=category, reason=reason, code=code)


def test_clean_samples_pass(samples: dict[str, bytes]) -> None:
    for name in ("ubl_xrechnung", "cii_xrechnung", "ubl_fraud_iban"):
        result = tax.check(_context(parse_invoice(samples[name], SourceType.XML)))
        assert result.status is CheckStatus.PASSED, (name, result.evidence)
        assert result.evidence == {
            "regime": "full",
            "profile": "xrechnung",
            "findings": [],
            "not_readable": [],
        }


def test_a_finding_fails_the_check_with_law_and_item(clean: ParsedInvoice) -> None:
    result = tax.check(_context(_with_tax(clean, delivery_date=None)))
    assert result.status is CheckStatus.FAILED
    assert result.message == (
        "Required tax details missing or wrong (§14 Abs. 4 UStG): delivery_date. Content error: "
        "no input VAT deduction from this invoice until the supplier sends a correction."
    )
    [finding] = result.evidence["findings"]
    assert finding["item"] == "delivery_date"
    assert finding["rule"] == "§14 Abs. 4 Nr. 6 UStG"
    assert finding["error_class"] == "content"


# --- §14 Abs. 4 Nr. 1 to Nr. 8 ------------------------------------------------------------------


def test_nr1_buyer_without_street_and_seller_without_address(clean: ParsedInvoice) -> None:
    assert clean.tax is not None and clean.tax.buyer_address is not None
    buyer = clean.tax.buyer_address.model_copy(update={"line": None})
    invoice = _with_tax(clean, seller_address=None, buyer_address=buyer)
    found, _ = tax.findings(_context(invoice))
    assert [f.message for f in found] == [
        "Name or address incomplete (seller: address; buyer: street)."
    ]


def test_nr2_without_vat_id_or_tax_number_maps_br_s_02(clean: ParsedInvoice) -> None:
    invoice = clean.model_copy(update={"seller_vat_id": None})
    found, _ = tax.findings(_context(invoice))
    assert [(f.item, f.codes) for f in found] == [("tax_id", ("BR-S-02",))]


@pytest.mark.parametrize(
    "update",
    [{"seller_tax_number": "143/123/45678"}, {"seller_tax_representative_vat_id": "DE123"}],
)
def test_nr2_a_tax_number_or_representative_is_enough(
    clean: ParsedInvoice, update: dict[str, str]
) -> None:
    invoice = _with_tax(clean.model_copy(update={"seller_vat_id": None}), **update)
    assert _items(invoice) == []


def test_nr4_invoice_number_needs_digits(clean: ParsedInvoice) -> None:
    assert _items(clean.model_copy(update={"invoice_number": "Rechnungsnummer"})) == [
        "invoice_number"
    ]
    assert _items(clean.model_copy(update={"invoice_number": "RE-A1"})) == []


def test_nr5_no_lines_or_a_line_without_description(clean: ParsedInvoice) -> None:
    assert _items(clean.model_copy(update={"lines": ()})) == ["goods_or_services"]
    unnamed = (clean.lines[0].model_copy(update={"item_name": " "}), *clean.lines[1:])
    found, _ = tax.findings(_context(clean.model_copy(update={"lines": unnamed})))
    assert [f.message for f in found] == [f"Lines without a description: {unnamed[0].line_id}."]


@pytest.mark.parametrize(
    ("update", "items"),
    [
        ({"delivery_date": None}, ["delivery_date"]),
        ({"delivery_date": None, "has_period": True}, []),
        ({"delivery_date": None, "notes": ("Leistungsdatum entspricht Rechnungsdatum.",)}, []),
        ({"delivery_date": None, "notes": ("Lieferdatum = Rechnungsdatum",)}, []),
        ({"delivery_date": None, "notes": ("Lieferung erfolgt bald.",)}, ["delivery_date"]),
    ],
)
def test_nr6_delivery_date_period_or_note(
    clean: ParsedInvoice, update: dict[str, Any], items: list[str]
) -> None:
    assert _items(_with_tax(clean, **update)) == items


def test_nr7_no_breakdown_or_a_line_rate_without_group(clean: ParsedInvoice) -> None:
    assert _items(clean.model_copy(update={"vat_breakdown": ()})) == ["net_by_rate"]
    other_rate = (clean.lines[0].model_copy(update={"vat_rate": Decimal(7)}), *clean.lines[1:])
    found, _ = tax.findings(_context(clean.model_copy(update={"lines": other_rate})))
    assert [f.message for f in found] == ["No net amount for the line rate(s) 7 %."]


def test_nr8_rate_or_tax_amount_missing(clean: ParsedInvoice) -> None:
    assert _items(clean.model_copy(update={"vat_breakdown": _group(clean, rate=None)})) == [
        "rate_and_tax"
    ]
    assert _items(clean.model_copy(update={"tax_total": None})) == ["rate_and_tax"]


def test_nr8_exemption_needs_a_note(clean: ParsedInvoice) -> None:
    exempt = clean.model_copy(
        update={
            "vat_breakdown": _group(clean, category_code="E", rate=Decimal(0)),
            "tax_total": Decimal(0),
            "lines": tuple(
                line.model_copy(update={"vat_rate": Decimal(0)}) for line in clean.lines
            ),
        }
    )
    found, _ = tax.findings(_context(exempt))
    assert [(f.item, f.codes) for f in found] == [("exemption_note", ("BR-E-10",))]
    assert _items(_with_tax(exempt, exemptions=(_note("E", "Steuerfrei nach §4 Nr. 11"),))) == []


# --- §13b, §14a Abs. 5 ---------------------------------------------------------------------------


def test_reverse_charge_with_note_and_no_vat_passes(clean: ParsedInvoice) -> None:
    assert _items(_reverse_charge(clean)) == []


def test_reverse_charge_without_note(clean: ParsedInvoice) -> None:
    invoice = _reverse_charge(clean)
    bare = _with_tax(invoice, exemptions=())
    found, _ = tax.findings(_context(bare))
    assert [(f.item, f.rule, f.codes) for f in found] == [
        ("reverse_charge_note", "§14a Abs. 5 Satz 1 UStG", ("BR-AE-10",))
    ]
    # A code alone (VATEX-EU-AE) is the note too.
    coded = _with_tax(bare, exemptions=(_note("AE", code="VATEX-EU-AE"),))
    assert _items(coded) == []


def test_reverse_charge_with_vat_charged(clean: ParsedInvoice) -> None:
    invoice = _reverse_charge(clean)
    charged = invoice.model_copy(
        update={"vat_breakdown": _group(invoice, tax_amount=Decimal("10.00"))}
    )
    assert _items(charged) == ["reverse_charge_vat"]


def test_reverse_charge_without_buyer_id_maps_br_ae_02(clean: ParsedInvoice) -> None:
    invoice = _reverse_charge(clean, buyer_vat_id=None)
    found, _ = tax.findings(_context(invoice))
    assert [(f.item, f.codes) for f in found] == [("tax_id", ("BR-AE-02",))]
    assert _items(_with_tax(invoice, buyer_legal_id="HRB 12345")) == []
    no_seller = _reverse_charge(clean, seller_vat_id=None)
    assert [f.codes for f in tax.findings(_context(no_seller))[0]] == [("BR-AE-02",)]


# --- §33 UStDV -----------------------------------------------------------------------------------


def _small(clean: ParsedInvoice, gross: str = "250.00") -> ParsedInvoice:
    return clean.model_copy(update={"gross_total": Decimal(gross)})


def test_small_amount_needs_only_the_short_list(clean: ParsedInvoice) -> None:
    sparse = _with_tax(
        _small(clean).model_copy(
            update={"invoice_number": "Kasse", "seller_vat_id": None, "tax_total": None}
        ),
        buyer_address=None,
        delivery_date=None,
    )
    result = tax.check(_context(sparse))
    assert result.status is CheckStatus.PASSED
    assert result.evidence["regime"] == "small_amount"
    assert result.message == "All required tax details present (§33 UStDV)."


def test_small_amount_still_needs_seller_address_and_rate(clean: ParsedInvoice) -> None:
    invoice = _with_tax(
        _small(clean).model_copy(update={"vat_breakdown": _group(clean, rate=None)}),
        seller_address=Address(line=None, city="Berlin", post_code="10115", country="DE"),
    )
    found, _ = tax.findings(_context(invoice))
    assert [(f.item, f.rule) for f in found] == [
        ("parties", "§33 UStDV"),
        ("rate_and_tax", "§33 UStDV"),
    ]


def test_small_amount_limit_and_exclusions(clean: ParsedInvoice) -> None:
    assert tax.is_small_amount(_small(clean))
    assert not tax.is_small_amount(_small(clean, "250.01"))
    assert not tax.is_small_amount(_small(clean).model_copy(update={"currency": "USD"}))
    # §33 Satz 3: never for §13b, so the full list applies.
    reverse = _reverse_charge(_small(clean))
    assert not tax.is_small_amount(reverse)
    assert _items(_with_tax(reverse, delivery_date=None)) == ["delivery_date"]


# --- Plain PDFs ----------------------------------------------------------------------------------


def test_pdf_lists_what_it_cannot_read_and_still_checks_the_rest(clean: ParsedInvoice) -> None:
    pdf = clean.model_copy(update={"syntax": "pdf", "tax": None})
    result = tax.check(_context(pdf))
    assert result.status is CheckStatus.PASSED
    assert result.evidence["not_readable"] == [
        "delivery_date",
        "exemption_note",
        "parties",
        "reverse_charge_note",
    ]
    no_id = pdf.model_copy(update={"seller_vat_id": None, "invoice_number": "Rechnung"})
    found, not_readable = tax.findings(_context(no_id))
    assert [f.item for f in found] == ["invoice_number"]
    assert "tax_id" in not_readable
    charged = _reverse_charge(pdf).model_copy(
        update={"vat_breakdown": _group(_reverse_charge(pdf), tax_amount=Decimal(1))}
    )
    assert _items(charged) == ["reverse_charge_vat"]


# --- The readers ---------------------------------------------------------------------------------


def test_readers_give_the_tax_details(samples: dict[str, bytes]) -> None:
    ubl = parse_invoice(samples["ubl_xrechnung"], SourceType.XML).tax
    cii = parse_invoice(samples["cii_xrechnung"], SourceType.XML).tax
    for details in (ubl, cii):
        assert details is not None
        assert details.seller_address is not None and details.seller_address.city
        assert details.buyer_address is not None and details.buyer_address.post_code
        assert details.delivery_date is not None or details.has_period


def test_readers_give_the_exemption_reasons() -> None:
    ubl = """<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cac:TaxTotal><cac:TaxSubtotal><cac:TaxCategory><cbc:ID>AE</cbc:ID>
  <cbc:TaxExemptionReasonCode>VATEX-EU-AE</cbc:TaxExemptionReasonCode>
  <cbc:TaxExemptionReason>Steuerschuldnerschaft des Leistungsempfängers</cbc:TaxExemptionReason>
 </cac:TaxCategory></cac:TaxSubtotal><cac:TaxSubtotal><cac:TaxCategory><cbc:ID>S</cbc:ID>
 </cac:TaxCategory></cac:TaxSubtotal></cac:TaxTotal></Invoice>"""
    cii = """<rsm:CrossIndustryInvoice
 xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
 xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100">
 <rsm:SupplyChainTradeTransaction><ram:ApplicableHeaderTradeSettlement><ram:ApplicableTradeTax>
  <ram:ExemptionReason>Steuerschuldnerschaft des Leistungsempfängers</ram:ExemptionReason>
  <ram:CategoryCode>AE</ram:CategoryCode>
  <ram:ExemptionReasonCode>VATEX-EU-AE</ram:ExemptionReasonCode>
 </ram:ApplicableTradeTax></ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>"""
    expected = (_note("AE", NOTE_13B, "VATEX-EU-AE"),)
    assert ubl_reader.read_exemptions(parse_xml(ubl.encode())) == expected
    assert cii_reader.read_exemptions(parse_xml(cii.encode())) == expected


# --- Error classes (ADR-033) ---------------------------------------------------------------------


def _rejected(*messages: tuple[str, str, str]) -> Validation:
    return Validation(
        outcome="rejected",
        messages=tuple(
            ValidationMessage("error", code, "text of " + code, message_id)
            for message_id, code, _ in messages
        ),
    )


def _check(invoice: ParsedInvoice, validation: Validation) -> CheckResult:
    return tax.check(
        CheckContext(
            invoice=invoice, validation=validation, supplier=None, order=None, other_invoices=()
        )
    )


def test_schema_error_is_a_format_error_and_passes(clean: ParsedInvoice) -> None:
    result = _check(clean, _rejected(("val-xsd.1", "cvc-complex-type.2.4.a", "")))
    assert result.status is CheckStatus.PASSED
    [finding] = result.evidence["findings"]
    assert (finding["item"], finding["error_class"]) == ("schema", "format")
    assert "Format error: not a valid e-invoice" in result.message


def test_other_rule_is_a_business_rule_error_and_passes(clean: ParsedInvoice) -> None:
    result = _check(clean, _rejected(("val-sch.1.1", "BR-CO-26", "")))
    assert result.status is CheckStatus.PASSED
    [finding] = result.evidence["findings"]
    assert (finding["item"], finding["error_class"], finding["codes"]) == (
        "business_rule",
        "business_rule",
        ["BR-CO-26"],
    )
    assert result.message.endswith(
        "Business-rule error: input VAT is not affected; ask the supplier to correct it for "
        "next time."
    )


def test_br_s_02_joins_our_tax_id_finding_as_a_content_error(clean: ParsedInvoice) -> None:
    invoice = clean.model_copy(update={"seller_vat_id": None})
    validation = _rejected(
        ("val-sch.1.1", "BR-S-02", ""),
        ("val-sch.1.2", "BR-DE-16", ""),
        ("val-sch.1.3", "BR-CO-26", ""),
    )
    result = _check(invoice, validation)
    assert result.status is CheckStatus.FAILED
    assert [(f["item"], f["error_class"], f["codes"]) for f in result.evidence["findings"]] == [
        ("tax_id", "content", ["BR-S-02", "BR-DE-16"]),
        ("business_rule", "business_rule", ["BR-CO-26"]),
    ]


def test_a_mapped_rule_alone_becomes_a_content_error(clean: ParsedInvoice) -> None:
    result = _check(clean, _rejected(("val-sch.1.1", "BR-AE-02", "")))
    assert result.status is CheckStatus.FAILED
    [finding] = result.evidence["findings"]
    assert (finding["item"], finding["rule"], finding["error_class"]) == (
        "tax_id",
        "§14 Abs. 4 Nr. 2 UStG",
        "content",
    )


def test_on_a_small_amount_invoice_br_s_02_is_only_a_business_rule(clean: ParsedInvoice) -> None:
    small = clean.model_copy(update={"gross_total": Decimal(100), "seller_vat_id": None})
    result = _check(small, _rejected(("val-sch.1.1", "BR-S-02", "")))
    assert result.status is CheckStatus.PASSED
    assert result.evidence["findings"][0]["error_class"] == "business_rule"


def test_warnings_are_not_findings_and_many_errors_are_capped(clean: ParsedInvoice) -> None:
    validation = Validation(
        outcome="rejected",
        messages=(
            ValidationMessage("warning", "BR-DE-21", "should", "val-sch.1.1"),
            *(ValidationMessage("error", f"BR-CL-{n:02d}", "x", "val-sch.1.2") for n in range(8)),
        ),
    )
    result = _check(clean, validation)
    assert len(result.evidence["findings"]) == tax.MAX_KOSIT_FINDINGS
    assert result.evidence["kosit_errors_left_out"] == 8 - tax.MAX_KOSIT_FINDINGS


def test_every_class_has_an_input_vat_effect() -> None:
    assert set(tax.INPUT_VAT_EFFECT) == set(tax.ErrorClass)


@pytest.mark.parametrize(
    ("code", "item"),
    [
        ("BR-02", "invoice_number"),
        ("BR-08", "parties"),
        ("BR-DE-9", "parties"),
        ("BR-25", "goods_or_services"),
        ("BR-CO-18", "net_by_rate"),
        ("BR-AE-09", "reverse_charge_vat"),
        ("BR-IC-10", "exemption_note"),
        ("BR-G-10", "exemption_note"),
        ("BR-O-10", "exemption_note"),
    ],
)
def test_a_rule_for_a_required_detail_is_a_content_error(
    clean: ParsedInvoice, code: str, item: str
) -> None:
    """BMF Rn. 35a: a breach of a required detail is a content error, whoever reports it."""
    result = _check(clean, _rejected(("val-sch.1.1", code, "")))

    assert result.status is CheckStatus.FAILED
    [finding] = result.evidence["findings"]
    assert (finding["item"], finding["error_class"]) == (item, "content")


@pytest.mark.parametrize("code", ["BR-07", "BR-10", "BR-DE-8", "BR-DE-9"])
def test_buyer_rules_are_not_content_errors_on_a_small_amount(
    clean: ParsedInvoice, code: str
) -> None:
    small = clean.model_copy(update={"gross_total": Decimal("119.00")})

    result = _check(small, _rejected(("val-sch.1.1", code, "")))

    assert result.evidence["findings"][0]["error_class"] == "business_rule"


@pytest.mark.parametrize("code", ["BR-CO-14", "BR-CO-17", "BR-S-09"])
def test_tax_arithmetic_rules_stay_business_rule_errors(clean: ParsedInvoice, code: str) -> None:
    """BMF Rn. 6b names a tax amount that does not fit the rate as a business-rule error."""
    result = _check(clean, _rejected(("val-sch.1.1", code, "")))

    assert result.evidence["findings"][0]["error_class"] == "business_rule"
