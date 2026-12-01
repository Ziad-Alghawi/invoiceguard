"""Tax-rule check (ADR-033): the required details of §14 Abs. 4 UStG, §14a Abs. 5 UStG (§13b) and,
for small amounts, §33 UStDV. Code only, no model.

The issue date (Nr. 3) is a required EN 16931 term: the readers refuse a file without it, so it
needs no rule here. Each missing or wrong detail is one finding with the item, the law and the
EN 16931 rules that ask for the same. Terms the XML readers give in `ParsedInvoice.tax` are
absent for a plain PDF, whose extraction schema does not have them; those items are "not
readable" and never fail.
"""

import re
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import StrEnum
from typing import Any

from invoiceguard_api.checks.model import CheckContext, CheckResult, Validation
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import NOT_AN_INVOICE, Address, ParsedInvoice, TaxDetails

CHECK_TYPE = "tax_rules"
# §33 UStDV: a gross total of at most €250.
SMALL_AMOUNT_LIMIT = Decimal(250)
# §33 Satz 3 UStDV: never for §3c, §6a (K, intra-community supply) or §13b (AE).
NOT_SMALL_AMOUNT_CATEGORIES = frozenset({"AE", "K"})
# Categories with a rate and a tax amount (EN 16931 UNCL5305 subset).
TAXED_CATEGORIES = frozenset({"S", "Z", "L", "M"})
# Exempt, intra-community, export and not subject to VAT: each needs a note (BR-E/IC/G/O-10).
EXEMPT_CATEGORIES = frozenset({"E", "K", "G", "O"})
REVERSE_CHARGE = "AE"
# Abschnitt 14.5 Abs. 16 UStAE: "Leistungsdatum entspricht Rechnungsdatum" replaces the date.
DELIVERY_IS_ISSUE_DATE = re.compile(
    r"(liefer|leistungs)datum\s*(entspricht|=|gleich|ist)\s*(dem\s*)?rechnungsdatum"
    r"|delivery date\s*(equals|is|=)\s*(the\s*)?invoice date",
    re.IGNORECASE,
)

PARTIES = "parties"
TAX_ID = "tax_id"
INVOICE_NUMBER = "invoice_number"
GOODS_OR_SERVICES = "goods_or_services"
DELIVERY_DATE = "delivery_date"
NET_BY_RATE = "net_by_rate"
RATE_AND_TAX = "rate_and_tax"
EXEMPTION_NOTE = "exemption_note"
REVERSE_CHARGE_NOTE = "reverse_charge_note"
REVERSE_CHARGE_VAT = "reverse_charge_vat"

LAW = {
    PARTIES: "§14 Abs. 4 Nr. 1 UStG",
    TAX_ID: "§14 Abs. 4 Nr. 2 UStG",
    INVOICE_NUMBER: "§14 Abs. 4 Nr. 4 UStG",
    GOODS_OR_SERVICES: "§14 Abs. 4 Nr. 5 UStG",
    DELIVERY_DATE: "§14 Abs. 4 Nr. 6 UStG",
    NET_BY_RATE: "§14 Abs. 4 Nr. 7 UStG",
    RATE_AND_TAX: "§14 Abs. 4 Nr. 8 UStG",
    EXEMPTION_NOTE: "§14 Abs. 4 Nr. 8 UStG",
    REVERSE_CHARGE_NOTE: "§14a Abs. 5 Satz 1 UStG",
    REVERSE_CHARGE_VAT: "§14a Abs. 5 Satz 2 UStG",
}
SMALL_AMOUNT_LAW = "§33 UStDV"
# What §33 UStDV still asks for; any other item is not required on a small-amount invoice.
SMALL_AMOUNT_ITEMS = frozenset({PARTIES, GOODS_OR_SERVICES, RATE_AND_TAX, EXEMPTION_NOTE})


class ErrorClass(StrEnum):
    """The three kinds of error of the BMF letter of 15 October 2024, Rn. 6a, 6b and 35a, as
    amended on 15 October 2025 (ADR-033)."""

    FORMAT = "format"
    BUSINESS_RULE = "business_rule"
    CONTENT = "content"


