"""UN/CEFACT CII reader: XRechnung CII and ZUGFeRD 2.x / Factur-X (all profiles).

One explicit path per EN 16931 business term (ADR-005). Profiles below EN 16931 (MINIMUM,
BASIC WL) carry no invoice lines, so `lines` is empty for them.
"""

from decimal import Decimal

from lxml import etree

from invoiceguard_api.parsing.model import (
    Address,
    Exemption,
    ParsedInvoice,
    ParsedLine,
    SkontoTerm,
    TaxDetails,
    VatBreakdown,
)
from invoiceguard_api.parsing.payment_terms import parse_skonto_lines
from invoiceguard_api.parsing.profile import detect_profile
from invoiceguard_api.parsing.values import (
    ValueReader,
    cii_date,
    first_payee_iban,
    payee_names,
    to_decimal,
)

RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
ROOT_TAG = f"{{{RSM}}}CrossIndustryInvoice"

_read = ValueReader(
    {
        "rsm": RSM,
        "ram": "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100",
        "udt": "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100",
    }
)

_DOCUMENT = "rsm:ExchangedDocument"
_GUIDELINE = "rsm:ExchangedDocumentContext/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID"
_TRANSACTION = "rsm:SupplyChainTradeTransaction"
_AGREEMENT = f"{_TRANSACTION}/ram:ApplicableHeaderTradeAgreement"
_SETTLEMENT = f"{_TRANSACTION}/ram:ApplicableHeaderTradeSettlement"
_TOTALS = f"{_SETTLEMENT}/ram:SpecifiedTradeSettlementHeaderMonetarySummation"
_SELLER = f"{_AGREEMENT}/ram:SellerTradeParty"
_BUYER = f"{_AGREEMENT}/ram:BuyerTradeParty"
_VAT_ID = "ram:SpecifiedTaxRegistration/ram:ID[@schemeID='VA']"
_TAX_NUMBER = "ram:SpecifiedTaxRegistration/ram:ID[@schemeID='FC']"
_PERIOD = "ram:BillingSpecifiedPeriod[ram:StartDateTime or ram:EndDateTime]"


def _tax_total(root: etree._Element, currency: str) -> Decimal | None:
    # BT-110 is the amount in the invoice currency; a second one may give BT-111 (VAT currency).
    for amount in _read.nodes(root, f"{_TOTALS}/ram:TaxTotalAmount"):
        if amount.get("currencyID", currency) == currency and amount.text:
            return to_decimal(amount.text.strip(), "BT-110")
    return None


def _vat_breakdown(node: etree._Element) -> VatBreakdown:
    return VatBreakdown(
        category_code=_read.required_text(node, "ram:CategoryCode", "BT-118"),
        rate=_read.decimal(node, "ram:RateApplicablePercent", "BT-119"),
        taxable_amount=_read.required_decimal(node, "ram:BasisAmount", "BT-116"),
        tax_amount=_read.required_decimal(node, "ram:CalculatedAmount", "BT-117"),
    )


def read_exemptions(root: etree._Element) -> tuple[Exemption, ...]:
    found = []
    for group in _read.nodes(root, f"{_SETTLEMENT}/ram:ApplicableTradeTax"):
        reason = _read.text(group, "ram:ExemptionReason")
        code = _read.text(group, "ram:ExemptionReasonCode")
        if reason or code:
            category = _read.required_text(group, "ram:CategoryCode", "BT-118")
            found.append(Exemption(category_code=category, reason=reason, code=code))
    return tuple(found)


def _address(party: etree._Element | None) -> Address | None:
    if party is None:
        return None
    return Address(
        line=_read.text(party, "ram:PostalTradeAddress/ram:LineOne"),
        city=_read.text(party, "ram:PostalTradeAddress/ram:CityName"),
        post_code=_read.text(party, "ram:PostalTradeAddress/ram:PostcodeCode"),
        country=_read.text(party, "ram:PostalTradeAddress/ram:CountryID"),
    )


