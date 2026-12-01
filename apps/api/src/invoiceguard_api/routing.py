"""Approval routing (ADR-037): who has to approve an invoice, and who may approve it now.

The cost centre comes from the supplier master data, never from the invoice. One rule applies to
an invoice; its one or two approvers have to approve it, each once, as different people. Without
a matching rule ADR-016 is unchanged. While an approver has an active deputy, the deputy may
approve for them, but never an invoice the deputy uploaded or requested. The review endpoints ask
`plan_approval` first; the graph's decide node asks again before it writes.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from invoiceguard_api.checks.supplier import normalise_vat_id
from invoiceguard_api.models import (
    ApprovalRule,
    AuditEvent,
    BankChangeRequest,
    Deputy,
    InvoiceField,
    Supplier,
    User,
    UserRole,
)
from invoiceguard_api.payments import today

# The first of two approvals: of a ready invoice, and of a requested override.
STEP_ACTION = "invoice.approval_step"
OVERRIDE_STEP_ACTION = "invoice.override_step"
STEP_ACTIONS = (STEP_ACTION, OVERRIDE_STEP_ACTION)
# Steps recorded before the latest of these no longer count.
RESET_ACTIONS = (
    "invoice.reopened",
    "invoice.rerun",
    "invoice.override_requested",
    "invoice.override_declined",
)
# The audit actions by which a user made an invoice their own: a deputy may not approve it.
OWN_ACTIONS = ("invoice.received", "invoice.override_requested")
SELLER_VAT_ID, CURRENCY, GROSS_TOTAL = "BT-31", "BT-5", "BT-112"
EURO = "EUR"


@dataclass(frozen=True)
class Scope:
    """What the rules look at. `amount_eur` is None when it cannot be compared: another
    currency, or no gross total."""

    cost_centre: str | None
    amount_eur: Decimal | None


@dataclass(frozen=True)
class Step:
    """One approver the rule names, and who approved for them (None while open)."""

    approver_id: uuid.UUID
    approved_by: uuid.UUID | None


@dataclass(frozen=True)
class Plan:
    """What an approval by this user would do: fill `slot` (None without a rule), and with
    `final` approve the invoice."""

    slot: uuid.UUID | None
    final: bool


class RoutingRefused(Exception):
    """The user may not approve this invoice now; `code` is what the UI translates."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def invoice_scope(session: Session, invoice_id: uuid.UUID) -> Scope:
    terms: dict[str, str] = {
        code: value
        for code, value in session.execute(
            select(InvoiceField.code, InvoiceField.value).where(
                InvoiceField.invoice_id == invoice_id,
                InvoiceField.line_no.is_(None),
                InvoiceField.code.in_((SELLER_VAT_ID, CURRENCY, GROSS_TOTAL)),
            )
        )
    }
    cost_centre = None
    if vat_id := terms.get(SELLER_VAT_ID):
        wanted = normalise_vat_id(vat_id)
        cost_centre = next(
            (
                centre
                for stored, centre in session.execute(select(Supplier.vat_id, Supplier.cost_centre))
                if normalise_vat_id(stored) == wanted
            ),
            None,
        )
    amount = None
    if terms.get(CURRENCY) == EURO and GROSS_TOTAL in terms:
        amount = Decimal(terms[GROSS_TOTAL])
    return Scope(cost_centre, amount)


def matching_rule(rules: Sequence[ApprovalRule], scope: Scope) -> ApprovalRule | None:
    """The cost centre's rules first, then the rules for all; of those, the highest amount the
    invoice exceeds. An amount that cannot be compared exceeds every rule."""
    centres = [scope.cost_centre, None] if scope.cost_centre is not None else [None]
    for centre in centres:
        exceeded = [
            rule
            for rule in rules
            if rule.cost_centre == centre
            and (scope.amount_eur is None or abs(scope.amount_eur) > rule.above_amount)
        ]
        if exceeded:
            return max(exceeded, key=lambda rule: rule.above_amount)
    return None


def given_approvals(session: Session, invoice_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID]:
    """The recorded steps that still count: named approver -> who approved for them."""
    given: dict[uuid.UUID, uuid.UUID] = {}
    for event in session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.entity_type == "invoice",
            AuditEvent.entity_id == str(invoice_id),
            AuditEvent.action.in_((*STEP_ACTIONS, *RESET_ACTIONS)),
        )
        .order_by(AuditEvent.id)
    ):
        if event.action in STEP_ACTIONS and event.user_id is not None:
            given[uuid.UUID(event.details["approval_for"])] = event.user_id
        else:
            given.clear()
    return given


def approval_steps(session: Session, invoice_id: uuid.UUID) -> list[Step]:
    """The approvers the matching rule names, in its order; empty without a rule."""
    rules = session.scalars(select(ApprovalRule)).all()
    if not rules:
        return []
    rule = matching_rule(rules, invoice_scope(session, invoice_id))
    if rule is None:
        return []
    given = given_approvals(session, invoice_id)
    named = [rule.approver_id, rule.second_approver_id]
    return [Step(approver, given.get(approver)) for approver in named if approver is not None]


def active_deputies(session: Session, day: date) -> dict[uuid.UUID, uuid.UUID]:
    """Approver -> the deputy who acts for them on `day`."""
    rows = session.execute(
        select(Deputy.user_id, Deputy.deputy_id).where(
            Deputy.starts_on <= day, Deputy.ends_on >= day
        )
    )
    return {user_id: deputy_id for user_id, deputy_id in rows}


def is_own_invoice(session: Session, invoice_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Whether the user uploaded the invoice, or requested its override or bank change."""
    audited = select(AuditEvent.id).where(
        AuditEvent.entity_type == "invoice",
        AuditEvent.entity_id == str(invoice_id),
        AuditEvent.action.in_(OWN_ACTIONS),
        AuditEvent.user_id == user_id,
    )
    changed = select(BankChangeRequest.id).where(
        BankChangeRequest.invoice_id == invoice_id, BankChangeRequest.requested_by == user_id
    )
    return (
        session.scalar(audited.limit(1)) is not None or session.scalar(changed.limit(1)) is not None
    )


def plan_approval(session: Session, invoice_id: uuid.UUID, user: User) -> Plan:
    """What `user` approving the invoice now would do; raises RoutingRefused."""
    steps = approval_steps(session, invoice_id)
    pending = [step.approver_id for step in steps if step.approved_by is None]
    # No rule applies, or a changed rule is already satisfied by the recorded approvals.
    if not pending:
        return Plan(None, True)
    if any(step.approved_by == user.id for step in steps):
        raise RoutingRefused(
            "already_approved", "You already approved this invoice; the second person has to."
        )
    refused = RoutingRefused(
        "not_routed", "The approval rules name another approver for this invoice."
    )
    if user.role is not UserRole.APPROVER:
        raise refused
    if user.id in pending:
        return Plan(user.id, len(pending) == 1)
    deputies = active_deputies(session, today())
    slot = next((approver for approver in pending if deputies.get(approver) == user.id), None)
    if slot is None:
        raise refused
    if is_own_invoice(session, invoice_id, user.id):
        raise RoutingRefused(
            "own_invoice",
            "You uploaded or requested this invoice; you cannot approve it as a deputy.",
        )
    return Plan(slot, len(pending) == 1)
