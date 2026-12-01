"""UBL 2.1 Invoice and CreditNote reader (XRechnung UBL).

One explicit path per EN 16931 business term (ADR-005).
"""

from dataclasses import dataclass
from decimal import Decimal

from lxml import etree

from invoiceguard_api.parsing.model import (
    Address,
    Exemption,
    ParsedInvoice,
    ParsedLine,
    TaxDetails,
    VatBreakdown,
)
from invoiceguard_api.parsing.payment_terms import parse_skonto_lines
from invoiceguard_api.parsing.profile import detect_profile
from invoiceguard_api.parsing.values import (
    ValueReader,
    first_payee_iban,
    iso_date,
    payee_names,
    to_decimal,
)

INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
ROOT_TAG = f"{{{INVOICE_NS}}}Invoice"
CREDIT_NOTE_TAG = "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote"


@dataclass(frozen=True)
class _Document:
    """The element names in which a CreditNote differs from an Invoice."""

    type_code: str
    line: str
    quantity: str
    due_date: str


_INVOICE = _Document(
    "cbc:InvoiceTypeCode", "cac:InvoiceLine", "cbc:InvoicedQuantity", "cbc:DueDate"
)
# A CreditNote has no DueDate of its own; it sits with the payment means.
_CREDIT_NOTE = _Document(
    "cbc:CreditNoteTypeCode",
    "cac:CreditNoteLine",
    "cbc:CreditedQuantity",
    "cac:PaymentMeans/cbc:PaymentDueDate",
)

