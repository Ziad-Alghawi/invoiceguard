"""The typed result of reading an e-invoice, and the errors the readers raise."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from invoiceguard_api.parsing.profile import Profile

# "pdf": extracted from a plain PDF by an LLM (ADR-010), not read from XML.
Syntax = Literal["cii", "ubl", "pdf"]


class ParseError(Exception):
    """The file cannot be read into an invoice; the message is shown to the user as the reason."""


class UnsupportedFormat(ParseError):
    """Well-formed XML, but not a syntax we read (ZUGFeRD 1.0, anything else)."""


class InvalidInvoice(ParseError):
    """Broken, unsafe or incomplete XML, or a PDF that cannot be opened."""


class NoEmbeddedXml(Exception):
    """A PDF without an e-invoice attachment; it needs LLM extraction instead (ADR-010)."""


# UNTDID 1001 (BT-3): a credit note (Gutschrift).
CREDIT_NOTE_TYPE = "381"


def _absent(value: object) -> bool:
    return value is None


class ParsedLine(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    line_id: str
    item_name: str
    quantity: Decimal
    unit_code: str
    # Required in XML; None when a PDF extraction neither read nor could derive it.
    net_price: Decimal | None
    net_amount: Decimal
    vat_rate: Decimal | None
    # BT-132, BT-155, BT-156: only the order match reads them (ADR-039), so they are not
    # invoice fields and the agent's case file does not change. XML only, and left out of a
    # dump when the invoice states none.
    order_line_reference: str | None = Field(default=None, exclude_if=_absent)
    seller_item_id: str | None = Field(default=None, exclude_if=_absent)
    buyer_item_id: str | None = Field(default=None, exclude_if=_absent)


class VatBreakdown(BaseModel):
    """One VAT breakdown group (BG-23): the taxable amount and tax for one category and rate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category_code: str
    # None for categories without a rate in the file (for example "O", not subject to VAT).
    rate: Decimal | None
    taxable_amount: Decimal
    tax_amount: Decimal


class Address(BaseModel):
    """A postal address (BG-5, BG-8); only the parts the tax-rule check reads."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # BT-35 / BT-50.
    line: str | None
    # BT-37 / BT-52 and BT-38 / BT-53.
    city: str | None
    post_code: str | None
    # BT-40 / BT-55.
    country: str | None


class Exemption(BaseModel):
    """BT-120 and BT-121 of one VAT breakdown group: why it is exempt or reverse charged."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    category_code: str
    reason: str | None
    code: str | None


class TaxDetails(BaseModel):
    """The terms only the tax-rule check needs (ADR-033). Not stored as invoice fields, so the
    agent's case file does not change; read again from the XML on every run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    seller_address: Address | None
    buyer_address: Address | None
    # BT-32: the seller's tax number (Steuernummer), BT-63: its tax representative's VAT ID.
    seller_tax_number: str | None
    seller_tax_representative_vat_id: str | None
    # BT-47: the buyer's legal registration identifier.
    buyer_legal_id: str | None
    # BT-72.
    delivery_date: date | None
    # An invoicing period (BG-14) or a line period (BG-26) is given.
    has_period: bool
    # BT-22, document notes: may say that the delivery date is the invoice date.
    notes: tuple[str, ...]
    # One per VAT breakdown group that states a reason or a code.
    exemptions: tuple[Exemption, ...] = ()


class SkontoTerm(BaseModel):
    """One early-payment discount as the invoice states it (ADR-036). The last day is `until`,
    or `days` after `from_date` (the issue date when that is None)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    percent: Decimal
    days: int | None = None
    from_date: date | None = None
    until: date | None = None
    # The amount the percentage applies to, and the discount itself, when stated.
    base_amount: Decimal | None = None
    amount: Decimal | None = None


class ParsedInvoice(BaseModel):
    """The EN 16931 business terms R1 needs; `fields.py` maps each one to its BT code."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    syntax: Syntax
    invoice_number: str
    issue_date: date
    type_code: str
    currency: str
    due_date: date | None
    seller_name: str
    seller_vat_id: str | None
    buyer_name: str
    buyer_vat_id: str | None
    # None is a valid case (direct debit, card payment), not an error: see ADR-005.
    payee_iban: str | None
    order_reference: str | None
    # BT-106, BT-107, BT-108: sum of line net amounts, document allowances and charges.
    line_total: Decimal | None
    allowance_total: Decimal | None
    charge_total: Decimal | None
    net_total: Decimal
    tax_total: Decimal | None
    gross_total: Decimal
    amount_due: Decimal
    lines: tuple[ParsedLine, ...]
    vat_breakdown: tuple[VatBreakdown, ...]
    # Things a later check should look at, for example several payee IBANs.
    warnings: tuple[str, ...] = ()
    # (term, name) of the account holder (BT-85) and payee (BT-59) the XML names; empty means
    # the payee is the seller. A check compares them; they are not stored as fields.
    payee_names: tuple[tuple[str, str], ...] = ()
    # Read from XML only; None for an invoice extracted from a PDF (ADR-033).
    tax: TaxDetails | None = None
    # From the guideline ID (BT-24, ADR-034); not an invoice field, like `tax`.
    profile: Profile | None = None
    # Early-payment discounts (ADR-036); stored in `skonto_terms`, not as invoice fields.
    skonto: tuple[SkontoTerm, ...] = ()