# The input-VAT effect of each class, for the API message; the UI shows it in German and English.
INPUT_VAT_EFFECT = {
    ErrorClass.FORMAT: (
        "not a valid e-invoice, only another invoice: until the end of 2026 (2027 for small "
        "suppliers), and always up to EUR 250, input VAT stays deductible if every required "
        "detail is there; where an e-invoice is required there is in principle no deduction "
        "until the supplier sends one as a correction"
    ),
    ErrorClass.BUSINESS_RULE: (
        "input VAT is not affected; ask the supplier to correct it for next time"
    ),
    ErrorClass.CONTENT: (
        "no input VAT deduction from this invoice until the supplier sends a correction"
    ),
}
# KoSIT rules that ask for a required detail: a content error, not a business-rule error
# (BMF Rn. 35a). Rules on tax arithmetic are not mapped: Rn. 6b names such a mismatch as an
# example of a business-rule error (open item, ADR-033).
KOSIT_ITEMS = {
    "BR-02": INVOICE_NUMBER,
    "BR-06": PARTIES,
    "BR-07": PARTIES,
    "BR-08": PARTIES,
    "BR-10": PARTIES,
    "BR-DE-3": PARTIES,
    "BR-DE-4": PARTIES,
    "BR-DE-8": PARTIES,
    "BR-DE-9": PARTIES,
    "BR-16": GOODS_OR_SERVICES,
    "BR-22": GOODS_OR_SERVICES,
    "BR-25": GOODS_OR_SERVICES,
    "BR-CO-18": NET_BY_RATE,
    "BR-S-02": TAX_ID,
    "BR-AE-02": TAX_ID,
    "BR-DE-16": TAX_ID,
    "BR-AE-09": REVERSE_CHARGE_VAT,
    "BR-AE-10": REVERSE_CHARGE_NOTE,
    "BR-E-10": EXEMPTION_NOTE,
    "BR-G-10": EXEMPTION_NOTE,
    "BR-IC-10": EXEMPTION_NOTE,
    "BR-O-10": EXEMPTION_NOTE,
}
# The buyer's name and address: not required on a small-amount invoice (§33 UStDV).
BUYER_RULES = frozenset({"BR-07", "BR-10", "BR-DE-8", "BR-DE-9"})
# MINIMUM and BASIC WL: no invoice for input VAT, whatever else they hold (ADR-034).
PROFILE_ITEM = "profile"
PROFILE_NAMES = {"minimum": "ZUGFeRD MINIMUM", "basic_wl": "ZUGFeRD BASIC WL"}
# KoSIT messages from the schema step; everything else comes from Schematron rules.
SCHEMA_STEP = "val-xsd"
SCHEMA_ITEM = "schema"
RULE_ITEM = "business_rule"
# A broken file can carry hundreds of messages; the first few say enough.
MAX_KOSIT_FINDINGS = 5
MAX_KOSIT_TEXT = 160


@dataclass(frozen=True)
class Finding:
    item: str
    rule: str
    message: str
    # EN 16931 / XRechnung rules that ask for the same detail.
    codes: tuple[str, ...] = ()
    error_class: ErrorClass = ErrorClass.CONTENT


def _finding(item: str, message: str, small: bool, codes: tuple[str, ...] = ()) -> Finding:
    rule = SMALL_AMOUNT_LAW if small else LAW[item]
    return Finding(item, rule, message, codes)


def is_small_amount(invoice: ParsedInvoice) -> bool:
    categories = {group.category_code for group in invoice.vat_breakdown}
    return (
        invoice.currency == "EUR"
        and invoice.gross_total <= SMALL_AMOUNT_LIMIT
        and not categories & NOT_SMALL_AMOUNT_CATEGORIES
    )


def _missing_address_parts(address: Address | None) -> list[str]:
    if address is None:
        return ["address"]
    parts = {"street": address.line, "post code": address.post_code, "city": address.city}
    return [name for name, value in parts.items() if value is None]


def _parties(invoice: ParsedInvoice, tax: TaxDetails, small: bool) -> list[Finding]:
    parties = [("seller", invoice.seller_name, tax.seller_address)]
    if not small:
        parties.append(("buyer", invoice.buyer_name, tax.buyer_address))
    gaps = []
    for role, name, address in parties:
        missing = ([] if name.strip() else ["name"]) + _missing_address_parts(address)
        if missing:
            gaps.append(f"{role}: {', '.join(missing)}")
    if not gaps:
        return []
    return [_finding(PARTIES, f"Name or address incomplete ({'; '.join(gaps)}).", small)]


def _tax_id(invoice: ParsedInvoice, tax: TaxDetails | None, seller: bool) -> list[Finding]:
    """`seller` False: the seller's IDs cannot be read (a PDF may print a tax number the
    extraction schema has no field for)."""
    categories = {group.category_code for group in invoice.vat_breakdown}
    seller_ids = [invoice.seller_vat_id]
    buyer_ids = [invoice.buyer_vat_id]
    if tax is not None:
        seller_ids += [tax.seller_tax_number, tax.seller_tax_representative_vat_id]
        buyer_ids.append(tax.buyer_legal_id)
    findings = []
    if seller and not any(seller_ids):
        codes = tuple(
            code
            for category, code in (("S", "BR-S-02"), (REVERSE_CHARGE, "BR-AE-02"))
            if category in categories
        )
        findings.append(
            _finding(TAX_ID, "The seller's tax number or VAT ID is missing.", False, codes)
        )
    if REVERSE_CHARGE in categories and not any(buyer_ids):
        findings.append(
            _finding(
                TAX_ID,
                "Reverse charge without the buyer's VAT ID or legal registration.",
                False,
                ("BR-AE-02",),
            )
        )
    return findings


