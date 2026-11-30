"""Early-payment discounts (Skonto) by code (ADR-036): the `#SKONTO#` lines XRechnung puts into
the payment terms (BT-20, rule BR-DE-18), and what each stated term is worth in money.

The text comes from the invoice and is untrusted; only numbers that match the pattern are read.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from invoiceguard_api.parsing.model import CREDIT_NOTE_TYPE, ParsedInvoice, SkontoTerm

_LINE = re.compile(
    r"#SKONTO#TAGE=(?P<days>\d{1,4})#PROZENT=(?P<percent>\d{1,2}\.\d{2})"
    r"(#BASISBETRAG=(?P<base>\d{1,15}\.\d{2}))?#"
)
CENT = Decimal("0.01")
# A longer period is a broken term, not a discount.
MAX_DAYS = 3650


@dataclass(frozen=True)
class SkontoStep:
    """A discount that can be taken until a day."""

    until: date
    percent: Decimal
    amount: Decimal


def parse_skonto_lines(texts: Iterable[str]) -> tuple[SkontoTerm, ...]:
    """The `#SKONTO#` lines of the payment-term texts; any other line is free text."""
    found = []
    for text in texts:
        for line in text.splitlines():
            match = _LINE.fullmatch(line.strip())
            if match:
                base = match["base"]
                found.append(
                    SkontoTerm(
                        percent=Decimal(match["percent"]),
                        days=int(match["days"]),
                        base_amount=None if base is None else Decimal(base),
                    )
                )
    return tuple(found)


def _step(term: SkontoTerm, invoice: ParsedInvoice) -> SkontoStep | None:
    until = term.until
    if until is None:
        if term.days is None or not 0 <= term.days <= MAX_DAYS:
            return None
        until = (term.from_date or invoice.issue_date) + timedelta(days=term.days)
    if not 0 < term.percent < 100 or until < invoice.issue_date:
        return None
    amount = term.amount
    if amount is None:
        base = invoice.amount_due if term.base_amount is None else term.base_amount
        amount = base * term.percent / 100
    # A discount of nothing, or of the whole amount to pay or more, is a broken term.
    if not 0 < amount < invoice.amount_due:
        return None
    return SkontoStep(
        until,
        term.percent.quantize(CENT, ROUND_HALF_UP),
        amount.quantize(CENT, ROUND_HALF_UP),
    )


def skonto_steps(invoice: ParsedInvoice) -> list[SkontoStep]:
    """The discounts of an invoice, earliest last day first, one per day (the larger amount).
    Days count from the issue date: paying by then is never late. A credit note has none."""
    if invoice.type_code == CREDIT_NOTE_TYPE:
        return []
    best: dict[date, SkontoStep] = {}
    for term in invoice.skonto:
        step = _step(term, invoice)
        if step and (step.until not in best or step.amount > best[step.until].amount):
            best[step.until] = step
    return [best[day] for day in sorted(best)]
