"""`/suppliers/{id}/rules` (ADR-039): every user sees a supplier's rules and the open
suggestions; only an approver accepts a suggestion, switches a rule off or on, or deletes it.
Each change is an audit event."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.booking.accounts import account_name
from invoiceguard_api.booking.rules import rules_of, suggestions_for
from invoiceguard_api.db import DbSession
from invoiceguard_api.invoices import ErrorOut
from invoiceguard_api.models import AuditEvent, Supplier, SupplierRule, User, UserRole
from invoiceguard_api.security import forbidden_event, refuse

router = APIRouter(prefix="/suppliers", tags=["rules"], dependencies=[Depends(current_user)])

NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown supplier or rule"}
}
WRITE_ERRORS: dict[int | str, dict[str, Any]] = {
    **NOT_FOUND,
    status.HTTP_403_FORBIDDEN: {"model": ErrorOut, "description": "Not an approver"},
}


class RuleOut(BaseModel):
    id: uuid.UUID
    line_key: str
    example_text: str
    account: str
    account_name: str
    version: int
    active: bool
    accepted_by: str
    accepted_at: datetime


class RuleSuggestionOut(BaseModel):
    line_key: str
    example_text: str
    account: str
    account_name: str
    # Approved invoices in a row that booked this account, and how many of them changed it.
    invoices: int
    corrections: int


class SupplierRulesOut(BaseModel):
    rules: list[RuleOut]
    suggestions: list[RuleSuggestionOut]


class AcceptIn(BaseModel):
    """Which open suggestion to accept; both must still be what the bookings say."""

    model_config = ConfigDict(extra="forbid")

    line_key: str
    account: str


class ActiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active: bool


def _supplier(session: Session, supplier_id: uuid.UUID, *, lock: bool = False) -> Supplier:
    """With `lock`, the row is the lock for every change of the supplier's rules."""
    supplier = session.get(Supplier, supplier_id, with_for_update=lock)
    if supplier is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Supplier not found.")
    return supplier


def _require_approver(session: Session, request: Request, user: User) -> None:
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can change supplier rules.",
        )


def _out(session: Session, supplier: Supplier) -> SupplierRulesOut:
    names = {user.id: user.display_name for user in session.scalars(select(User))}
    return SupplierRulesOut(
        rules=[
            RuleOut(
                id=rule.id,
                line_key=rule.line_key,
                example_text=rule.example_text,
                account=rule.account,
                account_name=account_name(rule.account),
                version=rule.version,
                active=rule.active,
                accepted_by=names[rule.accepted_by],
                accepted_at=rule.created_at,
            )
            for rule in rules_of(session, supplier.id)
        ],
        suggestions=[
            RuleSuggestionOut(account_name=account_name(found.account), **vars(found))
            for found in suggestions_for(session, supplier)
        ],
    )


def _audit(user: User, action: str, rule: SupplierRule) -> AuditEvent:
    return AuditEvent(
        actor=user.email,
        user_id=user.id,
        action=action,
        entity_type="supplier",
        entity_id=str(rule.supplier_id),
        details={
            "rule_id": str(rule.id),
            "line_key": rule.line_key,
            "account": rule.account,
            "version": rule.version,
        },
    )


def _switch_off_others(session: Session, supplier_id: uuid.UUID, line_key: str) -> None:
    """One rule per item is active (a partial unique index says the same)."""
    session.execute(
        update(SupplierRule)
        .where(SupplierRule.supplier_id == supplier_id, SupplierRule.line_key == line_key)
        .values(active=False)
    )


def _locked_rule(
    session: Session, supplier_id: uuid.UUID, rule_id: uuid.UUID
) -> tuple[Supplier, SupplierRule]:
    supplier = _supplier(session, supplier_id, lock=True)
    rule = session.get(SupplierRule, rule_id)
    if rule is None or rule.supplier_id != supplier_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found.")
    return supplier, rule


@router.get("/{supplier_id}/rules", responses=NOT_FOUND)
def supplier_rules(supplier_id: uuid.UUID, session: DbSession) -> SupplierRulesOut:
    """The supplier's rules (every version) and the open suggestions."""
    return _out(session, _supplier(session, supplier_id))


@router.post(
    "/{supplier_id}/rules",
    status_code=status.HTTP_201_CREATED,
    responses={
        **WRITE_ERRORS,
        status.HTTP_409_CONFLICT: {"model": ErrorOut, "description": "Not an open suggestion"},
    },
)
def accept_rule(
    supplier_id: uuid.UUID,
    body: AcceptIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> SupplierRulesOut:
    """Approver only: accept a suggestion as the next version of the rule for its item."""
    _require_approver(session, request, user)
    supplier = _supplier(session, supplier_id, lock=True)
    found = next(
        (
            suggestion
            for suggestion in suggestions_for(session, supplier)
            if (suggestion.line_key, suggestion.account) == (body.line_key, body.account)
        ),
        None,
    )
    if found is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This is no longer an open suggestion; reload the page."
        )
    latest = session.scalar(
        select(func.max(SupplierRule.version)).where(
            SupplierRule.supplier_id == supplier.id, SupplierRule.line_key == found.line_key
        )
    )
    _switch_off_others(session, supplier.id, found.line_key)
    rule = SupplierRule(
        id=uuid.uuid4(),
        supplier_id=supplier.id,
        line_key=found.line_key,
        example_text=found.example_text,
        account=found.account,
        version=(latest or 0) + 1,
        active=True,
        accepted_by=user.id,
    )
    session.add(rule)
    session.add(_audit(user, "supplier_rule.accepted", rule))
    session.commit()
    return _out(session, supplier)


@router.patch("/{supplier_id}/rules/{rule_id}", responses=WRITE_ERRORS)
def switch_rule(
    supplier_id: uuid.UUID,
    rule_id: uuid.UUID,
    body: ActiveIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> SupplierRulesOut:
    """Approver only: switch a rule off, or on again."""
    _require_approver(session, request, user)
    supplier, rule = _locked_rule(session, supplier_id, rule_id)
    if rule.active != body.active:
        if body.active:
            _switch_off_others(session, supplier_id, rule.line_key)
        rule.active = body.active
        action = "supplier_rule.switched_on" if body.active else "supplier_rule.switched_off"
        session.add(_audit(user, action, rule))
        session.commit()
    return _out(session, supplier)


@router.delete("/{supplier_id}/rules/{rule_id}", responses=WRITE_ERRORS)
def delete_rule(
    supplier_id: uuid.UUID,
    rule_id: uuid.UUID,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> SupplierRulesOut:
    """Approver only: delete a rule; the audit log and earlier bookings keep its version."""
    _require_approver(session, request, user)
    supplier, rule = _locked_rule(session, supplier_id, rule_id)
    session.add(_audit(user, "supplier_rule.deleted", rule))
    session.delete(rule)
    session.commit()
    return _out(session, supplier)
