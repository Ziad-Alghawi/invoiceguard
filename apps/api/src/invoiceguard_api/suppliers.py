"""The supplier screen (P3c): list and detail for every user, master data edits for approvers.

Bank accounts are read-only here: a new IBAN enters the registry only through a bank change
request (ADR-035). Every edit is an audit row with the old and new values.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.checks.supplier import normalise_vat_id
from invoiceguard_api.db import DbSession
from invoiceguard_api.invoices import ErrorOut
from invoiceguard_api.models import (
    AuditEvent,
    BankChangeRequest,
    BankChangeStatus,
    Check,
    CheckStatus,
    Invoice,
    InvoiceField,
    InvoiceStatus,
    Supplier,
    UserRole,
)
from invoiceguard_api.processing import IN_REVIEW
from invoiceguard_api.security import forbidden_event, refuse

router = APIRouter(prefix="/suppliers", tags=["suppliers"], dependencies=[Depends(current_user)])

UPDATED_ACTION = "supplier.updated"
# The newest invoices shown on the detail page; the count is of all of them.
HISTORY_LIMIT = 100
# The terms the history shows: number, issue date, gross total, currency.
HISTORY_TERMS = ("BT-1", "BT-2", "BT-112", "BT-5")

NOT_FOUND: dict[int | str, dict[str, Any]] = {
    status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown supplier"}
}

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
PostalCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
City = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]
Phone = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^\+?[0-9][0-9 ()/-]{4,28}$")
]
Domain = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=255,
        pattern=r"^([a-zA-Z0-9-]+\.)+[a-zA-Z0-9-]{2,}$",
    ),
]


# A short code such as "IT" or "4100"; matched exactly against the approval rules (ADR-037).
CostCentre = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9._-]{1,20}$")
]


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


class SupplierIn(BaseModel):
    """The master data an approver may change. The VAT ID identifies the supplier and bank
    accounts need a bank change request, so neither is accepted (422)."""

    model_config = ConfigDict(extra="forbid")

    name: Name
    street: Name
    postal_code: PostalCode
    city: City
    country_code: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[A-Za-z]{2}$")]
    contact_email: Email | None
    phone: Phone | None
    email_domains: Annotated[list[Domain], Field(max_length=10), AfterValidator(_unique)]
    cost_centre: CostCentre | None


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    vat_id: str
    street: str
    postal_code: str
    city: str
    country_code: str
    contact_email: str | None
    phone: str | None
    email_domains: list[str]
    cost_centre: str | None


class SupplierListItemOut(SupplierOut):
    invoice_count: int


class BankAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    iban: str
    verified: bool
    since: date
    verified_by: str | None


class SupplierInvoiceOut(BaseModel):
    id: uuid.UUID
    status: InvoiceStatus
    original_filename: str
    created_at: datetime
    number: str | None
    issue_date: date | None
    gross_total: Decimal | None
    currency: str | None


class FindingOut(BaseModel):
    """A failed check or warning on one of the supplier's invoices that is still in review."""

    invoice_id: uuid.UUID
    invoice_number: str | None
    type: str
    status: CheckStatus
    message: str


class OpenBankChangeOut(BaseModel):
    """A bank change request waiting for a decision (ADR-035)."""

    invoice_id: uuid.UUID
    invoice_number: str | None
    iban: str
    created_at: datetime


class SupplierDetailOut(SupplierOut):
    bank_accounts: list[BankAccountOut]
    invoice_count: int
    # Newest first, at most `HISTORY_LIMIT`.
    invoices: list[SupplierInvoiceOut]
    findings: list[FindingOut]
    bank_changes: list[OpenBankChangeOut]


def _seller_vat_id() -> Any:
    """BT-31 as stored, normalised like `checks.supplier.normalise_vat_id`."""
    return func.upper(func.regexp_replace(InvoiceField.value, "[^0-9A-Za-z]", "", "g"))


def _get(session: Session, supplier_id: uuid.UUID) -> Supplier:
    supplier = session.get(Supplier, supplier_id, options=[selectinload(Supplier.bank_accounts)])
    if supplier is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Supplier not found.")
    return supplier


def _history(session: Session, vat_id: str) -> tuple[int, list[SupplierInvoiceOut]]:
    ids = select(InvoiceField.invoice_id).where(
        InvoiceField.code == "BT-31",
        InvoiceField.line_no.is_(None),
        _seller_vat_id() == normalise_vat_id(vat_id),
    )
    count = session.scalar(select(func.count(Invoice.id)).where(Invoice.id.in_(ids))) or 0
    invoices = session.scalars(
        select(Invoice)
        .where(Invoice.id.in_(ids))
        .order_by(Invoice.created_at.desc(), Invoice.id)
        .limit(HISTORY_LIMIT)
    ).all()
    terms: dict[uuid.UUID, dict[str, str]] = {}
    for invoice_id, code, value in session.execute(
        select(InvoiceField.invoice_id, InvoiceField.code, InvoiceField.value).where(
            InvoiceField.invoice_id.in_([invoice.id for invoice in invoices]),
            InvoiceField.code.in_(HISTORY_TERMS),
            InvoiceField.line_no.is_(None),
        )
    ):
        terms.setdefault(invoice_id, {})[code] = value
    rows = []
    for invoice in invoices:
        found = terms.get(invoice.id, {})
        rows.append(
            SupplierInvoiceOut.model_validate(
                {
                    "id": invoice.id,
                    "status": invoice.status,
                    "original_filename": invoice.original_filename,
                    "created_at": invoice.created_at,
                    "number": found.get("BT-1"),
                    "issue_date": found.get("BT-2"),
                    "gross_total": found.get("BT-112"),
                    "currency": found.get("BT-5"),
                }
            )
        )
    return count, rows


