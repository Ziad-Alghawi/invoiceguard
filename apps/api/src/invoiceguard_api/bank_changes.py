"""Bank change requests (P3c, ADR-035): a new IBAN of a known supplier is never saved by the
checks. It becomes a request that blocks payment of its invoice until an approver, who is not
the requester, confirms it after calling the number in the master data.

This module holds what processing, the review rules and the invoice views read; the endpoints
that decide a request are in bank_change_routes.py.
"""

import uuid
from collections.abc import Iterable
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from invoiceguard_api.models import (
    AuditEvent,
    BankChangeRequest,
    BankChangeStatus,
    Invoice,
    InvoiceStatus,
    Supplier,
    User,
)

REQUESTED_ACTION = "invoice.bank_change_requested"
CONFIRMED_ACTION = "invoice.bank_change_confirmed"
REJECTED_ACTION = "invoice.bank_change_rejected"

# While a request has one of these statuses, its invoice cannot be approved or overridden.
BLOCKING = (BankChangeStatus.OPEN, BankChangeStatus.REJECTED)


def open_request(
    session: Session,
    invoice_id: uuid.UUID,
    supplier_id: uuid.UUID,
    iban: str,
    *,
    uploader: tuple[uuid.UUID, str] | None,
) -> None:
    """Add the invoice's request for this IBAN unless it has one already (a reopened or rerun
    invoice keeps its request, decided or not). The uploader (id, email) is the requester;
    without one, a user has to take the request on before it can be confirmed."""
    existing = session.scalar(
        select(BankChangeRequest.id).where(
            BankChangeRequest.invoice_id == invoice_id, BankChangeRequest.iban == iban
        )
    )
    if existing is not None:
        return
    supplier = session.get_one(Supplier, supplier_id)
    request = BankChangeRequest(
        id=uuid.uuid4(),
        invoice_id=invoice_id,
        supplier_id=supplier_id,
        iban=iban,
        status=BankChangeStatus.OPEN,
        master_phone=supplier.phone,
        requested_by=None if uploader is None else uploader[0],
    )
    session.add(request)
    session.add(
        AuditEvent(
            actor="system" if uploader is None else uploader[1],
            user_id=request.requested_by,
            action=REQUESTED_ACTION,
            entity_type="invoice",
            entity_id=str(invoice_id),
            details={"request_id": str(request.id), "iban": iban, "supplier_id": str(supplier_id)},
        )
    )


def payment_block(session: Session, invoice_id: uuid.UUID) -> str | None:
    """Why the invoice must not be approved because of its bank account, or None."""
    statuses = set(
        session.scalars(
            select(BankChangeRequest.status).where(
                BankChangeRequest.invoice_id == invoice_id,
                BankChangeRequest.status.in_(BLOCKING),
            )
        )
    )
    if BankChangeStatus.REJECTED in statuses:
        return "The new bank account of this invoice was rejected; it cannot be paid."
    if statuses:
        return (
            "This invoice names a new bank account; an approver has to confirm the bank change "
            "request after a call-back before it can be approved."
        )
    return None


def open_request_invoices(session: Session, invoice_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Which of the invoices wait for a bank change decision; a rejected invoice waits for none."""
    return set(
        session.scalars(
            select(BankChangeRequest.invoice_id)
            .join(Invoice, Invoice.id == BankChangeRequest.invoice_id)
            .where(
                BankChangeRequest.invoice_id.in_(list(invoice_ids)),
                BankChangeRequest.status == BankChangeStatus.OPEN,
                Invoice.status != InvoiceStatus.REJECTED,
            )
        )
    )


class BankChangeOut(BaseModel):
    id: uuid.UUID
    status: BankChangeStatus
    iban: str
    supplier_id: uuid.UUID
    supplier_name: str
    # The number to call, from the master data; null when the supplier has none, and then the
    # request cannot be confirmed. Never read from the invoice.
    phone: str | None
    # Emails; null until someone requested or decided it.
    requested_by: str | None
    decided_by: str | None
    decided_at: datetime | None
    contact_name: str | None
    called_phone: str | None
    note: str | None
    created_at: datetime


def invoice_requests(session: Session, invoice_id: uuid.UUID) -> list[BankChangeOut]:
    """The invoice's requests, oldest first."""
    requester, decider = aliased(User), aliased(User)
    rows = session.execute(
        select(BankChangeRequest, Supplier, requester.email, decider.email)
        .join(Supplier, Supplier.id == BankChangeRequest.supplier_id)
        .outerjoin(requester, requester.id == BankChangeRequest.requested_by)
        .outerjoin(decider, decider.id == BankChangeRequest.decided_by)
        .where(BankChangeRequest.invoice_id == invoice_id)
        .order_by(BankChangeRequest.created_at, BankChangeRequest.id)
    )
    return [
        BankChangeOut(
            id=request.id,
            status=request.status,
            iban=request.iban,
            supplier_id=supplier.id,
            supplier_name=supplier.name,
            phone=request.master_phone or supplier.phone,
            requested_by=requested_by,
            decided_by=decided_by,
            decided_at=request.decided_at,
            contact_name=request.contact_name,
            called_phone=request.called_phone,
            note=request.note,
            created_at=request.created_at,
        )
        for request, supplier, requested_by, decided_by in rows
    ]