def _first(root: etree._Element, path: str) -> etree._Element | None:
    found = _read.nodes(root, path)
    return found[0] if found else None


def _tax_details(root: etree._Element) -> TaxDetails:
    delivery_path = (
        f"{_TRANSACTION}/ram:ApplicableHeaderTradeDelivery/ram:ActualDeliverySupplyChainEvent"
        "/ram:OccurrenceDateTime/udt:DateTimeString"
    )
    delivery = _read.text(root, delivery_path)
    line_period = (
        f"{_TRANSACTION}/ram:IncludedSupplyChainTradeLineItem/ram:SpecifiedLineTradeSettlement"
        f"/{_PERIOD}"
    )
    return TaxDetails(
        seller_address=_address(_first(root, _SELLER)),
        buyer_address=_address(_first(root, _BUYER)),
        seller_tax_number=_read.text(root, f"{_SELLER}/{_TAX_NUMBER}"),
        seller_tax_representative_vat_id=_read.text(
            root, f"{_AGREEMENT}/ram:SellerTaxRepresentativeTradeParty/{_VAT_ID}"
        ),
        buyer_legal_id=_read.text(root, f"{_BUYER}/ram:SpecifiedLegalOrganization/ram:ID"),
        delivery_date=(
            None
            if delivery is None
            else cii_date(delivery, _read.attribute(root, delivery_path, "format"), "BT-72")
        ),
        has_period=bool(
            _read.nodes(root, f"{_SETTLEMENT}/{_PERIOD}") or _read.nodes(root, line_period)
        ),
        notes=tuple(_read.texts(root, f"{_DOCUMENT}/ram:IncludedNote/ram:Content")),
        exemptions=read_exemptions(root),
    )


def _line(node: etree._Element) -> ParsedLine:
    settlement = "ram:SpecifiedLineTradeSettlement"
    quantity = "ram:SpecifiedLineTradeDelivery/ram:BilledQuantity"
    return ParsedLine(
        line_id=_read.required_text(
            node, "ram:AssociatedDocumentLineDocument/ram:LineID", "BT-126"
        ),
        item_name=_read.required_text(node, "ram:SpecifiedTradeProduct/ram:Name", "BT-153"),
        quantity=_read.required_decimal(node, quantity, "BT-129"),
        unit_code=_read.required_attribute(node, quantity, "unitCode", "BT-130"),
        net_price=_read.required_decimal(
            node,
            "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount",
            "BT-146",
        ),
        net_amount=_read.required_decimal(
            node,
            f"{settlement}/ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount",
            "BT-131",
        ),
        vat_rate=_read.decimal(
            node, f"{settlement}/ram:ApplicableTradeTax/ram:RateApplicablePercent", "BT-152"
        ),
        order_line_reference=_read.text(
            node,
            "ram:SpecifiedLineTradeAgreement/ram:BuyerOrderReferencedDocument/ram:LineID",
        ),
        seller_item_id=_read.text(node, "ram:SpecifiedTradeProduct/ram:SellerAssignedID"),
        buyer_item_id=_read.text(node, "ram:SpecifiedTradeProduct/ram:BuyerAssignedID"),
    )


def _discount_term(node: etree._Element) -> SkontoTerm | None:
    """ApplicableTradePaymentDiscountTerms (ZUGFeRD EXTENDED); a period not in days is left out."""
    percent = _read.decimal(node, "ram:CalculationPercent", "discount percent")
    period = "ram:BasisPeriodMeasure"
    days = _read.decimal(node, period, "discount period")
    if percent is None or days is None or _read.attribute(node, period, "unitCode") != "DAY":
        return None
    basis = "ram:BasisDateTime/udt:DateTimeString"
    start = _read.text(node, basis)
    return SkontoTerm(
        percent=percent,
        days=int(days),
        from_date=(
            None
            if start is None
            else cii_date(start, _read.attribute(node, basis, "format"), "discount basis date")
        ),
        base_amount=_read.decimal(node, "ram:BasisAmount", "discount basis amount"),
        amount=_read.decimal(node, "ram:ActualDiscountAmount", "discount amount"),
    )