def _invoice_number(invoice: ParsedInvoice) -> list[Finding]:
    if any(character.isdigit() for character in invoice.invoice_number):
        return []
    return [_finding(INVOICE_NUMBER, "The invoice number has no series of numbers.", False)]


def _goods_or_services(invoice: ParsedInvoice, small: bool) -> list[Finding]:
    if not invoice.lines:
        return [
            _finding(GOODS_OR_SERVICES, "No invoice lines: quantity and kind are missing.", small)
        ]
    unnamed = [line.line_id for line in invoice.lines if not line.item_name.strip()]
    if not unnamed:
        return []
    message = f"Lines without a description: {', '.join(unnamed)}."
    return [_finding(GOODS_OR_SERVICES, message, small)]


def _delivery_date(tax: TaxDetails) -> list[Finding]:
    if (
        tax.delivery_date is not None
        or tax.has_period
        or any(DELIVERY_IS_ISSUE_DATE.search(note) for note in tax.notes)
    ):
        return []
    return [_finding(DELIVERY_DATE, "No delivery date, service period or equivalent note.", False)]


def _net_by_rate(invoice: ParsedInvoice) -> list[Finding]:
    if not invoice.vat_breakdown:
        return [_finding(NET_BY_RATE, "No VAT breakdown: net amount by rate is missing.", False)]
    if any(
        group.rate is None
        for group in invoice.vat_breakdown
        if group.category_code in TAXED_CATEGORIES
    ):
        # Reported once, as `rate_and_tax`.
        return []
    rates = {group.rate for group in invoice.vat_breakdown if group.rate is not None}
    missing = sorted({line.vat_rate for line in invoice.lines if line.vat_rate is not None} - rates)
    if not missing:
        return []
    listed = ", ".join(f"{rate.normalize():f} %" for rate in missing)
    return [_finding(NET_BY_RATE, f"No net amount for the line rate(s) {listed}.", False)]


def _noted(tax: TaxDetails) -> set[str]:
    """Categories with an exemption reason or code (BT-120, BT-121)."""
    return {exemption.category_code for exemption in tax.exemptions}


def _rate_and_tax(invoice: ParsedInvoice, small: bool) -> list[Finding]:
    taxed = [group for group in invoice.vat_breakdown if group.category_code in TAXED_CATEGORIES]
    if any(group.rate is None for group in taxed):
        return [_finding(RATE_AND_TAX, "A taxed VAT group has no rate.", small)]
    charged = any(group.rate for group in taxed)
    if not small and charged and invoice.tax_total is None:
        return [_finding(RATE_AND_TAX, "The tax amount is missing.", small)]
    return []


def _exemption_note(invoice: ParsedInvoice, tax: TaxDetails, small: bool) -> list[Finding]:
    categories = {group.category_code for group in invoice.vat_breakdown}
    bare = sorted(categories & EXEMPT_CATEGORIES - _noted(tax))
    if not bare:
        return []
    codes = tuple(f"BR-{'IC' if code == 'K' else code}-10" for code in bare)
    message = f"No exemption note for VAT category {', '.join(bare)}."
    return [_finding(EXEMPTION_NOTE, message, small, codes)]


def _reverse_charge(invoice: ParsedInvoice, tax: TaxDetails | None) -> list[Finding]:
    groups = [group for group in invoice.vat_breakdown if group.category_code == REVERSE_CHARGE]
    if not groups:
        return []
    findings = []
    if tax is not None and REVERSE_CHARGE not in _noted(tax):
        findings.append(
            _finding(
                REVERSE_CHARGE_NOTE,
                'Reverse charge without the note "Steuerschuldnerschaft des Leistungsempfängers".',
                False,
                ("BR-AE-10",),
            )
        )
    if any(group.tax_amount or group.rate for group in groups):
        findings.append(
            _finding(
                REVERSE_CHARGE_VAT,
                "VAT is charged although the buyer owes it (reverse charge).",
                False,
                ("BR-AE-08", "BR-AE-09"),
            )
        )
    return findings


