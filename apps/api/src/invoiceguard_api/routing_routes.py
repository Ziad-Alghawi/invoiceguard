"""The approval rules, deputies and who has to approve an invoice (ADR-037). Every user reads
them; only approvers change the rules, and each approver sets their own deputy. Every change is an
audit row."""

import uuid
from datetime import date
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
from invoiceguard_api.models import ApprovalRule, AuditEvent, Deputy, Supplier, User, UserRole
from invoiceguard_api.payments import today
from invoiceguard_api.routing import (
    RoutingRefused,
    active_deputies,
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


class DeputyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deputy_id: uuid.UUID
    # Both days included.
    starts_on: date
    ends_on: date

    @model_validator(mode="after")
    def _date_order(self) -> "DeputyIn":
        if self.ends_on < self.starts_on:
            raise ValueError("The last day must not be before the first.")
        return self


class DeputyOut(BaseModel):
    approver: PersonOut
    deputy: PersonOut
    starts_on: date
    ends_on: date
    # Whether it applies today.
    active: bool


class StepOut(BaseModel):
    approver: PersonOut
    # Who acts for the approver today; only for an open step.
    deputy: PersonOut | None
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


def _require_approver(
    session: Session, user: User, request: Request, action: str = "change the approval rules"
) -> None:
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            f"Only a user with the approver role can {action}.",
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


def _deputy_out(setting: Deputy, people: dict[uuid.UUID, PersonOut], day: date) -> DeputyOut:
    return DeputyOut(
        approver=people[setting.user_id],
        deputy=people[setting.deputy_id],
        starts_on=setting.starts_on,
        ends_on=setting.ends_on,
        active=setting.starts_on <= day <= setting.ends_on,
    )


def _deputy_event(user: User, action: str, setting: Deputy) -> AuditEvent:
    return AuditEvent(
        actor=user.email,
        user_id=user.id,
        action=action,
        entity_type="user",
        entity_id=str(user.id),
        details={
            "deputy_id": str(setting.deputy_id),
            "starts_on": setting.starts_on.isoformat(),
            "ends_on": setting.ends_on.isoformat(),
        },
    )


@router.get("/deputies")
def list_deputies(session: DbSession) -> list[DeputyOut]:
    """Every approver's deputy setting that has not ended."""
    day, people = today(), _people(session)
    settings = session.scalars(
        select(Deputy).where(Deputy.ends_on >= day).order_by(Deputy.starts_on, Deputy.user_id)
    )
    return [_deputy_out(setting, people, day) for setting in settings]


@router.put(
    "/deputy",
    responses={
        **FORBIDDEN,
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Not another approver, or past"},
    },
)
def set_deputy(
    body: DeputyIn, session: DbSession, user: CurrentUser, request: Request
) -> DeputyOut:
    """Approver only: set your own deputy for a date range; it replaces your earlier setting."""
    _require_approver(session, user, request, "set a deputy")
    person = session.get(User, body.deputy_id)
    if person is None or person.id == user.id or person.role is not UserRole.APPROVER:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The deputy is another user with the approver role.",
        )
    if body.ends_on < today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The date range is over.")
    setting = session.merge(Deputy(user_id=user.id, **body.model_dump()))
    session.add(_deputy_event(user, "deputy.set", setting))
    session.commit()
    return _deputy_out(setting, _people(session), today())


@router.delete("/deputy", status_code=status.HTTP_204_NO_CONTENT, responses=FORBIDDEN)
def remove_deputy(session: DbSession, user: CurrentUser, request: Request) -> None:
    """Approver only: remove your own deputy setting, if there is one."""
    _require_approver(session, user, request, "set a deputy")
    setting = session.get(Deputy, user.id)
    if setting is not None:
        session.add(_deputy_event(user, "deputy.removed", setting))
        session.delete(setting)
        session.commit()


@router.get(
    "/invoices/{invoice_id}/routing",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"}},
)
def invoice_routing(invoice_id: uuid.UUID, session: DbSession, user: CurrentUser) -> RoutingOut:
    """Who has to approve the invoice under the current rules, and whether you may."""
    get_invoice_or_404(session, invoice_id)
    people = _people(session)
    deputies = active_deputies(session, today())
    steps = []
    for step in approval_steps(session, invoice_id):
        done = step.approved_by
        deputy = deputies.get(step.approver_id) if done is None else None
        steps.append(
            StepOut(
                approver=people[step.approver_id],
                deputy=None if deputy is None else people[deputy],
                approved_by=None if done is None else people[done],
            )
        )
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
