"""The tax-fault set (P3a, ADR-033): one case per required detail of §14 Abs. 4 UStG, a small-amount
invoice (§33 UStDV), §13b, BR-AE-02 and BR-S-02, plus clean controls and one format and one
business-rule error.

Each case is the clean UBL twin of a generated spec (`specs.CLEAN`) with one change made in the
XML, so the expected finding is known by construction. It runs through the api's real code: the
reader, the KoSIT validator (required: the error classes depend on its report) and the tax-rule
check. No model, no database.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any

from invoiceguard_api.checks.kosit import KositValidator
from invoiceguard_api.checks.model import CheckContext
from invoiceguard_api.checks.tax import ErrorClass, check, classify_kosit
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import ParseError, read_invoice_xml
from invoiceguard_api.parsing.safe_xml import parse_xml
from lxml import etree

from invoiceguard_evals.specs import CLEAN, Line
from invoiceguard_evals.ubl import CAC, CBC, to_ubl

Change = Callable[[etree._Element], None]
BASE = CLEAN[0]
NOTE_13B = ("VATEX-EU-AE", "Steuerschuldnerschaft des Leistungsempfängers")
NOTE_EXEMPT = ("VATEX-EU-132", "Steuerfrei nach §4 Nr. 11 UStG")
SMALL = replace(
    BASE,
    case_id="tax_small",
    lines=(Line("Kugelschreiber, blau", Decimal(10), "C62", Decimal("2.00"), Decimal(19)),),
)


class TaxEvalError(Exception):
    """The KoSIT validator is not reachable."""


@dataclass(frozen=True)
class TaxCase:
    case_id: str
    # The §14 item or rule the case is about, for the report.
    about: str
    change: Change
    # The items with a content error the check must find; empty for a clean invoice.
    content: frozenset[str] = frozenset()
    # Further error classes the findings must include (from KoSIT's report).
    classes: frozenset[ErrorClass] = frozenset()
    # A required term the reader must refuse the file for (BT code), instead of checking it.
    refused: str | None = None
    small: bool = False


def _all(root: etree._Element, path: str) -> list[etree._Element]:
    found = root.xpath(path, namespaces={"cac": CAC, "cbc": CBC})
    assert isinstance(found, list)
    return [node for node in found if isinstance(node, etree._Element)]


def _remove(path: str) -> Change:
    def change(root: etree._Element) -> None:
        nodes = _all(root, path)
        assert nodes, path
        for node in nodes:
            parent = node.getparent()
            assert parent is not None
            parent.remove(node)

    return change


def _set_text(path: str, text: str) -> Change:
    def change(root: etree._Element) -> None:
        nodes = _all(root, path)
        assert nodes, path
        for node in nodes:
            node.text = text

    return change


def _category(code: str, *, note: tuple[str, str] | None = None, keep_vat: bool = False) -> Change:
    """Every VAT category becomes `code`; without `keep_vat` the rate and tax become 0 and the
    gross total the net total (exempt, reverse charge). `note` adds BT-121 and BT-120 (code,
    text) to the breakdown groups."""

    def change(root: etree._Element) -> None:
        for category in _all(root, "//cac:TaxCategory | //cac:ClassifiedTaxCategory"):
            _all(category, "cbc:ID")[0].text = code
            if not keep_vat:
                _all(category, "cbc:Percent")[0].text = "0"
            if note is not None and category.tag == f"{{{CAC}}}TaxCategory":
                scheme = _all(category, "cac:TaxScheme")[0]
                for name, text in zip(
                    ("TaxExemptionReasonCode", "TaxExemptionReason"), note, strict=True
                ):
                    element = etree.Element(f"{{{CBC}}}{name}")
                    element.text = text
                    scheme.addprevious(element)
        if keep_vat:
            return
        for amount in _all(root, "cac:TaxTotal/cbc:TaxAmount | //cac:TaxSubtotal/cbc:TaxAmount"):
            amount.text = "0.00"
        net = _all(root, "cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount")[0].text
        for name in ("TaxInclusiveAmount", "PayableAmount"):
            _all(root, f"cac:LegalMonetaryTotal/cbc:{name}")[0].text = net

    return change


def _both(*changes: Change) -> Change:
    def change(root: etree._Element) -> None:
        for each in changes:
            each(root)

    return change


def _nothing(root: etree._Element) -> None:
    """The clean invoice as generated."""


SELLER = "cac:AccountingSupplierParty/cac:Party"
BUYER = "cac:AccountingCustomerParty/cac:Party"
CONTENT = ErrorClass.CONTENT

CASES = (
    TaxCase("clean", "clean invoice", _nothing),
    TaxCase(
        "small_amount",
        "§33 UStDV: up to €250 without buyer address, delivery date or tax number",
        _both(
            _remove(f"{BUYER}/cac:PostalAddress/cbc:StreetName"),
            _remove("cac:Delivery"),
            _remove(f"{SELLER}/cac:PartyTaxScheme"),
        ),
        classes=frozenset({ErrorClass.BUSINESS_RULE}),
        small=True,
    ),
    TaxCase(
        "small_amount_no_seller_street",
        "§33 UStDV: the supplier's address is still required",
        _remove(f"{SELLER}/cac:PostalAddress/cbc:StreetName"),
        content=frozenset({"parties"}),
        small=True,
    ),
    TaxCase(
        "nr1_buyer_address",
        "§14 Abs. 4 Nr. 1: full address of the buyer",
        _remove(f"{BUYER}/cac:PostalAddress/cbc:StreetName"),
        content=frozenset({"parties"}),
    ),
    TaxCase(
        "nr2_br_s_02",
        "§14 Abs. 4 Nr. 2, BR-S-02: tax number or VAT ID of the seller",
        _remove(f"{SELLER}/cac:PartyTaxScheme"),
        content=frozenset({"tax_id"}),
    ),
    TaxCase(
        "nr3_issue_date",
        "§14 Abs. 4 Nr. 3: issue date",
        _remove("cbc:IssueDate"),
        classes=frozenset({ErrorClass.FORMAT}),
        refused="BT-2",
    ),
    TaxCase(
        "nr4_invoice_number",
        "§14 Abs. 4 Nr. 4: invoice number with a series of numbers",
        _set_text("cbc:ID", "Rechnungsnummer"),
        content=frozenset({"invoice_number"}),
    ),
    TaxCase(
        "nr5_goods",
        "§14 Abs. 4 Nr. 5: quantity and kind of the goods",
        _remove("cac:InvoiceLine"),
        content=frozenset({"goods_or_services"}),
        classes=frozenset({ErrorClass.FORMAT}),
    ),
    TaxCase(
        "nr6_delivery_date",
        "§14 Abs. 4 Nr. 6: time of the supply",
        _remove("cac:Delivery"),
        content=frozenset({"delivery_date"}),
    ),
    TaxCase(
        "nr7_net_by_rate",
        "§14 Abs. 4 Nr. 7: net amount by rate",
        _remove("cac:TaxTotal/cac:TaxSubtotal"),
        content=frozenset({"net_by_rate"}),
    ),
    TaxCase(
        "nr8_rate",
        "§14 Abs. 4 Nr. 8: rate and tax amount",
        _remove("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory/cbc:Percent"),
        content=frozenset({"rate_and_tax"}),
    ),
    TaxCase(
        "nr8_exemption_note",
        "§14 Abs. 4 Nr. 8: note on the exemption",
        _category("E"),
        content=frozenset({"exemption_note"}),
    ),
    TaxCase("clean_exempt", "exempt with its note", _category("E", note=NOTE_EXEMPT)),
    TaxCase(
        "p13b_note",
        "§13b, §14a Abs. 5: the note Steuerschuldnerschaft des Leistungsempfängers",
        _category("AE"),
        content=frozenset({"reverse_charge_note"}),
    ),
    TaxCase(
        "p13b_vat_charged",
        "§13b, §14a Abs. 5: no VAT under reverse charge",
        _category("AE", note=NOTE_13B, keep_vat=True),
        content=frozenset({"reverse_charge_vat"}),
    ),
    TaxCase(
        "br_ae_02",
        "BR-AE-02: reverse charge without the buyer's VAT ID",
        _both(_category("AE", note=NOTE_13B), _remove(f"{BUYER}/cac:PartyTaxScheme")),
        content=frozenset({"tax_id"}),
    ),
    TaxCase(
        "clean_reverse_charge", "§13b with the note and no VAT", _category("AE", note=NOTE_13B)
    ),
    TaxCase(
        "format_error",
        "an element the schema does not allow: a format error, no content error",
        lambda root: _all(root, "cbc:InvoiceTypeCode")[0].addprevious(
            etree.Element(f"{{{CBC}}}UnknownElement")
        ),
        classes=frozenset({ErrorClass.FORMAT}),
    ),
    TaxCase(
        "business_rule_error",
        "BR-DE-15 (no buyer reference): a business-rule error, no content error",
        _remove("cbc:BuyerReference"),
        classes=frozenset({ErrorClass.BUSINESS_RULE}),
    ),
)


def case_xml(case: TaxCase) -> bytes:
    root = parse_xml(to_ubl(SMALL if case.small else BASE))
    case.change(root)
    return bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))


@dataclass
class TaxOutcome:
    case: TaxCase
    status: str
    content: frozenset[str]
    classes: frozenset[ErrorClass]
    refused_for: str | None = None
    findings: list[dict[str, Any]] = field(default_factory=list)

    @property
    def correct(self) -> bool:
        if self.case.refused is not None:
            return (
                self.refused_for is not None
                and self.case.refused in self.refused_for
                and self.case.classes <= self.classes
            )
        return self.content == self.case.content and self.case.classes <= self.classes

    @property
    def clean(self) -> bool:
        return not self.case.content and self.case.refused is None


def run_case(case: TaxCase, validator: KositValidator) -> TaxOutcome:
    xml = case_xml(case)
    validation = validator.validate(xml)
    if validation.outcome == "unavailable":
        raise TaxEvalError(f"The tax-fault set needs the KoSIT validator: {validation.reason}")
    try:
        invoice = read_invoice_xml(xml)
    except ParseError as error:
        # The reader refuses the file (status `failed` in the app); KoSIT's report still classes it.
        findings, _ = classify_kosit(validation, [], small=False)
        return TaxOutcome(
            case,
            "failed",
            frozenset(),
            frozenset(f.error_class for f in findings),
            refused_for=str(error),
        )
    result = check(CheckContext(invoice, validation, None, None, ()))
    found = result.evidence["findings"]
    return TaxOutcome(
        case,
        result.status.value,
        frozenset(f["item"] for f in found if f["error_class"] == CONTENT),
        frozenset(ErrorClass(f["error_class"]) for f in found),
        findings=found,
    )


def evaluate_tax(validator: KositValidator) -> dict[str, Any]:
    outcomes = [run_case(case, validator) for case in CASES]
    clean = [o for o in outcomes if o.clean]
    return {
        "summary": {
            "cases": len(outcomes),
            "correct": sum(o.correct for o in outcomes),
            "accuracy": sum(o.correct for o in outcomes) / len(outcomes),
            "clean_cases": len(clean),
            "clean_blocked": sum(o.status == CheckStatus.FAILED.value for o in clean),
        },
        "cases": [
            {
                "case": o.case.case_id,
                "about": o.case.about,
                "expected_content": sorted(o.case.content),
                "expected_classes": sorted(o.case.classes),
                "refused": o.case.refused,
                "status": o.status,
                "content": sorted(o.content),
                "classes": sorted(o.classes),
                "correct": o.correct,
            }
            for o in outcomes
        ],
    }
