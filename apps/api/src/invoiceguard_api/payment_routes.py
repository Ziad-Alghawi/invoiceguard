"""The Skonto and due view and the payment proposal list (ADR-036). Needs a logged-in user
(ADR-011); the list is for approvers only.

Creating a list locks the open invoices, stores the CSV and marks them, in one transaction, so
two requests at the same moment cannot both list an invoice (as the DATEV export, ADR-013).
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select

from invoiceguard_api import payment_list, payments
from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.db import DbSession
from invoiceguard_api.invoices import ErrorOut, attachment
from invoiceguard_api.models import (
    AuditEvent,
    Invoice,
    InvoiceStatus,
    PaymentList,
    User,
    UserRole,
)
from invoiceguard_api.security import forbidden_event, refuse

router = APIRouter(prefix="/payments", tags=["payments"], dependencies=[Depends(current_user)])

DueSort = Literal["skonto", "due"]
MEDIA_TYPE = "text/csv; charset=utf-8"
FORBIDDEN: dict[int | str, dict[str, Any]] = {
    status.HTTP_403_FORBIDDEN: {"model": ErrorOut, "description": "Not an approver"},
}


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
    # Not approved yet, with an open discount; not part of `at_stake_eur`.
    waiting: list[DueInvoiceOut]


def _order(sort: DueSort, invoice: payments.OpenInvoice) -> tuple[date, date, str]:
    # Invoices without the date sort last.
    skonto = invoice.discount.until if invoice.discount else date.max
    due = invoice.due_date or date.max
    first, second = (skonto, due) if sort == "skonto" else (due, skonto)
    return first, second, invoice.number


def _due_out(invoice: payments.OpenInvoice) -> DueInvoiceOut:
    discount = invoice.discount
    return DueInvoiceOut(
        id=invoice.id,
        supplier=invoice.supplier,
        invoice_number=invoice.number,
        currency=invoice.currency,
        amount_due=invoice.amount_due,
        due_date=invoice.due_date,
        skonto_date=discount.until if discount else None,
        skonto_percent=discount.percent if discount else None,
        skonto_amount=discount.amount if discount else None,
    )


@router.get("/due")
def due_invoices(session: DbSession, sort: DueSort = "skonto") -> DueOut:
    """Open approved invoices, the soonest discount or due date first, and those still waiting
    for approval while their discount is open."""
    day = payments.today()
    invoices = sorted(payments.open_invoices(session, day), key=lambda i: _order(sort, i))
    waiting = sorted(payments.waiting_invoices(session, day), key=lambda i: _order("skonto", i))
    return DueOut(
        today=day,
        at_stake_eur=payments.at_stake_eur(invoices),
        invoices=[_due_out(invoice) for invoice in invoices],
        waiting=[_due_out(invoice) for invoice in waiting],
    )


class SkippedOut(BaseModel):
    invoice_id: uuid.UUID
    supplier: str
    invoice_number: str
    reason: payment_list.SkipReason


class PaymentListOut(BaseModel):
    # Both null when every open invoice was left out: no list is stored then.
    id: uuid.UUID | None
    file_url: str | None
    invoice_count: int
    skipped: list[SkippedOut]


def _approver(session: DbSession, user: User, request: Request) -> None:
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can use payment lists.",
        )


def _event(
    user: User, action: str, entity_type: str, entity_id: uuid.UUID, **details: object
) -> AuditEvent:
    return AuditEvent(
        actor=user.email,
        user_id=user.id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=details,
    )


@router.post(
    "/lists",
    status_code=status.HTTP_201_CREATED,
    responses={
        **FORBIDDEN,
        status.HTTP_200_OK: {"description": "Every open invoice was left out"},
        status.HTTP_409_CONFLICT: {"model": ErrorOut, "description": "No open approved invoice"},
    },
)
def create_payment_list(
    session: DbSession, user: CurrentUser, request: Request, response: Response
) -> PaymentListOut:
    """Approver only: put the open approved invoices on a new payment proposal list."""
    _approver(session, user, request)
    locked = {
        invoice.id: invoice
        for invoice in session.scalars(
            select(Invoice)
            .where(Invoice.status == InvoiceStatus.APPROVED, Invoice.payment_list_id.is_(None))
            .order_by(Invoice.id)
            .with_for_update()
        )
    }
    day = payments.today()
    pending = [i for i in payments.open_invoices(session, day) if i.id in locked]
    if not pending:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "No approved invoices are waiting to be paid."
        )
    listed, skipped = payment_list.plan(pending, payment_list.registry(session))
    left_out = [
        SkippedOut(
            invoice_id=s.invoice.id,
            supplier=s.invoice.supplier,
            invoice_number=s.invoice.number,
            reason=s.reason,
        )
        for s in skipped
    ]
    if not listed:
        response.status_code = status.HTTP_200_OK
        return PaymentListOut(id=None, file_url=None, invoice_count=0, skipped=left_out)
    created_at = datetime.now(UTC)
    stored = PaymentList(
        id=uuid.uuid4(),
        created_at=created_at,
        user_id=user.id,
        invoice_count=len(listed),
        filename=f"Zahlungsvorschlag_{created_at:%Y%m%d_%H%M%S}.csv",
        content=payment_list.build_csv(listed),
    )
    session.add(stored)
    session.flush()
    session.add(
        _event(
            user,
            "payment_list.created",
            "payment_list",
            stored.id,
            invoice_ids=[str(p.invoice.id) for p in listed],
            skipped={str(s.invoice.id): s.reason for s in skipped},
        )
    )
    for payment in listed:
        locked[payment.invoice.id].payment_list_id = stored.id
        session.add(
            _event(
                user,
                "invoice.listed_for_payment",
                "invoice",
                payment.invoice.id,
                payment_list_id=str(stored.id),
                iban=payment.iban,
                amount=str(payment.amount),
            )
        )
    session.commit()
    file_url = request.app.url_path_for("get_payment_list_file", list_id=stored.id)
    response.headers["Location"] = file_url
    return PaymentListOut(
        id=stored.id, file_url=file_url, invoice_count=len(listed), skipped=left_out
    )


@router.get(
    "/lists/{list_id}/file",
    response_class=Response,
    responses={
        **FORBIDDEN,
        status.HTTP_200_OK: {"content": {"text/csv": {}}},
        status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown list"},
    },
)
def get_payment_list_file(
    list_id: uuid.UUID, session: DbSession, user: CurrentUser, request: Request
) -> Response:
    """Approver only: the CSV byte for byte as created; every download is audited."""
    _approver(session, user, request)
    stored = session.get(PaymentList, list_id)
    if stored is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment list not found.")
    session.add(_event(user, "payment_list.downloaded", "payment_list", stored.id))
    session.commit()
    return Response(
        stored.content,
        media_type=MEDIA_TYPE,
        headers={
            "Content-Disposition": attachment(stored.filename),
            "X-Content-Type-Options": "nosniff",
        },
    )
