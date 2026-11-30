"""The Skonto and due view (ADR-036). Needs a logged-in user (ADR-011)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from invoiceguard_api import payments
from invoiceguard_api.auth import current_user
from invoiceguard_api.db import DbSession

router = APIRouter(prefix="/payments", tags=["payments"], dependencies=[Depends(current_user)])

DueSort = Literal["skonto", "due"]


class DueInvoiceOut(BaseModel):
    id: uuid.UUID
    supplier: str
    invoice_number: str
    currency: str
    amount_due: Decimal
    due_date: date | None
    # The discount that can still be taken; all three null when there is none.
    skonto_date: date | None
    skonto_percent: Decimal | None
    skonto_amount: Decimal | None


class DueOut(BaseModel):
    today: date
    # Open discounts on euro invoices: lost if they are paid late.
    at_stake_eur: Decimal
    invoices: list[DueInvoiceOut]


def _order(sort: DueSort, invoice: payments.OpenInvoice) -> tuple[date, date, str]:
    # Invoices without the date sort last.
    skonto = invoice.discount.until if invoice.discount else date.max
    due = invoice.due_date or date.max
    first, second = (skonto, due) if sort == "skonto" else (due, skonto)
    return first, second, invoice.number


@router.get("/due")
def due_invoices(session: DbSession, sort: DueSort = "skonto") -> DueOut:
    """Open approved invoices, the soonest discount or due date first."""
    day = payments.today()
    invoices = sorted(payments.open_invoices(session, day), key=lambda i: _order(sort, i))
    return DueOut(
        today=day,
        at_stake_eur=payments.at_stake_eur(invoices),
        invoices=[
            DueInvoiceOut(
                id=i.id,
                supplier=i.supplier,
                invoice_number=i.number,
                currency=i.currency,
                amount_due=i.amount_due,
                due_date=i.due_date,
                skonto_date=i.discount.until if i.discount else None,
                skonto_percent=i.discount.percent if i.discount else None,
                skonto_amount=i.discount.amount if i.discount else None,
            )
            for i in invoices
        ],
    )
