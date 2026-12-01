"""What the checks read (`CheckContext`) and what they return (`CheckResult`).

The context is loaded once from the database and the validator (`context.py`); every check is
then a pure function of it, so checks are unit-tested without a database or network.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from invoiceguard_api.extraction.model import FieldConfidence
from invoiceguard_api.inbox.signals import Authentication
from invoiceguard_api.injection import InjectionScan
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import ParsedInvoice

# Amounts on an invoice are rounded to cents, so two sums may differ by one cent.
TOLERANCE = Decimal("0.01")


@dataclass(frozen=True)
class CheckResult:
    type: str
    status: CheckStatus
    # One sentence for the reviewer; the details are in `evidence`.
    message: str
    # JSON-ready: amounts and dates as strings.
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VerifiedIban:
    iban: str
    since: date
    verified_by: str | None


@dataclass(frozen=True)
class KnownSupplier:
    id: uuid.UUID
    name: str
    vat_id: str
    verified_ibans: tuple[VerifiedIban, ...]
    # The supplier's mail domains from the master data (P2 sender check).
    email_domains: tuple[str, ...] = ()


@dataclass(frozen=True)
class MailSender:
    """Who sent the mail an invoice came with (ADR-031): untrusted, except the receiving
    server's verdicts."""

    from_domain: str | None
    authentication: Authentication | None


@dataclass(frozen=True)
class OrderLine:
    line_no: int
    description: str
    quantity: Decimal
    unit_code: str
    unit_price: Decimal
    article_number: str | None = None


@dataclass(frozen=True)
class Order:
    id: uuid.UUID
    number: str
    supplier_id: uuid.UUID
    currency: str
    lines: tuple[OrderLine, ...]


@dataclass(frozen=True)
class OtherInvoice:
    """Another stored invoice from the same seller, as a duplicate candidate."""

    id: uuid.UUID
    invoice_number: str
    issue_date: date
    gross_total: Decimal
    status: str
    type_code: str


@dataclass(frozen=True)
class ValidationMessage:
    level: str
    code: str
    text: str
    # The report's message id: "val-xsd.*" from the schema step, "val-sch.*" from Schematron.
    id: str = ""


@dataclass(frozen=True)
class Validation:
    """What the KoSIT validator said about the invoice XML (ADR-009)."""

    # "not_applicable": there is no XML to validate (fields extracted from a PDF by an LLM).
    outcome: Literal["accepted", "rejected", "no_scenario", "unavailable", "not_applicable"]
    scenario: str | None = None
    messages: tuple[ValidationMessage, ...] = ()
    # Why there is no result, when `outcome` is "unavailable" or "not_applicable".
    reason: str | None = None
    # The validator's report as it sent it (XML), for the archive record (ADR-032).
    report: str | None = None


@dataclass(frozen=True)
class VatIdCheck:
    """What VIES said about the seller's VAT ID (ADR-033)."""

    vat_id: str
    outcome: Literal["valid", "invalid", "not_checkable"]
    checked_at: datetime
    name: str | None = None
    address: str | None = None
    # Why VIES gave no answer, for "not_checkable".
    reason: str | None = None
    # True when the answer came from the cache (`vies_results`).
    cached: bool = False


@dataclass(frozen=True)
class PrintedValues:
    """Which values of a hybrid invoice's XML its PDF prints (ADR-034)."""

    has_text: bool
    number: bool = False
    gross_total: bool = False
    iban: bool = False
    # Valid IBANs the PDF prints besides the XML's payee IBAN.
    other_ibans: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckContext:
    invoice: ParsedInvoice
    validation: Validation
    supplier: KnownSupplier | None
    order: Order | None
    other_invoices: tuple[OtherInvoice, ...]
    # LLM extraction only (ADR-010); empty for invoices read from XML.
    confidences: tuple[FieldConfidence, ...] = ()
    confidence_threshold: Decimal = Decimal(1)
    # The prompt-injection scan of the document text (R2-4); None when it did not run.
    injection: InjectionScan | None = None
    # The mail the invoice came with; None for an upload.
    sender: MailSender | None = None
    # VIES on the seller's VAT ID; None when VIES is not configured or there is no VAT ID.
    vat_id_check: VatIdCheck | None = None
    # Set for a PDF with embedded XML only (ADR-034).
    printed: PrintedValues | None = None
