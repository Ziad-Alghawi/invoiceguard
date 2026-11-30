"""Write an `InvoiceSpec` as EN 16931 CII, the XML of a ZUGFeRD / Factur-X hybrid invoice, with
the same truth as its printed page (ADR-034). `ubl.py` writes the XML-only twin.
"""

from datetime import date
from decimal import Decimal

from lxml import etree

from invoiceguard_evals.specs import BUYER, InvoiceSpec, Party

RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
RAM = "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
UDT = "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
GUIDELINE = "urn:cen.eu:en16931:2017"


def _el(
    parent: etree._Element, name: str, text: str | None = None, **attributes: str
) -> etree._Element:
    element = etree.SubElement(parent, f"{{{RAM}}}{name}", attributes)
    element.text = text
    return element


def _rsm(parent: etree._Element, name: str) -> etree._Element:
    return etree.SubElement(parent, f"{{{RSM}}}{name}")


def _amount(parent: etree._Element, name: str, value: Decimal) -> None:
    _el(parent, name, f"{value:.2f}")


def _date(parent: etree._Element, name: str, value: date) -> None:
    element = etree.SubElement(_el(parent, name), f"{{{UDT}}}DateTimeString", format="102")
    element.text = value.strftime("%Y%m%d")


def _party(parent: etree._Element, name: str, party: Party) -> None:
    element = _el(parent, name)
    _el(element, "Name", party.name)
    address = _el(element, "PostalTradeAddress")
    _el(address, "PostcodeCode", party.postal_code)
    _el(address, "LineOne", party.street)
    _el(address, "CityName", party.city)
    _el(address, "CountryID", "DE")
    _el(_el(element, "SpecifiedTaxRegistration"), "ID", party.vat_id, schemeID="VA")


def _tax(parent: etree._Element, rate: Decimal) -> etree._Element:
    tax = _el(parent, "ApplicableTradeTax")
    _el(tax, "TypeCode", "VAT")
    _el(tax, "CategoryCode", "S")
    _el(tax, "RateApplicablePercent", f"{rate.normalize():f}")
    return tax


def to_cii(spec: InvoiceSpec, type_code: str = "380") -> bytes:
    root = etree.Element(
        f"{{{RSM}}}CrossIndustryInvoice", nsmap={"rsm": RSM, "ram": RAM, "udt": UDT}
    )
    context = _rsm(root, "ExchangedDocumentContext")
    _el(_el(context, "GuidelineSpecifiedDocumentContextParameter"), "ID", GUIDELINE)
    document = _rsm(root, "ExchangedDocument")
    _el(document, "ID", spec.number)
    _el(document, "TypeCode", type_code)
    _date(document, "IssueDateTime", spec.issue_date)
    transaction = _rsm(root, "SupplyChainTradeTransaction")

    for n, line in enumerate(spec.lines, start=1):
        item = _el(transaction, "IncludedSupplyChainTradeLineItem")
        _el(_el(item, "AssociatedDocumentLineDocument"), "LineID", str(n))
        _el(_el(item, "SpecifiedTradeProduct"), "Name", line.description)
        price = _el(_el(item, "SpecifiedLineTradeAgreement"), "NetPriceProductTradePrice")
        _amount(price, "ChargeAmount", line.price)
        delivery = _el(item, "SpecifiedLineTradeDelivery")
        _el(delivery, "BilledQuantity", f"{line.quantity.normalize():f}", unitCode=line.unit_code)
        settlement = _el(item, "SpecifiedLineTradeSettlement")
        _tax(settlement, line.vat_rate)
        sums = _el(settlement, "SpecifiedTradeSettlementLineMonetarySummation")
        _amount(sums, "LineTotalAmount", line.net)

    agreement = _el(transaction, "ApplicableHeaderTradeAgreement")
    _party(agreement, "SellerTradeParty", spec.seller)
    _party(agreement, "BuyerTradeParty", BUYER)
    if spec.order_reference is not None:
        order = _el(agreement, "BuyerOrderReferencedDocument")
        _el(order, "IssuerAssignedID", spec.order_reference)
    delivery = _el(transaction, "ApplicableHeaderTradeDelivery")
    _date(_el(delivery, "ActualDeliverySupplyChainEvent"), "OccurrenceDateTime", spec.delivery_date)

    settlement = _el(transaction, "ApplicableHeaderTradeSettlement")
    _el(settlement, "InvoiceCurrencyCode", "EUR")
    means = _el(settlement, "SpecifiedTradeSettlementPaymentMeans")
    _el(means, "TypeCode", "58")
    account = _el(means, "PayeePartyCreditorFinancialAccount")
    _el(account, "IBANID", spec.iban)
    if spec.holder is not None:
        _el(account, "AccountName", spec.holder)
    for rate, taxable, amount in spec.vat_breakdown():
        group = _el(settlement, "ApplicableTradeTax")
        _amount(group, "CalculatedAmount", amount)
        _el(group, "TypeCode", "VAT")
        _amount(group, "BasisAmount", taxable)
        _el(group, "CategoryCode", "S")
        _el(group, "RateApplicablePercent", f"{rate.normalize():f}")
    if spec.allowance_total is not None:
        allowance = _el(settlement, "SpecifiedTradeAllowanceCharge")
        indicator = etree.SubElement(_el(allowance, "ChargeIndicator"), f"{{{UDT}}}Indicator")
        indicator.text = "false"
        _amount(allowance, "ActualAmount", spec.allowance_total)
        _el(allowance, "Reason", "Rabatt")
        category = _el(allowance, "CategoryTradeTax")
        _el(category, "TypeCode", "VAT")
        _el(category, "CategoryCode", "S")
        _el(category, "RateApplicablePercent", f"{spec.lines[0].vat_rate.normalize():f}")
    terms = _el(settlement, "SpecifiedTradePaymentTerms")
    wording = "".join(f"{line}\n" for line in spec.terms) or "Zahlbar ohne Abzug."
    _el(terms, "Description", wording)
    if spec.due_date is not None:
        _date(terms, "DueDateDateTime", spec.due_date)
    totals = _el(settlement, "SpecifiedTradeSettlementHeaderMonetarySummation")
    _amount(totals, "LineTotalAmount", spec.line_total)
    if spec.allowance_total is not None:
        _amount(totals, "AllowanceTotalAmount", spec.allowance_total)
    _amount(totals, "TaxBasisTotalAmount", spec.net_total)
    _el(totals, "TaxTotalAmount", f"{spec.tax_total:.2f}", currencyID="EUR")
    _amount(totals, "GrandTotalAmount", spec.gross_total)
    _amount(totals, "DuePayableAmount", spec.gross_total)
    return bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True))
