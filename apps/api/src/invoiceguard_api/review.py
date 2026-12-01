"""Human review (ADR-003, ADR-012, ADR-015, ADR-016): approve, reject, the four-eyes
override of a blocked invoice, reopening a rejected invoice, and the audit history.

A logged-in user decides; nothing else sets a decision's status. A `ready` invoice is approved
by one person. A `blocked` invoice (at least one failed check) needs two: a reviewer requests an
override with a reason (`override_requested`), and a different user with the approver role
confirms it (`approved`) or declines it (back to `blocked`), each with a reason. The endpoints
check these rules under the invoice's advisory lock, then resume the invoice's paused graph
thread with the decision; the graph's decide node checks the four-eyes rule again and writes
the status and the audit row in one transaction. The lock makes two users clicking at the same
time decide one after the other, so the second one gets a 409.

Approving (`/approve`, `/override/confirm`) can carry the SKR03 account the user chose for each
line (ADR-020): all lines or none, each an account of the chart. The decide node stores them with
the decision, next to the top suggestion at that moment.

Any user can reopen a `rejected` invoice with a reason: the same resume, after which the graph
reads and checks the invoice again and pauses it at review. An approved invoice is never
reopened: it may already be in a DATEV export.
"""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.bank_changes import payment_block
from invoiceguard_api.booking.accounts import ACCOUNTS
from invoiceguard_api.booking.lines import invoice_lines
from invoiceguard_api.booking.record import BookingChoice
from invoiceguard_api.booking.rules import active_rules, rule_key
from invoiceguard_api.booking.suggest import seller_vat_id, suggest_invoice
from invoiceguard_api.checkpoints import InvoiceBusy, lock_invoice
from invoiceguard_api.db import DbSession
from invoiceguard_api.invoices import ErrorOut, InvoiceOut, get_invoice_or_404
from invoiceguard_api.jobs import enqueue
from invoiceguard_api.models import (
    AuditEvent,
    Invoice,
    InvoiceStatus,
    JobKind,
    SecuritySeverity,
    User,
    UserRole,
)
from invoiceguard_api.processing import (
    IN_REVIEW,
    Action,
    Decision,
    apply_decision,
    failed_checks,
    override_requester,
    rerun_refusal,
)
from invoiceguard_api.routing import (
    Plan,
    RoutingRefused,
    approval_steps,
    plan_approval,
)
from invoiceguard_api.security import SELF_APPROVAL, forbidden_event, refuse, security_event
from invoiceguard_api.services import add_follow_ups
from invoiceguard_api.status_reasons import ReasonCode, reason_code

router = APIRouter(prefix="/invoices", tags=["review"], dependencies=[Depends(current_user)])

# Leading and trailing spaces are removed; a reason of only spaces is empty and refused.
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]

# Every status a thread waits at review in (ready, blocked, failed, awaiting_extraction,
# override_requested); not while processing: the run would overwrite the decision with its result.
REJECTABLE = IN_REVIEW
INVOICE_BUSY = "The invoice is being processed or decided right now; try again in a moment."

DECISION_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"},
    status.HTTP_409_CONFLICT: {
        "model": ErrorOut,
        "description": "Not in a status that allows this decision, or the invoice is busy",
    },
}
OVERRIDE_DECISION_RESPONSES: dict[int | str, dict[str, Any]] = {
    **DECISION_RESPONSES,
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorOut,
        "description": "Not an approver, or the user who requested the override",
    },
}


def _known_account(number: str) -> str:
    if number not in ACCOUNTS:
        raise ValueError(f"{number} is not an account of the chart")
    return number


Account = Annotated[str, AfterValidator(_known_account)]
# More lines than any invoice we have seen; a bound on the request, not a business rule.
MAX_LINES = 500


class BookingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_no: int = Field(ge=1)
    account: Account


class ApproveIn(BaseModel):
    # A blocked invoice is approved through the override endpoints, so an `override_reason`
    # from an older client is refused (422) instead of ignored.
    model_config = ConfigDict(extra="forbid")

    # The account per line (ADR-020): every line once, or none.
    bookings: list[BookingIn] = Field(default_factory=list, max_length=MAX_LINES)