def _skonto(root: etree._Element) -> tuple[SkontoTerm, ...]:
    terms = f"{_SETTLEMENT}/ram:SpecifiedTradePaymentTerms"
    discounts = (
        _discount_term(node)
        for node in _read.nodes(root, f"{terms}/ram:ApplicableTradePaymentDiscountTerms")
    )
    return parse_skonto_lines(_read.texts(root, f"{terms}/ram:Description")) + tuple(
        term for term in discounts if term is not None
    )


def read(root: etree._Element) -> ParsedInvoice:
    issue_date_path = f"{_DOCUMENT}/ram:IssueDateTime/udt:DateTimeString"
    issue_date = _read.required_text(root, issue_date_path, "BT-2")
    due_date_path = (
        f"{_SETTLEMENT}/ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString"
    )
    due_date = _read.text(root, due_date_path)
    currency = _read.required_text(root, f"{_SETTLEMENT}/ram:InvoiceCurrencyCode", "BT-5")
    payee_iban, warnings = first_payee_iban(
        _read.texts(
            root,
            f"{_SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans"
            "/ram:PayeePartyCreditorFinancialAccount/ram:IBANID",
        )
    )
    lines = _read.nodes(root, f"{_TRANSACTION}/ram:IncludedSupplyChainTradeLineItem")
    return ParsedInvoice(
        syntax="cii",
        invoice_number=_read.required_text(root, f"{_DOCUMENT}/ram:ID", "BT-1"),
        issue_date=cii_date(issue_date, _read.attribute(root, issue_date_path, "format"), "BT-2"),
        type_code=_read.required_text(root, f"{_DOCUMENT}/ram:TypeCode", "BT-3"),
        currency=currency,
        due_date=(
            None
            if due_date is None
            else cii_date(due_date, _read.attribute(root, due_date_path, "format"), "BT-9")
        ),
        seller_name=_read.required_text(root, f"{_SELLER}/ram:Name", "BT-27"),
        seller_vat_id=_read.text(root, f"{_SELLER}/{_VAT_ID}"),
        buyer_name=_read.required_text(root, f"{_BUYER}/ram:Name", "BT-44"),
        buyer_vat_id=_read.text(root, f"{_BUYER}/{_VAT_ID}"),
        payee_iban=payee_iban,
        order_reference=_read.text(
            root, f"{_AGREEMENT}/ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID"
        ),
        line_total=_read.decimal(root, f"{_TOTALS}/ram:LineTotalAmount", "BT-106"),
        allowance_total=_read.decimal(root, f"{_TOTALS}/ram:AllowanceTotalAmount", "BT-107"),
        charge_total=_read.decimal(root, f"{_TOTALS}/ram:ChargeTotalAmount", "BT-108"),
        net_total=_read.required_decimal(root, f"{_TOTALS}/ram:TaxBasisTotalAmount", "BT-109"),
        tax_total=_tax_total(root, currency),
        gross_total=_read.required_decimal(root, f"{_TOTALS}/ram:GrandTotalAmount", "BT-112"),
        amount_due=_read.required_decimal(root, f"{_TOTALS}/ram:DuePayableAmount", "BT-115"),
        lines=tuple(_line(line) for line in lines),
        vat_breakdown=tuple(
            _vat_breakdown(group)
            for group in _read.nodes(root, f"{_SETTLEMENT}/ram:ApplicableTradeTax")
        ),
        warnings=warnings,
        payee_names=payee_names(
            _read.texts(
                root,
                f"{_SETTLEMENT}/ram:SpecifiedTradeSettlementPaymentMeans"
                "/ram:PayeePartyCreditorFinancialAccount/ram:AccountName",
            ),
            _read.texts(root, f"{_SETTLEMENT}/ram:PayeeTradeParty/ram:Name"),
        ),
        tax=_tax_details(root),
        profile=detect_profile(_read.text(root, _GUIDELINE)),
        skonto=_skonto(root),
    )
