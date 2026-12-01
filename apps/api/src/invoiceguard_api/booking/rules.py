"""Learned supplier rules (ADR-039): which account a supplier's item is booked to, suggested by
counting the corrections people made, and used only after an approver accepted it.

Suggestions are computed from the bookings of approved invoices when asked; nothing is stored
until a person accepts one. A rule only pre-fills a line's account: no check, the IBAN registry,
the amounts and the payment list never read it.
"""

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from invoiceguard_api.checks.supplier import normalise_vat_id
from invoiceguard_api.models import Booking, BookingSource, Supplier, SupplierRule

# Approved invoices in a row with the same account before a rule is suggested.
MIN_INVOICES = 2

_MONTHS = (
    "januar|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember"
    "|january|february|march|may|june|july|october|december"
)
# What changes from one invoice of a recurring item to the next: dates, years, month names.
_PERIODS = re.compile(
    rf"\b(?:\d{{1,2}}[./]\d{{1,2}}[./](?:\d{{4}}|\d{{2}})|\d{{1,2}}[./-]20[23]\d|20[23]\d|{_MONTHS})\b"
)


def rule_key(text: str) -> str:
    """The item name of a line without its period: what a rule is for."""
    folded = text.casefold()
    key = " ".join(_PERIODS.sub(" ", folded).split()).strip(" ,;:-/")
    # A line that is only a period stays as it is, not an empty key that matches everything.
    return key or folded


@dataclass(frozen=True)
class Correction:
    """One booked line as the suggestion counts it."""

    invoice_id: uuid.UUID | None
    text: str
    account: str
    suggested_account: str | None


@dataclass(frozen=True)
class RuleSuggestion:
    line_key: str
    # The newest line text behind it, to show what the key stands for.
    example_text: str
    account: str
    invoices: int
    corrections: int


def suggest(newest_first: Sequence[Correction]) -> list[RuleSuggestion]:
    """Per key: the newest account and the unbroken run of invoices that booked it."""
    by_key: dict[str, list[Correction]] = {}
    for booked in newest_first:
        by_key.setdefault(rule_key(booked.text), []).append(booked)
    found = []
    for key, bookings in sorted(by_key.items()):
        account = bookings[0].account
        run = []
        for booked in bookings:
            if booked.account != account:
                break
            run.append(booked)
        invoices = {booked.invoice_id for booked in run}
        corrected = {
            booked.invoice_id
            for booked in run
            if booked.suggested_account not in (None, booked.account)
        }
        if len(invoices) >= MIN_INVOICES and corrected:
            found.append(
                RuleSuggestion(key, bookings[0].text, account, len(invoices), len(corrected))
            )
    return found


def suggestions_for(session: Session, supplier: Supplier) -> list[RuleSuggestion]:
    """Open suggestions: not those a rule (active or switched off) already covers."""
    rows = session.execute(
        select(Booking.invoice_id, Booking.text, Booking.account, Booking.suggested_account)
        .where(
            Booking.supplier_vat_id == normalise_vat_id(supplier.vat_id),
            Booking.source == BookingSource.INVOICE,
            # Never from an invoice that failed the prompt-injection check (ASI06).
            Booking.searchable,
        )
        .order_by(Booking.created_at.desc(), Booking.id.desc())
    ).all()
    known = {(rule.line_key, rule.account) for rule in rules_of(session, supplier.id)}
    return [
        found
        for found in suggest([Correction(*row) for row in rows])
        if (found.line_key, found.account) not in known
    ]


def rules_of(session: Session, supplier_id: uuid.UUID) -> list[SupplierRule]:
    """Every version of every rule, by item, newest version first."""
    return list(
        session.scalars(
            select(SupplierRule)
            .where(SupplierRule.supplier_id == supplier_id)
            .order_by(SupplierRule.line_key, SupplierRule.version.desc())
        )
    )


def active_rules(session: Session, vat_id: str | None) -> dict[str, SupplierRule]:
    """The supplier's active rules by key; empty for an unknown supplier."""
    if vat_id is None:
        return {}
    rules = session.scalars(
        select(SupplierRule)
        .join(Supplier, Supplier.id == SupplierRule.supplier_id)
        .where(Supplier.vat_id == normalise_vat_id(vat_id), SupplierRule.active)
    )
    return {rule.line_key: rule for rule in rules}
