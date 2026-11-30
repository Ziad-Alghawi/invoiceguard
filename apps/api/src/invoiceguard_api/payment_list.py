"""The payment proposal list (ADR-036): which open invoices go on it, with which account, and the
CSV a person checks and enters in the bank. The app sends nothing.

The IBAN is always the verified registry account. An invoice is listed only when the IBAN it
names is one of those accounts; no IBAN is copied from an invoice.
"""

import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from invoiceguard_api.checks.iban import normalise_iban
from invoiceguard_api.checks.supplier import normalise_vat_id
from invoiceguard_api.models import Supplier
from invoiceguard_api.payments import OpenInvoice

SkipReason = Literal["unknown_supplier", "no_payee_iban", "iban_not_verified", "nothing_to_pay"]
HEADER = (
    "Empfänger",
    "IBAN",
    "Zahlbetrag",
    "Währung",
    "Verwendungszweck",
    "Zahlen bis",
    "Fällig am",
    "Rechnungsbetrag",
    "Skontobetrag",
)
# A cell that starts with one of these is a formula to a spreadsheet.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n")


@dataclass(frozen=True)
class Account:
    """A supplier of the master data with its verified accounts, normalised."""

    name: str
    ibans: frozenset[str]


@dataclass(frozen=True)
class Payment:
    invoice: OpenInvoice
    recipient: str
    iban: str

    @property
    def amount(self) -> Decimal:
        """What to pay by `pay_by`: less the discount only while it is open."""
        discount = self.invoice.discount
        return self.invoice.amount_due - (discount.amount if discount else 0)

    @property
    def pay_by(self) -> date | None:
        discount = self.invoice.discount
        return discount.until if discount else self.invoice.due_date


@dataclass(frozen=True)
class Skipped:
    invoice: OpenInvoice
    reason: SkipReason


def registry(session: Session) -> dict[str, Account]:
    """The verified accounts per supplier VAT ID."""
    suppliers = session.scalars(select(Supplier).options(selectinload(Supplier.bank_accounts)))
    return {
        normalise_vat_id(supplier.vat_id): Account(
            supplier.name,
            frozenset(normalise_iban(a.iban) for a in supplier.bank_accounts if a.verified),
        )
        for supplier in suppliers
    }


def _entry(invoice: OpenInvoice, accounts: dict[str, Account]) -> Payment | Skipped:
    if invoice.amount_due <= 0:
        return Skipped(invoice, "nothing_to_pay")
    vat_id = invoice.seller_vat_id
    account = None if vat_id is None else accounts.get(normalise_vat_id(vat_id))
    if account is None:
        return Skipped(invoice, "unknown_supplier")
    if invoice.payee_iban is None:
        # For example direct debit: a transfer would pay it twice.
        return Skipped(invoice, "no_payee_iban")
    named = normalise_iban(invoice.payee_iban)
    # The registry's own string, not the invoice's.
    verified = next((iban for iban in account.ibans if iban == named), None)
    if verified is None:
        return Skipped(invoice, "iban_not_verified")
    return Payment(invoice, account.name, verified)


def plan(
    invoices: Iterable[OpenInvoice], accounts: dict[str, Account]
) -> tuple[list[Payment], list[Skipped]]:
    """The payments, soonest pay-by day first, and what is left out and why."""
    entries = [_entry(invoice, accounts) for invoice in invoices]
    payments = sorted(
        (entry for entry in entries if isinstance(entry, Payment)),
        key=lambda p: (p.pay_by or date.max, p.recipient, p.invoice.number),
    )
    return payments, [entry for entry in entries if isinstance(entry, Skipped)]


def _text(value: str) -> str:
    return f"'{value}" if value.startswith(FORMULA_STARTS) else value


def _day(value: date | None) -> str:
    return "" if value is None else f"{value:%d.%m.%Y}"


def _amount(value: Decimal) -> str:
    return f"{value:.2f}".replace(".", ",")


def build_csv(payments: Iterable[Payment]) -> bytes:
    """Semicolons, decimal commas and a byte order mark, as German spreadsheets expect."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
    writer.writerow(HEADER)
    for payment in payments:
        invoice = payment.invoice
        writer.writerow(
            (
                _text(payment.recipient),
                payment.iban,
                _amount(payment.amount),
                _text(invoice.currency),
                _text(f"{invoice.number} vom {_day(invoice.issue_date)}"),
                _day(payment.pay_by),
                _day(invoice.due_date),
                _amount(invoice.amount_due),
                _amount(invoice.discount.amount) if invoice.discount else "",
            )
        )
    return out.getvalue().encode("utf-8-sig")
