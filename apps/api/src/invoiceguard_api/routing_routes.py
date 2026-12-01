"""The approval rules and who has to approve an invoice (ADR-037). Every user reads them; only
approvers change them. Every change is an audit row."""

import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.db import DbSession
from invoiceguard_api.invoices import ErrorOut, get_invoice_or_404
from invoiceguard_api.models import ApprovalRule, AuditEvent, Supplier, User, UserRole
from invoiceguard_api.routing import (
    RoutingRefused,
    approval_steps,
    invoice_scope,
    plan_approval,
)
from invoiceguard_api.security import forbidden_event, refuse
from invoiceguard_api.suppliers import CostCentre

router = APIRouter(tags=["approval routing"], dependencies=[Depends(current_user)])

FORBIDDEN: dict[int | str, dict[str, Any]] = {
    status.HTTP_403_FORBIDDEN: {"model": ErrorOut, "description": "Not an approver"},
}


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class RuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # None: every cost centre.
    cost_centre: CostCentre | None = None
    # The rule applies to gross amounts above this, in euros.
    above_amount: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
    approver_id: uuid.UUID
    second_approver_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _two_people(self) -> "RuleIn":
        if self.approver_id == self.second_approver_id:
            raise ValueError("The second approver must be another person.")
        return self


class RuleOut(BaseModel):
    id: uuid.UUID
    cost_centre: str | None
    above_amount: Decimal
    approver: PersonOut
    second_approver: PersonOut | None


class RulesOut(BaseModel):
    rules: list[RuleOut]
    # Who a rule may name, and the cost centres suppliers have.
    approvers: list[PersonOut]
    cost_centres: list[str]


class StepOut(BaseModel):
    approver: PersonOut
    approved_by: PersonOut | None


class RoutingOut(BaseModel):
    cost_centre: str | None
    # Empty: no rule applies, and one user approves a ready invoice (ADR-016).
    steps: list[StepOut]
    # Whether the current user may approve as far as the rules go, and if not, why.
    can_approve: bool
    refusal: str | None
    # Whether their approval would approve the invoice, or be the first of two.
    final: bool


def _people(session: Session) -> dict[uuid.UUID, PersonOut]:
    return {
        user_id: PersonOut(id=user_id, name=name)
        for user_id, name in session.execute(select(User.id, User.display_name))
    }


def _require_approver(session: Session, user: User, request: Request) -> None:
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can change the approval rules.",
        )


def _rule_out(rule: ApprovalRule, people: dict[uuid.UUID, PersonOut]) -> RuleOut:
    second = rule.second_approver_id
    return RuleOut(
        id=rule.id,
        cost_centre=rule.cost_centre,
        above_amount=rule.above_amount,
        approver=people[rule.approver_id],
        second_approver=None if second is None else people[second],
    )


def _audit(user: User, action: str, rule: ApprovalRule) -> AuditEvent:
    return AuditEvent(
        actor=user.email,
        user_id=user.id,
        action=action,
        entity_type="approval_rule",
        entity_id=str(rule.id),
        details={
            "cost_centre": rule.cost_centre,
            "above_amount": str(rule.above_amount),
            "approver_id": str(rule.approver_id),
            "second_approver_id": None
            if rule.second_approver_id is None
            else str(rule.second_approver_id),
        },
    )


@router.get("/approval-rules")
def list_rules(session: DbSession) -> RulesOut:
    people = _people(session)
    rules = session.scalars(
        select(ApprovalRule).order_by(
            ApprovalRule.cost_centre.nulls_first(), ApprovalRule.above_amount
        )
    )
    approvers = session.scalars(
        select(User).where(User.role == UserRole.APPROVER).order_by(User.display_name, User.id)
    )
    centres = session.scalars(
        select(Supplier.cost_centre)
        .where(Supplier.cost_centre.is_not(None))
        .distinct()
        .order_by(Supplier.cost_centre)
    )
    return RulesOut(
        rules=[_rule_out(rule, people) for rule in rules],
        approvers=[people[user.id] for user in approvers],
        cost_centres=[centre for centre in centres if centre is not None],
    )


@router.post(
    "/approval-rules",
    status_code=status.HTTP_201_CREATED,
    responses={
        **FORBIDDEN,
        status.HTTP_409_CONFLICT: {"model": ErrorOut, "description": "Such a rule exists"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Not an approver named"},
    },
)
def create_rule(body: RuleIn, session: DbSession, user: CurrentUser, request: Request) -> RuleOut:
    """Approver only: add a rule; to change one, delete it and add it again."""
    _require_approver(session, user, request)
    for named in (body.approver_id, body.second_approver_id):
        if named is None:
            continue
        person = session.get(User, named)
        if person is None or person.role is not UserRole.APPROVER:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "A rule names users with the approver role."
            )
    rule = ApprovalRule(id=uuid.uuid4(), **body.model_dump())
    session.add(rule)
    session.add(_audit(user, "approval_rule.created", rule))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A rule for this cost centre and amount exists."
        ) from None
    return _rule_out(rule, _people(session))


@router.delete(
    "/approval-rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        **FORBIDDEN,
        status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown rule"},
    },
)
def delete_rule(
    rule_id: uuid.UUID, session: DbSession, user: CurrentUser, request: Request
) -> None:
    """Approver only: delete a rule."""
    _require_approver(session, user, request)
    rule = session.get(ApprovalRule, rule_id)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Approval rule not found.")
    session.add(_audit(user, "approval_rule.deleted", rule))
    session.delete(rule)
    session.commit()


@router.get(
    "/invoices/{invoice_id}/routing",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"}},
)
def invoice_routing(invoice_id: uuid.UUID, session: DbSession, user: CurrentUser) -> RoutingOut:
    """Who has to approve the invoice under the current rules, and whether you may."""
    get_invoice_or_404(session, invoice_id)
    people = _people(session)
    steps = [
        StepOut(
            approver=people[step.approver_id],
            approved_by=None if step.approved_by is None else people[step.approved_by],
        )
        for step in approval_steps(session, invoice_id)
    ]
    refusal, final = None, False
    try:
        final = plan_approval(session, invoice_id, user).final
    except RoutingRefused as error:
        refusal = error.code
    return RoutingOut(
        cost_centre=invoice_scope(session, invoice_id).cost_centre,
        steps=steps,
        can_approve=refusal is None,
        refusal=refusal,
        final=final,
    )