class ReasonIn(BaseModel):
    reason: Reason


class ConfirmIn(ReasonIn):
    bookings: list[BookingIn] = Field(default_factory=list, max_length=MAX_LINES)


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    actor: str
    action: str
    status_before: str | None
    status_after: str | None
    reason: str | None
    details: dict[str, Any]

    # As InvoiceOut.status_reason_code: the code of a reason processing wrote (ADR-027).
    @computed_field  # type: ignore[prop-decorator]
    @property
    def reason_code(self) -> ReasonCode | None:
        return reason_code(self.reason)[0]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def reason_checks(self) -> list[str]:
        return reason_code(self.reason)[1]


def lock_for_decision(session: Session, request: Request, invoice_id: uuid.UUID) -> Invoice:
    """The invoice under its advisory lock, held until the request's transaction ends.

    A run (an LLM extraction can take minutes) or another decision, in any api pod, may hold
    the lock: after `decision_lock_timeout_ms` the request gives up with a 409.
    """
    timeout_ms = request.app.state.settings.decision_lock_timeout_ms
    try:
        lock_invoice(session, invoice_id, timeout_ms)
    except InvoiceBusy:
        raise _conflict(INVOICE_BUSY) from None
    invoice = session.get(Invoice, invoice_id, populate_existing=True)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found.")
    return invoice


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def _require_status(invoice: Invoice, expected: InvoiceStatus, action: str) -> None:
    if invoice.status is not expected:
        raise _conflict(
            f"The invoice is {invoice.status.value}; only {expected.value} invoices can {action}."
        )


def _require_payable(session: Session, invoice: Invoice) -> None:
    """409 while a bank change request of the invoice is open or rejected (ADR-035)."""
    if blocked := payment_block(session, invoice.id):
        raise _conflict(blocked)


def _route(session: Session, invoice: Invoice, user: User, bookings: list[BookingIn]) -> Plan:
    """What this user's approval does under the rules (ADR-037); 403 when they may not."""
    try:
        plan = plan_approval(session, invoice.id, user)
    except RoutingRefused as error:
        if error.code != "own_invoice":
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from None
        attempt = security_event(
            SELF_APPROVAL,
            SecuritySeverity.HIGH,
            invoice_id=invoice.id,
            user_id=user.id,
            as_deputy=True,
        )
        raise refuse(session, attempt, str(error)) from None
    if not plan.final and bookings:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Accounts are chosen with the final approval, not with the first of two.",
        )
    return plan


def _decision(
    user: User,
    invoice: Invoice,
    action: Action,
    reason: str | None,
    bookings: list[BookingChoice] | None = None,
) -> Decision:
    decision: Decision = {
        "action": action,
        "user_id": str(user.id),
        "actor": user.email,
        "status_before": invoice.status.value,
        "reason": reason,
    }
    if bookings:
        decision["bookings"] = bookings
    return decision


def _choices(
    session: Session, request: Request, invoice: Invoice, bookings: list[BookingIn]
) -> list[BookingChoice]:
    """The chosen accounts with the top suggestion per line; 422 unless every line of the
    invoice is there exactly once."""
    if not bookings:
        return []
    lines = [line.line_no for line in invoice_lines(session, invoice.id)]
    chosen = [booking.line_no for booking in bookings]
    if sorted(chosen) != lines:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Choose one account for each line: lines {lines}, got {sorted(chosen)}.",
        )
    model = request.app.state.settings.embedding_model
    rules = active_rules(session, seller_vat_id(session, invoice.id))
    # What the reviewer saw pre-filled: an active supplier rule beats the vote (ADR-039).
    prefilled: dict[int, tuple[str | None, int | None]] = {}
    for line in suggest_invoice(session, model, invoice.id):
        if rule := rules.get(rule_key(line.text)):
            prefilled[line.line_no] = (rule.account, rule.version)
        else:
            top = line.suggestions[0].account if line.suggestions else None
            prefilled[line.line_no] = (top, None)
    choices = []
    for booking in bookings:
        suggested, version = prefilled[booking.line_no]
        choice: BookingChoice = {
            "line_no": booking.line_no,
            "account": booking.account,
            "suggested_account": suggested,
        }
        if version is not None and booking.account == suggested:
            choice["rule_version"] = version
        choices.append(choice)
    return choices


