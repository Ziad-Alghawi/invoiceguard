"""Deciding a bank change request (ADR-035): take it on, confirm it after a call-back, or reject
it. Confirm and reject are for approvers; whoever requested it never confirms it.

Each runs under the invoice's advisory lock, like a review decision. Confirm is the only way a
new IBAN enters the supplier registry; it then queues "run again" for the blocked invoices, so
the checks run on the new master data.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.bank_changes import (
    CONFIRMED_ACTION,
    REJECTED_ACTION,
    REQUESTED_ACTION,
    BankChangeOut,
    invoice_requests,
)
from invoiceguard_api.checks.iban import normalise_iban
from invoiceguard_api.db import DbSession
from invoiceguard_api.invoices import ErrorOut
from invoiceguard_api.jobs import enqueue
from invoiceguard_api.models import (
    AuditEvent,
    BankChangeRequest,
    BankChangeStatus,
    Invoice,
    InvoiceStatus,
    JobKind,
    SecuritySeverity,
    Supplier,
    SupplierBankAccount,
    User,
    UserRole,
)
from invoiceguard_api.processing import Decision, rerun_refusal
from invoiceguard_api.review import Reason, ReasonIn, lock_for_decision
from invoiceguard_api.security import (
    BANK_CHANGE_CONFIRMED,
    BANK_CHANGE_REJECTED,
    SELF_APPROVAL,
    forbidden_event,
    refuse,
    security_event,
)

router = APIRouter(
    prefix="/invoices/{invoice_id}/bank-changes/{request_id}",
    tags=["bank changes"],
    dependencies=[Depends(current_user)],
)

RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice or request"},
    status.HTTP_409_CONFLICT: {
        "model": ErrorOut,
        "description": "Already decided, not yet requested, no phone number, or invoice busy",
    },
}
APPROVER_RESPONSES: dict[int | str, dict[str, Any]] = {
    **RESPONSES,
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorOut,
        "description": "Not an approver, or the requester",
    },
}


class ConfirmBankChangeIn(BaseModel):
    """The call-back. There is no phone field: the number comes from the master data."""

    model_config = ConfigDict(extra="forbid")

    # Who was called.
    contact_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ]
    note: Reason


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _open_request(
    session: Session, invoice_id: uuid.UUID, request_id: uuid.UUID
) -> BankChangeRequest:
    found = session.get(BankChangeRequest, request_id, with_for_update=True, populate_existing=True)
    if found is None or found.invoice_id != invoice_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bank change request not found.")
    if found.status is not BankChangeStatus.OPEN:
        raise _conflict(f"The bank change request is already {found.status.value}.")
    return found


def _require_approver(session: Session, request: Request, user: User) -> None:
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can decide a bank change request.",
        )


def _audit(
    user: User,
    invoice: Invoice,
    action: str,
    change: BankChangeRequest,
    reason: str | None,
    **details: Any,
) -> AuditEvent:
    return AuditEvent(
        actor=user.email,
        user_id=user.id,
        action=action,
        entity_type="invoice",
        entity_id=str(invoice.id),
        reason=reason,
        details={
            "request_id": str(change.id),
            "iban": change.iban,
            "supplier_id": str(change.supplier_id),
            **details,
        },
    )


def _result(session: Session, invoice_id: uuid.UUID) -> list[BankChangeOut]:
    session.commit()
    return invoice_requests(session, invoice_id)


@router.post("/submit", responses=RESPONSES)
def submit_bank_change(
    invoice_id: uuid.UUID,
    request_id: uuid.UUID,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> list[BankChangeOut]:
    """Take on a request nobody made (a mailed or sample invoice): the user becomes its
    requester, and a different approver confirms it."""
    invoice = lock_for_decision(session, request, invoice_id)
    change = _open_request(session, invoice_id, request_id)
    if change.requested_by is not None:
        raise _conflict("Someone has already requested this bank change.")
    change.requested_by = user.id
    session.add(_audit(user, invoice, REQUESTED_ACTION, change, None))
    return _result(session, invoice_id)


def _save_account(session: Session, change: BankChangeRequest, user: User) -> None:
    """The one place a new IBAN enters the registry (ADR-035)."""
    account = next(
        (
            account
            for account in session.scalars(
                select(SupplierBankAccount).where(
                    SupplierBankAccount.supplier_id == change.supplier_id
                )
            )
            if normalise_iban(account.iban) == change.iban
        ),
        None,
    )
    if account is None:
        account = SupplierBankAccount(supplier_id=change.supplier_id, iban=change.iban)
        session.add(account)
    elif account.verified:
        return
    account.verified = True
    account.since = datetime.now(UTC).date()
    account.verified_by = f"{user.email} (call-back)"


def _queue_rerun(session: Session, request: Request, invoice: Invoice, user: User) -> None:
    """Run a blocked invoice again, so its checks see the confirmed account (ADR-030)."""
    if invoice.status is not InvoiceStatus.BLOCKED or rerun_refusal(session, invoice):
        return
    decision: Decision = {
        "action": "rerun",
        "user_id": str(user.id),
        "actor": user.email,
        "status_before": invoice.status.value,
        "reason": None,
    }
    enqueue(
        session,
        JobKind.RERUN,
        request.app.state.settings.job_max_attempts,
        invoice_id=invoice.id,
        payload={"decision": dict(decision)},
    )


@router.post("/confirm", responses=APPROVER_RESPONSES)
def confirm_bank_change(
    invoice_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ConfirmBankChangeIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> list[BankChangeOut]:
    """Approver only, never the requester: record the call-back and add the IBAN to the
    supplier's verified accounts. Other open requests for the same supplier and IBAN are
    confirmed with it, and the blocked invoices are queued to run again."""
    _require_approver(session, request, user)
    invoice = lock_for_decision(session, request, invoice_id)
    change = _open_request(session, invoice_id, request_id)
    if invoice.status is InvoiceStatus.REJECTED:
        raise _conflict("The invoice is rejected; reopen it before confirming its bank account.")
    if change.requested_by is None:
        raise _conflict("Nobody has requested this bank change yet; one user requests it first.")
    if change.requested_by == user.id:
        attempt = security_event(
            SELF_APPROVAL,
            SecuritySeverity.HIGH,
            invoice_id=invoice.id,
            user_id=user.id,
            action="confirm_bank_change",
            path=request.url.path,
        )
        raise refuse(
            session,
            attempt,
            "You requested this bank change; a different approver has to confirm it (four eyes).",
        )
    phone = change.master_phone or session.get_one(Supplier, change.supplier_id).phone
    if phone is None:
        raise _conflict(
            "The supplier has no phone number in the master data to call back; never use a "
            "number from the invoice."
        )

    _save_account(session, change, user)
    siblings = session.execute(
        select(BankChangeRequest, Invoice)
        .join(Invoice, Invoice.id == BankChangeRequest.invoice_id)
        .where(
            BankChangeRequest.supplier_id == change.supplier_id,
            BankChangeRequest.iban == change.iban,
            BankChangeRequest.status == BankChangeStatus.OPEN,
            BankChangeRequest.id != change.id,
            BankChangeRequest.requested_by.is_(None) | (BankChangeRequest.requested_by != user.id),
            Invoice.status != InvoiceStatus.REJECTED,
        )
        .with_for_update(of=BankChangeRequest)
    ).all()
    decided = [(change, invoice), *((row[0], row[1]) for row in siblings)]
    for item, its_invoice in decided:
        # A sibling nobody requested takes the requester of the request that was confirmed.
        item.requested_by = item.requested_by or change.requested_by
        item.status = BankChangeStatus.CONFIRMED
        item.decided_by = user.id
        item.decided_at = datetime.now(UTC)
        item.contact_name = body.contact_name
        item.called_phone = phone
        item.note = body.note
        session.add(
            _audit(
                user,
                its_invoice,
                CONFIRMED_ACTION,
                item,
                body.note,
                contact_name=body.contact_name,
                called_phone=phone,
            )
        )
        session.add(
            security_event(
                BANK_CHANGE_CONFIRMED,
                SecuritySeverity.MEDIUM,
                invoice_id=its_invoice.id,
                user_id=user.id,
                iban=item.iban,
                supplier_id=str(item.supplier_id),
            )
        )
    session.flush()
    for _, its_invoice in decided:
        _queue_rerun(session, request, its_invoice, user)
    return _result(session, invoice_id)


@router.post("/reject", responses=APPROVER_RESPONSES)
def reject_bank_change(
    invoice_id: uuid.UUID,
    request_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> list[BankChangeOut]:
    """Approver only: the account is not the supplier's. The registry stays as it is and the
    invoice can no longer be approved."""
    _require_approver(session, request, user)
    invoice = lock_for_decision(session, request, invoice_id)
    change = _open_request(session, invoice_id, request_id)
    change.status = BankChangeStatus.REJECTED
    change.decided_by = user.id
    change.decided_at = datetime.now(UTC)
    change.note = body.reason
    session.add(_audit(user, invoice, REJECTED_ACTION, change, body.reason))
    session.add(
        security_event(
            BANK_CHANGE_REJECTED,
            SecuritySeverity.HIGH,
            invoice_id=invoice.id,
            user_id=user.id,
            iban=change.iban,
            supplier_id=str(change.supplier_id),
        )
    )
    return _result(session, invoice_id)