def findings(context: CheckContext) -> tuple[list[Finding], list[str]]:
    """The findings and the items that could not be read (plain PDF)."""
    invoice = context.invoice
    tax = invoice.tax
    small = is_small_amount(invoice)
    found = _goods_or_services(invoice, small)
    found += _rate_and_tax(invoice, small)
    not_readable = []
    if tax is None:
        not_readable = [PARTIES, DELIVERY_DATE, EXEMPTION_NOTE, REVERSE_CHARGE_NOTE]
    else:
        found = _parties(invoice, tax, small) + found
        found += _exemption_note(invoice, tax, small)
    if not small:
        seller_readable = tax is not None or invoice.seller_vat_id is not None
        if not seller_readable:
            not_readable.append(TAX_ID)
        found += _tax_id(invoice, tax, seller_readable) + _invoice_number(invoice)
        found += [] if tax is None else _delivery_date(tax)
        found += _net_by_rate(invoice) + _reverse_charge(invoice, tax)
    return found, sorted(not_readable)


def classify_kosit(
    validation: Validation, own: list[Finding], small: bool
) -> tuple[list[Finding], int]:
    """Our findings with KoSIT's errors added: a rule that asks for a required detail joins (or
    becomes) that item's content error; the rest are format or business-rule errors. Returns the
    findings and how many KoSIT errors were left out (MAX_KOSIT_FINDINGS)."""
    found = list(own)
    others = []
    for message in validation.messages:
        if message.level != "error":
            continue
        text = message.text[:MAX_KOSIT_TEXT]
        item = KOSIT_ITEMS.get(message.code)
        not_required = small and (item not in SMALL_AMOUNT_ITEMS or message.code in BUYER_RULES)
        if item is not None and not not_required:
            same = [n for n, f in enumerate(found) if f.item == item]
            if same:
                if message.code not in found[same[0]].codes:
                    first = found[same[0]]
                    found[same[0]] = replace(first, codes=(*first.codes, message.code))
            else:
                found.append(Finding(item, LAW[item], text, (message.code,)))
            continue
        if message.id.startswith(SCHEMA_STEP):
            others.append(
                Finding(
                    SCHEMA_ITEM, "EN 16931 (XML schema)", text, (message.code,), ErrorClass.FORMAT
                )
            )
        else:
            others.append(
                Finding(
                    RULE_ITEM,
                    "EN 16931 / XRechnung",
                    text,
                    (message.code,),
                    ErrorClass.BUSINESS_RULE,
                )
            )
    return found + others[:MAX_KOSIT_FINDINGS], max(0, len(others) - MAX_KOSIT_FINDINGS)


def _profile(invoice: ParsedInvoice) -> list[Finding]:
    if invoice.profile not in NOT_AN_INVOICE:
        return []
    message = f"{PROFILE_NAMES[invoice.profile]} carries no invoice lines: it is no e-invoice."
    return [Finding(PROFILE_ITEM, "§14 Abs. 1 UStG", message, error_class=ErrorClass.FORMAT)]


def _effects(found: list[Finding]) -> str:
    classes = [c for c in ErrorClass if any(f.error_class is c for f in found)]
    return " ".join(
        f"{c.value.replace('_', '-').capitalize()} error: {INPUT_VAT_EFFECT[c]}." for c in classes
    )


def check(context: CheckContext) -> CheckResult:
    own, not_readable = findings(context)
    small = is_small_amount(context.invoice)
    found, left_out = classify_kosit(context.validation, own, small)
    found = _profile(context.invoice) + found
    evidence: dict[str, Any] = {
        "regime": "small_amount" if small else "full",
        "profile": context.invoice.profile,
        "findings": [
            {
                "item": f.item,
                "rule": f.rule,
                "message": f.message,
                "codes": list(f.codes),
                "error_class": f.error_class.value,
            }
            for f in found
        ],
        "not_readable": not_readable,
    }
    if left_out:
        evidence["kosit_errors_left_out"] = left_out
    law = SMALL_AMOUNT_LAW if small else "§14 Abs. 4 UStG"
    content = [f for f in found if f.error_class is ErrorClass.CONTENT]
    if content:
        items = ", ".join(dict.fromkeys(f.item for f in content))
        return CheckResult(
            CHECK_TYPE,
            CheckStatus.FAILED,
            f"Required tax details missing or wrong ({law}): {items}. {_effects(found)}",
            evidence,
        )
    if found:
        # Format and business-rule errors are KoSIT's, and its check already warns or blocks
        # (ADR-009); every required detail is there, so this check passes and names the class.
        return CheckResult(
            CHECK_TYPE,
            CheckStatus.PASSED,
            f"All required tax details present ({law}). {_effects(found)}",
            evidence,
        )
    return CheckResult(
        CHECK_TYPE, CheckStatus.PASSED, f"All required tax details present ({law}).", evidence
    )
