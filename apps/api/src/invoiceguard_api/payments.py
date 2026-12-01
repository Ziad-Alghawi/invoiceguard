"""Invoices that are approved and waiting to be paid, and what their discounts are worth
(ADR-036). The app pays nothing and records no payment.

"Open" is an approved invoice that is not a credit note and not yet on a payment list. "At stake"
is the largest discount that can still be taken today: it is lost when the invoice is paid after
its last day.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from invoiceguard_api.models import Invoice, InvoiceField, InvoiceStatus, SkontoStepRow
from invoiceguard_api.parsing import CREDIT_NOTE_TYPE

# Discount days are German calendar days, whatever the server's clock zone is.
TIME_ZONE = ZoneInfo("Europe/Berlin")
EURO = "EUR"
NUMBER, ISSUE_DATE, TYPE_CODE, CURRENCY, DUE_DATE = "BT-1", "BT-2", "BT-3", "BT-5", "BT-9"
SELLER_NAME, SELLER_VAT_ID, PAYEE_IBAN, AMOUNT_DUE = "BT-27", "BT-31", "BT-84", "BT-115"
_TERMS = (
    NUMBER,
    ISSUE_DATE,
    TYPE_CODE,
    CURRENCY,
    DUE_DATE,
    SELLER_NAME,
    SELLER_VAT_ID,
    PAYEE_IBAN,
    AMOUNT_DUE,
)


@dataclass(frozen=True)
class Discount:
    until: date
    percent: Decimal
    amount: Decimal


@dataclass(frozen=True)
class OpenInvoice:
    id: uuid.UUID
    number: str
    issue_date: date
    supplier: str
    # As read from the invoice (BT-31, BT-84); the payment list checks them against the registry.
    seller_vat_id: str | None
    payee_iban: str | None
    currency: str
    amount_due: Decimal
    due_date: date | None
    # The discount that can still be taken, or None.
    discount: Discount | None


def today() -> date:
    return datetime.now(TIME_ZONE).date()


def best_open(discounts: Iterable[Discount], day: date) -> Discount | None:
    """The discount worth most whose last day is `day` or later."""
    return max(
        (discount for discount in discounts if discount.until >= day),
        key=lambda discount: discount.amount,
        default=None,
    )


def open_invoices(session: Session, day: date) -> list[OpenInvoice]:
    """The approved invoices that are on no payment list."""
    return _invoices(
        session,
        day,
        select(Invoice.id).where(
            Invoice.status == InvoiceStatus.APPROVED, Invoice.payment_list_id.is_(None)
        ),
    )


def waiting_invoices(session: Session, day: date) -> list[OpenInvoice]:
    """The invoices still waiting for approval whose discount is open: approve them in time or
    lose it. Blocked ones are left out: they are not simply waiting."""
    waiting = (InvoiceStatus.READY, InvoiceStatus.OVERRIDE_REQUESTED)
    ids = select(Invoice.id).where(Invoice.status.in_(waiting))
    return [invoice for invoice in _invoices(session, day, ids) if invoice.discount]


def _invoices(session: Session, day: date, ids: Select[uuid.UUID]) -> list[OpenInvoice]:
    """The invoices of `ids` that are no credit notes."""
    terms: dict[uuid.UUID, dict[str, str]] = defaultdict(dict)
    for field in session.scalars(
        select(InvoiceField).where(
            InvoiceField.invoice_id.in_(ids),
            InvoiceField.line_no.is_(None),
            InvoiceField.code.in_(_TERMS),
        )
    ):
        terms[field.invoice_id][field.code] = field.value
    discounts: dict[uuid.UUID, list[Discount]] = defaultdict(list)
    for row in session.scalars(select(SkontoStepRow).where(SkontoStepRow.invoice_id.in_(ids))):
        discounts[row.invoice_id].append(Discount(row.until, row.percent, row.amount))
    # BT-1, BT-2, BT-3, BT-5, BT-27 and BT-115 are required terms: every read invoice has them.
    return [
        OpenInvoice(
            id=invoice_id,
            number=values[NUMBER],
            issue_date=date.fromisoformat(values[ISSUE_DATE]),
            supplier=values[SELLER_NAME],
            seller_vat_id=values.get(SELLER_VAT_ID),
            payee_iban=values.get(PAYEE_IBAN),
            currency=values[CURRENCY],
            amount_due=Decimal(values[AMOUNT_DUE]),
            due_date=date.fromisoformat(values[DUE_DATE]) if DUE_DATE in values else None,
            discount=best_open(discounts[invoice_id], day),
        )
        for invoice_id, values in terms.items()
        if values[TYPE_CODE] != CREDIT_NOTE_TYPE
    ]


def at_stake_eur(invoices: Iterable[OpenInvoice]) -> Decimal:
    """The discounts still open on euro invoices; other currencies are not converted."""
    return sum(
        (i.discount.amount for i in invoices if i.discount and i.currency == EURO),
        Decimal("0.00"),
    )