_read = ValueReader(
    {
        "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    }
)

_SELLER = "cac:AccountingSupplierParty/cac:Party"
_BUYER = "cac:AccountingCustomerParty/cac:Party"
_TOTALS = "cac:LegalMonetaryTotal"
_NAME = "cac:PartyLegalEntity/cbc:RegistrationName"
_VAT_ID = "cac:PartyTaxScheme[cac:TaxScheme/cbc:ID='VAT']/cbc:CompanyID"
# BT-32: a PartyTaxScheme whose scheme is not VAT (XRechnung uses "FC").
_TAX_NUMBER = "cac:PartyTaxScheme[not(cac:TaxScheme/cbc:ID='VAT')]/cbc:CompanyID"
_PERIOD = "cac:InvoicePeriod[cbc:StartDate or cbc:EndDate]"


def _tax_total(root: etree._Element, currency: str) -> Decimal | None:
    # BT-110 is the TaxTotal in the invoice currency; a second one may give BT-111.
    for amount in _read.nodes(root, "cac:TaxTotal/cbc:TaxAmount"):
        if amount.get("currencyID", currency) == currency and amount.text:
            return to_decimal(amount.text.strip(), "BT-110")
    return None


def _vat_breakdown(node: etree._Element) -> VatBreakdown:
    return VatBreakdown(
        category_code=_read.required_text(node, "cac:TaxCategory/cbc:ID", "BT-118"),
        rate=_read.decimal(node, "cac:TaxCategory/cbc:Percent", "BT-119"),
        taxable_amount=_read.required_decimal(node, "cbc:TaxableAmount", "BT-116"),
        tax_amount=_read.required_decimal(node, "cbc:TaxAmount", "BT-117"),
    )


def read_exemptions(root: etree._Element) -> tuple[Exemption, ...]:
    found = []
    for group in _read.nodes(root, "cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory"):
        reason = _read.text(group, "cbc:TaxExemptionReason")
        code = _read.text(group, "cbc:TaxExemptionReasonCode")
        if reason or code:
            category = _read.required_text(group, "cbc:ID", "BT-118")
            found.append(Exemption(category_code=category, reason=reason, code=code))
    return tuple(found)


def _address(root: etree._Element, party: str) -> Address | None:
    found = _read.nodes(root, f"{party}/cac:PostalAddress")
    if not found:
        return None
    address = found[0]
    return Address(
        line=_read.text(address, "cbc:StreetName"),
        city=_read.text(address, "cbc:CityName"),
        post_code=_read.text(address, "cbc:PostalZone"),
        country=_read.text(address, "cac:Country/cbc:IdentificationCode"),
    )


def _tax_details(root: etree._Element, document: _Document) -> TaxDetails:
    delivery = _read.text(root, "cac:Delivery/cbc:ActualDeliveryDate")
    return TaxDetails(
        seller_address=_address(root, _SELLER),
        buyer_address=_address(root, _BUYER),
        seller_tax_number=_read.text(root, f"{_SELLER}/{_TAX_NUMBER}"),
        seller_tax_representative_vat_id=_read.text(
            root, "cac:TaxRepresentativeParty/cac:PartyTaxScheme/cbc:CompanyID"
        ),
        buyer_legal_id=_read.text(root, f"{_BUYER}/cac:PartyLegalEntity/cbc:CompanyID"),
        delivery_date=None if delivery is None else iso_date(delivery, "BT-72"),
        has_period=bool(
            _read.nodes(root, _PERIOD) or _read.nodes(root, f"{document.line}/{_PERIOD}")
        ),
        notes=tuple(_read.texts(root, "cbc:Note")),
        exemptions=read_exemptions(root),
    )


def _line(node: etree._Element, quantity: str) -> ParsedLine:
    return ParsedLine(
        line_id=_read.required_text(node, "cbc:ID", "BT-126"),
        item_name=_read.required_text(node, "cac:Item/cbc:Name", "BT-153"),
        quantity=_read.required_decimal(node, quantity, "BT-129"),
        unit_code=_read.required_attribute(node, quantity, "unitCode", "BT-130"),
        net_price=_read.required_decimal(node, "cac:Price/cbc:PriceAmount", "BT-146"),
        net_amount=_read.required_decimal(node, "cbc:LineExtensionAmount", "BT-131"),
        vat_rate=_read.decimal(node, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent", "BT-152"),
        order_line_reference=_read.text(node, "cac:OrderLineReference/cbc:LineID"),
        seller_item_id=_read.text(node, "cac:Item/cac:SellersItemIdentification/cbc:ID"),
        buyer_item_id=_read.text(node, "cac:Item/cac:BuyersItemIdentification/cbc:ID"),
    )


def read(root: etree._Element) -> ParsedInvoice:
    document = _CREDIT_NOTE if root.tag == CREDIT_NOTE_TAG else _INVOICE
    currency = _read.required_text(root, "cbc:DocumentCurrencyCode", "BT-5")
    due_date = _read.text(root, document.due_date)
    # Direct debit (code 59) carries the buyer's account in PaymentMandate, not here (BT-91).
    payee_iban, warnings = first_payee_iban(
        _read.texts(root, "cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID")
    )
    return ParsedInvoice(
        syntax="ubl",
        invoice_number=_read.required_text(root, "cbc:ID", "BT-1"),
        issue_date=iso_date(_read.required_text(root, "cbc:IssueDate", "BT-2"), "BT-2"),
        type_code=_read.required_text(root, document.type_code, "BT-3"),
        currency=currency,
        due_date=None if due_date is None else iso_date(due_date, "BT-9"),
        seller_name=_read.required_text(root, f"{_SELLER}/{_NAME}", "BT-27"),
        seller_vat_id=_read.text(root, f"{_SELLER}/{_VAT_ID}"),
        buyer_name=_read.required_text(root, f"{_BUYER}/{_NAME}", "BT-44"),
        buyer_vat_id=_read.text(root, f"{_BUYER}/{_VAT_ID}"),
        payee_iban=payee_iban,
        order_reference=_read.text(root, "cac:OrderReference/cbc:ID"),
        line_total=_read.decimal(root, f"{_TOTALS}/cbc:LineExtensionAmount", "BT-106"),
        allowance_total=_read.decimal(root, f"{_TOTALS}/cbc:AllowanceTotalAmount", "BT-107"),
        charge_total=_read.decimal(root, f"{_TOTALS}/cbc:ChargeTotalAmount", "BT-108"),
        net_total=_read.required_decimal(root, f"{_TOTALS}/cbc:TaxExclusiveAmount", "BT-109"),
        tax_total=_tax_total(root, currency),
        gross_total=_read.required_decimal(root, f"{_TOTALS}/cbc:TaxInclusiveAmount", "BT-112"),
        amount_due=_read.required_decimal(root, f"{_TOTALS}/cbc:PayableAmount", "BT-115"),
        lines=tuple(_line(line, document.quantity) for line in _read.nodes(root, document.line)),
        # Only the TaxTotal in the invoice currency has the breakdown (BG-23).
        vat_breakdown=tuple(
            _vat_breakdown(group) for group in _read.nodes(root, "cac:TaxTotal/cac:TaxSubtotal")
        ),
        warnings=warnings,
        payee_names=payee_names(
            _read.texts(root, "cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:Name"),
            _read.texts(root, "cac:PayeeParty/cac:PartyName/cbc:Name"),
        ),
        tax=_tax_details(root, document),
        profile=detect_profile(_read.text(root, "cbc:CustomizationID")),
        skonto=parse_skonto_lines(_read.texts(root, "cac:PaymentTerms/cbc:Note")),
    )