def _resume(session: Session, request: Request, invoice: Invoice, decision: Decision) -> InvoiceOut:
    apply_decision(request.app.state.services.processing, invoice.id, decision)
    # The graph committed on its own connection; read the result, then release the lock.
    session.refresh(invoice)
    session.commit()
    return InvoiceOut.model_validate(invoice)


@router.post("/{invoice_id}/approve", responses=DECISION_RESPONSES)
def approve_invoice(
    invoice_id: uuid.UUID,
    body: ApproveIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> InvoiceOut:
    """Approve a `ready` invoice. A blocked invoice needs a four-eyes override instead.

    Under an approval rule (ADR-037) only the named approvers may; with two, the first approval
    leaves the invoice `ready`.
    """
    invoice = lock_for_decision(session, request, invoice_id)
    _require_payable(session, invoice)
    if invoice.status is InvoiceStatus.BLOCKED:
        failed = ", ".join(failed_checks(session, invoice.id))
        raise _conflict(
            f"The invoice is blocked by failed checks ({failed}); request an override with a "
            "reason, which a second person with the approver role confirms."
        )
    if invoice.status is InvoiceStatus.OVERRIDE_REQUESTED:
        raise _conflict(
            "An override is requested for this invoice; an approver confirms or declines it."
        )
    _require_status(invoice, InvoiceStatus.READY, "be approved")
    plan = _route(session, invoice, user, body.bookings)
    action: Action = "approve" if plan.final else "approve_step"
    choices = _choices(session, request, invoice, body.bookings)
    return _resume(session, request, invoice, _decision(user, invoice, action, None, choices))


@router.post("/{invoice_id}/reject", responses=DECISION_RESPONSES)
def reject_invoice(
    invoice_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> InvoiceOut:
    """Reject an invoice with a reason; it is then out of the review queue."""
    invoice = lock_for_decision(session, request, invoice_id)
    if invoice.status not in REJECTABLE:
        raise _conflict(
            f"The invoice is {invoice.status.value}; only ready, blocked, failed, "
            "awaiting_extraction or override_requested invoices can be rejected."
        )
    return _resume(session, request, invoice, _decision(user, invoice, "reject", body.reason))


@router.post("/{invoice_id}/override", responses=DECISION_RESPONSES)
def request_override(
    invoice_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> InvoiceOut:
    """Ask to approve a `blocked` invoice despite its failed checks, with a written reason.

    The invoice waits in `override_requested` until another user with the approver role
    confirms or declines the request.
    """
    invoice = lock_for_decision(session, request, invoice_id)
    _require_status(invoice, InvoiceStatus.BLOCKED, "get an override")
    _require_payable(session, invoice)
    if any(step.approver_id == user.id for step in approval_steps(session, invoice.id)):
        # Four eyes: the requester cannot confirm, so the rule could never be met.
        raise _conflict(
            "The approval rules name you for this invoice; someone else has to request the "
            "override, which you then confirm."
        )
    decision = _decision(user, invoice, "request_override", body.reason)
    return _resume(session, request, invoice, decision)


def _decide_override(
    session: Session,
    request: Request,
    user: User,
    invoice_id: uuid.UUID,
    action: Action,
    reason: str,
    bookings: list[BookingIn],
) -> InvoiceOut:
    """Confirm or decline a requested override: an approver, never the requester. Both
    refusals are written to the security log (R2-4)."""
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can decide an override.",
        )
    invoice = lock_for_decision(session, request, invoice_id)
    _require_status(invoice, InvoiceStatus.OVERRIDE_REQUESTED, "have an override decided")
    if override_requester(session, invoice.id) == user.id:
        attempt = security_event(
            SELF_APPROVAL,
            SecuritySeverity.HIGH,
            invoice_id=invoice.id,
            user_id=user.id,
            action=action,
            path=request.url.path,
        )
        # Committing also releases the invoice lock; nothing else was written.
        raise refuse(
            session,
            attempt,
            "You requested this override; a different approver has to decide it (four eyes).",
        )
    if action == "confirm_override":
        _require_payable(session, invoice)
        if not _route(session, invoice, user, bookings).final:
            action = "confirm_step"
    choices = _choices(session, request, invoice, bookings)
    return _resume(session, request, invoice, _decision(user, invoice, action, reason, choices))


@router.post("/{invoice_id}/override/confirm", responses=OVERRIDE_DECISION_RESPONSES)
def confirm_override(
    invoice_id: uuid.UUID,
    body: ConfirmIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> InvoiceOut:
    """Approver only: confirm another user's override request; the invoice is `approved`."""
    return _decide_override(
        session, request, user, invoice_id, "confirm_override", body.reason, body.bookings
    )


@router.post("/{invoice_id}/override/decline", responses=OVERRIDE_DECISION_RESPONSES)
def decline_override(
    invoice_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> InvoiceOut:
    """Approver only: decline an override request; the invoice is `blocked` again."""
    return _decide_override(session, request, user, invoice_id, "decline_override", body.reason, [])


@router.post("/{invoice_id}/reopen", responses=DECISION_RESPONSES)
def reopen_invoice(
    invoice_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> InvoiceOut:
    """Reopen a `rejected` invoice with a reason: its checks run again on the current master
    data and it is back in review. An approved invoice can never be reopened (409).

    A PDF without embedded XML is extracted again afterwards (with a model key, within the
    daily budget); poll `GET /invoices/{id}` while it is `awaiting_extraction` or `processing`.
    """
    invoice = lock_for_decision(session, request, invoice_id)
    if invoice.status is InvoiceStatus.APPROVED:
        raise _conflict(
            "Approved invoices cannot be reopened: they may already be in a DATEV export."
        )
    _require_status(invoice, InvoiceStatus.REJECTED, "be reopened")
    reopened = _resume(session, request, invoice, _decision(user, invoice, "reopen", body.reason))
    # Read again: the follow-up jobs (extraction, embedding, the agent) as after an upload.
    add_follow_ups(request.app.state.services, invoice.id)
    return reopened


RERUN_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_403_FORBIDDEN: {"model": ErrorOut, "description": "Not an approver"},
    status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"},
    status.HTTP_409_CONFLICT: {
        "model": ErrorOut,
        "description": "Not eligible, or already queued to run again",
    },
}
RERUN_QUEUED = "The invoice is already queued to run again."


@router.post("/{invoice_id}/rerun", status_code=status.HTTP_202_ACCEPTED, responses=RERUN_RESPONSES)
def rerun_invoice(
    invoice_id: uuid.UUID, session: DbSession, user: CurrentUser, request: Request
) -> InvoiceOut:
    """Approver only: run an invoice again whose KoSIT check was skipped (ready or blocked), or
    that failed (for example a failed extraction). A worker clears its fields and check results
    and reads and checks it again (ADR-030); poll `GET /invoices/{id}` until it is no longer
    `processing`. The audit log records the request and the run."""
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can run an invoice again.",
        )
    invoice = get_invoice_or_404(session, invoice_id)
    if (refused := rerun_refusal(session, invoice)) is not None:
        raise _conflict(refused)
    decision = _decision(user, invoice, "rerun", None)
    max_attempts = request.app.state.settings.job_max_attempts
    payload = {"decision": dict(decision)}
    if not enqueue(session, JobKind.RERUN, max_attempts, invoice_id=invoice.id, payload=payload):
        raise _conflict(RERUN_QUEUED)
    session.add(
        AuditEvent(
            actor=user.email,
            user_id=user.id,
            action="invoice.rerun_requested",
            entity_type="invoice",
            entity_id=str(invoice.id),
            status_before=invoice.status.value,
        )
    )
    session.commit()
    return InvoiceOut.model_validate(invoice)


@router.get(
    "/{invoice_id}/audit",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"}},
)
def invoice_audit(invoice_id: uuid.UUID, session: DbSession) -> list[AuditEventOut]:
    """Everything that happened to the invoice, oldest first (read-only)."""
    get_invoice_or_404(session, invoice_id)
    events = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_type == "invoice", AuditEvent.entity_id == str(invoice_id))
        .order_by(AuditEvent.id)
    )
    return [AuditEventOut.model_validate(event) for event in events]