def _findings(session: Session, invoices: list[SupplierInvoiceOut]) -> list[FindingOut]:
    numbers = {invoice.id: invoice.number for invoice in invoices if invoice.status in IN_REVIEW}
    checks = session.scalars(
        select(Check)
        .where(
            Check.invoice_id.in_(list(numbers)),
            Check.status.in_([CheckStatus.FAILED, CheckStatus.WARNING]),
        )
        .order_by((Check.status == CheckStatus.FAILED).desc(), Check.invoice_id, Check.type)
    )
    return [
        FindingOut(
            invoice_id=check.invoice_id,
            invoice_number=numbers[check.invoice_id],
            type=check.type,
            status=check.status,
            message=check.message,
        )
        for check in checks
    ]


def _bank_changes(session: Session, supplier_id: uuid.UUID) -> list[OpenBankChangeOut]:
    number = (
        select(InvoiceField.value)
        .where(
            InvoiceField.invoice_id == BankChangeRequest.invoice_id,
            InvoiceField.code == "BT-1",
            InvoiceField.line_no.is_(None),
        )
        .scalar_subquery()
    )
    rows = session.execute(
        select(BankChangeRequest, number)
        .join(Invoice, Invoice.id == BankChangeRequest.invoice_id)
        .where(
            BankChangeRequest.supplier_id == supplier_id,
            BankChangeRequest.status == BankChangeStatus.OPEN,
            Invoice.status != InvoiceStatus.REJECTED,
        )
        .order_by(BankChangeRequest.created_at, BankChangeRequest.id)
    )
    return [
        OpenBankChangeOut(
            invoice_id=change.invoice_id,
            invoice_number=invoice_number,
            iban=change.iban,
            created_at=change.created_at,
        )
        for change, invoice_number in rows
    ]


@router.get("")
def list_suppliers(session: DbSession) -> list[SupplierListItemOut]:
    """Every supplier of the master data by name, with the number of its invoices."""
    vat_id = _seller_vat_id()
    rows = session.execute(
        select(vat_id, func.count(InvoiceField.invoice_id))
        .where(InvoiceField.code == "BT-31", InvoiceField.line_no.is_(None))
        .group_by(vat_id)
    )
    counts: dict[str, int] = {value: count for value, count in rows}
    return [
        SupplierListItemOut(
            **SupplierOut.model_validate(supplier).model_dump(),
            invoice_count=counts.get(normalise_vat_id(supplier.vat_id), 0),
        )
        for supplier in session.scalars(select(Supplier).order_by(Supplier.name, Supplier.id))
    ]


def _detail(session: Session, supplier: Supplier) -> SupplierDetailOut:
    count, invoices = _history(session, supplier.vat_id)
    return SupplierDetailOut(
        **SupplierOut.model_validate(supplier).model_dump(),
        bank_accounts=[
            BankAccountOut.model_validate(account)
            for account in sorted(supplier.bank_accounts, key=lambda a: (a.since, a.iban))
        ],
        invoice_count=count,
        invoices=invoices,
        findings=_findings(session, invoices),
        bank_changes=_bank_changes(session, supplier.id),
    )


@router.get("/{supplier_id}", responses=NOT_FOUND)
def get_supplier(supplier_id: uuid.UUID, session: DbSession) -> SupplierDetailOut:
    """Master data, bank accounts, invoice history and the open findings of one supplier."""
    return _detail(session, _get(session, supplier_id))


@router.put(
    "/{supplier_id}",
    responses={
        **NOT_FOUND,
        status.HTTP_403_FORBIDDEN: {"model": ErrorOut, "description": "Not an approver"},
    },
)
def update_supplier(
    supplier_id: uuid.UUID,
    body: SupplierIn,
    session: DbSession,
    user: CurrentUser,
    request: Request,
) -> SupplierDetailOut:
    """Approver only: change a supplier's master data."""
    if user.role is not UserRole.APPROVER:
        raise refuse(
            session,
            forbidden_event(request, user, UserRole.APPROVER),
            "Only a user with the approver role can edit a supplier.",
        )
    supplier = _get(session, supplier_id)
    changes = {
        name: [getattr(supplier, name), value]
        for name, value in body.model_dump().items()
        if getattr(supplier, name) != value
    }
    if changes:
        for name, (_, value) in changes.items():
            setattr(supplier, name, value)
        session.add(
            AuditEvent(
                actor=user.email,
                user_id=user.id,
                action=UPDATED_ACTION,
                entity_type="supplier",
                entity_id=str(supplier.id),
                details={"changes": changes},
            )
        )
        session.commit()
    return _detail(session, _get(session, supplier_id))
