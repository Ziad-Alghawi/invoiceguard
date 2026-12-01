"""ORM models for the R1 tables. The schema itself is owned by the Alembic migrations."""

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Stable constraint names, so migrations can alter and drop them by name.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class InvoiceStatus(enum.StrEnum):
    """Processing status (ADR-007) and, in R1, the review outcome (ADR-012)."""

    RECEIVED = "received"
    PROCESSING = "processing"
    # A PDF without embedded XML, waiting for LLM extraction (R1-5).
    AWAITING_EXTRACTION = "awaiting_extraction"
    READY = "ready"
    BLOCKED = "blocked"
    FAILED = "failed"
    # A reviewer asked to approve a blocked invoice; a different user with the approver role
    # confirms (approved) or declines (back to blocked) it (ADR-016).
    OVERRIDE_REQUESTED = "override_requested"
    # Set only by a logged-in reviewer (ADR-012); final.
    APPROVED = "approved"
    REJECTED = "rejected"


class UserRole(enum.StrEnum):
    """What a user may decide (ADR-016); an approver can do everything a reviewer can."""

    REVIEWER = "reviewer"
    # Also confirms or declines the override of a blocked invoice that someone else requested.
    APPROVER = "approver"


class BankChangeStatus(enum.StrEnum):
    """A bank change request (ADR-035)."""

    OPEN = "open"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class SourceType(enum.StrEnum):
    XML = "xml"
    PDF = "pdf"


class FieldSource(enum.StrEnum):
    XML = "xml"
    LLM = "llm"
    # Calculated by code from values the LLM read (a unit price, ADR-010).
    DERIVED = "derived"


class ModelCallStatus(enum.StrEnum):
    OK = "ok"
    # The reply was not valid JSON or broke the schema.
    INVALID_OUTPUT = "invalid_output"
    # The price table has no price for the model: an error, never zero cost (ADR-004).
    PRICE_UNKNOWN = "price_unknown"
    # The call itself failed (quota, key, timeout, provider error).
    ERROR = "error"


class AgentRunStatus(enum.StrEnum):
    """An exception agent run (ADR-018)."""

    RUNNING = "running"
    # Ended with a finding and an email draft.
    COMPLETED = "completed"
    # A limit was reached (steps, tool calls, cost cap, timeout, daily budget); no finding.
    STOPPED = "stopped"
    # The model failed (error, unknown price, invalid output twice) or the run broke.
    FAILED = "failed"


class AgentRunSource(enum.StrEnum):
    # Run now against the model and the MCP servers.
    LIVE = "live"
    # A saved real run, shown on the demo without a model key (ADR-018).
    RECORDED = "recorded"


class AgentStepKind(enum.StrEnum):
    MODEL = "model"
    TOOL = "tool"


class BookingSource(enum.StrEnum):
    """Where a booking comes from (ADR-020)."""

    # A reviewer chose the account for a line when approving the invoice.
    INVOICE = "invoice"
    # Imported booking history, as a company would bring it from its old system (demo, eval).
    IMPORT = "import"


class CheckStatus(enum.StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"
    SKIPPED = "skipped"


def _str_enum(enum_class: type[enum.StrEnum], name: str) -> Enum:
    # VARCHAR + CHECK instead of a native PostgreSQL enum: adding a value is a plain migration.
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [member.value for member in members],
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = _uuid_pk()
    status: Mapped[InvoiceStatus] = mapped_column(
        _str_enum(InvoiceStatus, "invoice_status"), default=InvoiceStatus.RECEIVED
    )
    # Why the invoice is in its status, for example the parse error of a `failed` invoice.
    status_reason: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[SourceType] = mapped_column(_str_enum(SourceType, "source_type"))
    original_filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    # Relative to the storage root, so the volume can be mounted anywhere.
    storage_path: Mapped[str] = mapped_column(String(255))
    # The DATEV export that contains the invoice (ADR-013); null until it is exported, and an
    # exported invoice is never exported again.
    datev_export_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("datev_exports.id"))
    # The payment list it is on (ADR-036); it is never put on a second one.
    payment_list_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payment_lists.id"))
    # The mail it came with (ADR-031); null for an upload.
    mail_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("mail_messages.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    fields: Mapped[list["InvoiceField"]] = relationship(back_populates="invoice")
    checks: Mapped[list["Check"]] = relationship(back_populates="invoice")

    __table_args__ = (
        Index("ix_invoices_created_at", "created_at"),
        Index("ix_invoices_datev_export_id", "datev_export_id"),
        Index("ix_invoices_payment_list_id", "payment_list_id"),
        Index("ix_invoices_mail_id", "mail_id"),
    )


class InvoiceField(Base):
    """One EN 16931 business term (BT-1, BT-84, ...) read from an invoice."""

    __tablename__ = "invoice_fields"

    id: Mapped[uuid.UUID] = _uuid_pk()
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(20))
    # Null for document-level terms; the 1-based line number for invoice-line terms.
    line_no: Mapped[int | None] = mapped_column(Integer)
    value: Mapped[str] = mapped_column(Text)
    source: Mapped[FieldSource] = mapped_column(_str_enum(FieldSource, "field_source"))
    # Null for values read from XML; 0..1 for LLM extraction.
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    # LLM extraction only: where the value is printed, {"page": 1, "snippet": "..."}.
    evidence: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _created_at()

    invoice: Mapped[Invoice] = relationship(back_populates="fields")

    __table_args__ = (
        UniqueConstraint("invoice_id", "code", "line_no", postgresql_nulls_not_distinct=True),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
    )


class SkontoStepRow(Base):
    """An early-payment discount of an invoice (ADR-036), written with its fields. Not an
    invoice field, so the agent's case file does not change."""

    __tablename__ = "skonto_terms"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), primary_key=True
    )
    until: Mapped[date] = mapped_column(Date, primary_key=True)
    percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2))


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(255))
    vat_id: Mapped[str] = mapped_column(String(20), unique=True)
    street: Mapped[str] = mapped_column(String(255))
    postal_code: Mapped[str] = mapped_column(String(20))
    city: Mapped[str] = mapped_column(String(100))
    country_code: Mapped[str] = mapped_column(String(2))
    # Where supplier emails go (ERP master data). Never taken from an invoice: an invoice is
    # untrusted and could name an attacker's address (ADR-018).
    contact_email: Mapped[str | None] = mapped_column(String(255))
    # The domains the supplier sends mail from (master data, P2): a mail from a lookalike of
    # one is a warning. Never learned from a mail.
    email_domains: Mapped[list[str]] = mapped_column(
        ARRAY(String(255)), server_default=text("'{}'"), default=list
    )
    # The number to call back before a new bank account is accepted (ADR-035). Master
    # data only: never taken from an invoice or a mail.
    phone: Mapped[str | None] = mapped_column(String(30))
    # Who approves its invoices follows from this (ADR-037). Master data only, never read from
    # an invoice: a sender must not choose the approver.
    cost_centre: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = _created_at()

    bank_accounts: Mapped[list["SupplierBankAccount"]] = relationship(back_populates="supplier")


class SupplierBankAccount(Base):
    """Bank account in the supplier registry; only verified accounts count as known."""

    __tablename__ = "supplier_bank_accounts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"))
    iban: Mapped[str] = mapped_column(String(34))
    verified: Mapped[bool] = mapped_column(default=False)
    since: Mapped[date] = mapped_column(Date)
    verified_by: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = _created_at()

    supplier: Mapped[Supplier] = relationship(back_populates="bank_accounts")

    __table_args__ = (UniqueConstraint("supplier_id", "iban"),)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[uuid.UUID] = _uuid_pk()
    number: Mapped[str] = mapped_column(String(50), unique=True)
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suppliers.id"))
    order_date: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3))
    created_at: Mapped[datetime] = _created_at()

    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        back_populates="purchase_order", order_by="PurchaseOrderLine.line_no"
    )


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"

    id: Mapped[uuid.UUID] = _uuid_pk()
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE")
    )
    line_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(255))
    # The supplier's or our article number, compared with BT-155 and BT-156 (ADR-039).
    article_number: Mapped[str | None] = mapped_column(String(50))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    # UN/ECE Recommendation 20 code, as on the invoice (C62 = piece, HUR = hour).
    unit_code: Mapped[str] = mapped_column(String(3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 4))
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))

    purchase_order: Mapped[PurchaseOrder] = relationship(back_populates="lines")

    __table_args__ = (UniqueConstraint("purchase_order_id", "line_no"),)


class GoodsReceipt(Base):
    """A delivery booked against a purchase order (mock ERP data, read by mcp-erp)."""

    __tablename__ = "goods_receipts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    number: Mapped[str] = mapped_column(String(50), unique=True)
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("purchase_orders.id"))
    received_on: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = _created_at()

    lines: Mapped[list["GoodsReceiptLine"]] = relationship(
        back_populates="goods_receipt", order_by="GoodsReceiptLine.po_line_no"
    )

    __table_args__ = (Index("ix_goods_receipts_purchase_order_id", "purchase_order_id"),)


class GoodsReceiptLine(Base):
    """The quantity received for one order line."""

    __tablename__ = "goods_receipt_lines"

    id: Mapped[uuid.UUID] = _uuid_pk()
    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("goods_receipts.id", ondelete="CASCADE")
    )
    # The purchase order line it delivers (PurchaseOrderLine.line_no).
    po_line_no: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))

    goods_receipt: Mapped[GoodsReceipt] = relationship(back_populates="lines")

    __table_args__ = (UniqueConstraint("goods_receipt_id", "po_line_no"),)


class BankChangeRequest(Base):
    """A new IBAN a known supplier's invoice names (P3c, ADR-035). While it is open or rejected
    the invoice cannot be paid; only confirming it adds the account to the registry."""

    __tablename__ = "bank_change_requests"

    id: Mapped[uuid.UUID] = _uuid_pk()
    # Requests go with their invoice (the demo reset deletes invoices); the audit log stays.
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"))
    iban: Mapped[str] = mapped_column(String(34))
    status: Mapped[BankChangeStatus] = mapped_column(
        _str_enum(BankChangeStatus, "bank_change_status")
    )
    # The supplier's number when the request was made, so a later edit does not change it.
    master_phone: Mapped[str | None] = mapped_column(String(30))
    # Who asks for the account: the uploader, or whoever took the request on. Never the
    # one who confirms it.
    requested_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The call-back: who was called, on which number (from the master data).
    contact_name: Mapped[str | None] = mapped_column(String(255))
    called_phone: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("invoice_id", "iban"),
        CheckConstraint(
            "status <> 'confirmed' OR (requested_by IS NOT NULL AND decided_by <> requested_by)",
            name="four_eyes",
        ),
        Index("ix_bank_change_requests_supplier_id", "supplier_id"),
    )


class Check(Base):
    """Result of one deterministic check on an invoice, with the evidence it used."""

    __tablename__ = "checks"

    id: Mapped[uuid.UUID] = _uuid_pk()
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(String(50))
    status: Mapped[CheckStatus] = mapped_column(_str_enum(CheckStatus, "check_status"))
    # One sentence for the reviewer, for example why the IBAN check failed.
    message: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _created_at()

    invoice: Mapped[Invoice] = relationship(back_populates="checks")

    __table_args__ = (Index("ix_checks_invoice_id", "invoice_id"),)


class User(Base):
    """A seeded user (ADR-006); there is no sign-up."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = _uuid_pk()
    # Stored lower-case; login compares lower-case.
    email: Mapped[str] = mapped_column(String(255), unique=True)
    display_name: Mapped[str] = mapped_column(String(255))
    # Argon2id hash in PHC string format, never the password.
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(
        _str_enum(UserRole, "user_role"), default=UserRole.REVIEWER
    )
    # Failed logins in a row; reset by a successful login or when a lockout starts (ADR-011).
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class UserSession(Base):
    """A login session (ADR-011). Only the SHA-256 of the cookie token is stored."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _created_at()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()

    __table_args__ = (Index("ix_sessions_user_id", "user_id"),)


class DatevExport(Base):
    """One DATEV-style booking file (ADR-013), stored as created so it can be downloaded again."""

    __tablename__ = "datev_exports"

    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = _created_at()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    invoice_count: Mapped[int] = mapped_column(Integer)
    # The fiscal year the file is for and the range of document dates in it (header fields).
    fiscal_year_start: Mapped[date] = mapped_column(Date)
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    filename: Mapped[str] = mapped_column(String(100))
    # The file exactly as downloaded (Windows-1252 CSV); a few hundred bytes per invoice.
    content: Mapped[bytes] = mapped_column(LargeBinary)


class PaymentList(Base):
    """A payment proposal list and its CSV, as downloaded (ADR-036)."""

    __tablename__ = "payment_lists"

    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = _created_at()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    invoice_count: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(255))
    content: Mapped[bytes] = mapped_column(LargeBinary)


class ApprovalRule(Base):
    """Who approves invoices of a cost centre above a gross amount (ADR-037)."""

    __tablename__ = "approval_rules"

    id: Mapped[uuid.UUID] = _uuid_pk()
    # Null: every cost centre.
    cost_centre: Mapped[str | None] = mapped_column(String(20))
    above_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    approver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # Set: both have to approve.
    second_approver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint("above_amount >= 0", name="above_amount_not_negative"),
        CheckConstraint("second_approver_id <> approver_id", name="two_people"),
        Index(
            "uq_approval_rules_cost_centre_above_amount",
            "cost_centre",
            "above_amount",
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
    )


class Deputy(Base):
    """Who approves for an approver from `starts_on` to `ends_on`, both days included
    (ADR-037). One setting per approver."""

    __tablename__ = "deputies"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    deputy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint("deputy_id <> user_id", name="other_person"),
        CheckConstraint("ends_on >= starts_on", name="date_order"),
    )


class SkontoReminder(Base):
    """A reminder mail that was sent (ADR-038): one per invoice and discount deadline."""

    __tablename__ = "skonto_reminders"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), primary_key=True
    )
    deadline: Mapped[date] = mapped_column(Date, primary_key=True)
    recipient: Mapped[str] = mapped_column(String(255))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    """Append-only log of who did what to which entity.

    A database trigger rejects UPDATE and DELETE (migration 0005). Rows are ordered by `id`, not
    by `at` (see docs/status.md, lessons learned).
    """

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # The user's email, or "system" / "anonymous" / "seed" for actions without a logged-in user.
    actor: Mapped[str] = mapped_column(String(255))
    # The logged-in user who acted; null for system actions and failed logins.
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(64))
    # Invoice status before and after the action, for actions that change it.
    status_before: Mapped[str | None] = mapped_column(String(20))
    status_after: Mapped[str | None] = mapped_column(String(20))
    # Why: a reviewer's reject or override reason, or the reason for a processing status.
    reason: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    __table_args__ = (Index("ix_audit_events_entity", "entity_type", "entity_id"),)


class SecuritySeverity(enum.StrEnum):
    # Expected noise, worth counting: a mistyped password.
    LOW = "low"
    # Someone tried something they may not do: a 403, an account lockout.
    MEDIUM = "medium"
    # An attack on the process itself: self-approval, a prompt injection in an invoice.
    HIGH = "high"


class SecurityEvent(Base):
    """Append-only log of security-relevant events (R2-4), for approvers to review.

    Next to the audit log (what happened to an entity) it records attempts that changed
    nothing: failed logins, lockouts, refused role checks, self-approval attempts and prompt
    injections found in invoices. A database trigger rejects UPDATE and DELETE (migration 0009).
    """

    __tablename__ = "security_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # For example login_failed, account_locked, forbidden, self_approval_attempt,
    # injection_suspected (see security.py).
    type: Mapped[str] = mapped_column(String(50))
    severity: Mapped[SecuritySeverity] = mapped_column(
        _str_enum(SecuritySeverity, "security_severity")
    )
    # No foreign key: the demo reset deletes invoices, and this log keeps its rows.
    invoice_id: Mapped[uuid.UUID | None]
    # The user who acted, or whose account was targeted (failed login, lockout).
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    __table_args__ = (
        Index("ix_security_events_at", "at"),
        Index("ix_security_events_type", "type"),
        Index("ix_security_events_invoice_id", "invoice_id"),
    )


class LoginFailure(Base):
    """A failed login from one client address, for the per-IP login limit (R4-2, ADR-011).

    Not a log: every login deletes the rows older than the limit's window, so client addresses
    (personal data) are kept for minutes only. The security log records failed logins without
    the address.
    """

    __tablename__ = "login_failures"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # The client's IP address, from trusted proxy headers only (settings.trusted_proxies).
    client_ip: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_login_failures_client_ip_at", "client_ip", "at"),)


class ModelCall(Base):
    """One LLM call with its tokens, cost and latency (ADR-004), also when it failed.

    Append-only like `audit_events`: the identity id gives the order of calls.
    """

    __tablename__ = "model_calls"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # Null for calls not made for one invoice; kept when an invoice is deleted, for cost totals.
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL")
    )
    # The mail a sorting call was for (ADR-031); no foreign key, the cost stays when mails go.
    mail_id: Mapped[uuid.UUID | None]
    # Which LLM step made the call (ADR-002), for example "extraction".
    purpose: Mapped[str] = mapped_column(String(50))
    # The LiteLLM model string, for example gemini/gemini-3.8-flash.
    model: Mapped[str] = mapped_column(String(100))
    status: Mapped[ModelCallStatus] = mapped_column(_str_enum(ModelCallStatus, "model_call_status"))
    # Null when the call failed before the provider reported usage.
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # US dollars, as LiteLLM's price table; null when no price is known or the call failed.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    latency_ms: Mapped[int] = mapped_column(Integer)
    # Why the call did not succeed; never the document text.
    error: Mapped[str | None] = mapped_column(Text)
    # When the call started.
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_model_calls_invoice_id", "invoice_id"),
        # For the per-day cost total and cap.
        Index("ix_model_calls_at", "at"),
    )


class AgentRun(Base):
    """One investigation of a blocked invoice by the exception agent (ADR-018).

    It only proposes: a finding for the reviewer and a German email draft to the supplier. It
    never changes the invoice; humans decide.
    """

    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    status: Mapped[AgentRunStatus] = mapped_column(_str_enum(AgentRunStatus, "agent_run_status"))
    source: Mapped[AgentRunSource] = mapped_column(_str_enum(AgentRunSource, "agent_run_source"))
    # The user who clicked "Investigate"; null for the automatic run after processing.
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # Why a run stopped or failed: max_steps, max_tool_calls, cost_cap, timeout, daily_budget,
    # invalid_output, llm_error, price_unknown, interrupted, internal_error.
    stop_reason: Mapped[str | None] = mapped_column(String(30))
    # A message for the reviewer when the run stopped or failed.
    error: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(100))
    finding: Mapped[str | None] = mapped_column(Text)
    # From the supplier master data, never from the invoice or the model.
    email_to: Mapped[str | None] = mapped_column(String(255))
    email_subject: Mapped[str | None] = mapped_column(Text)
    email_body: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Wall-clock time of the run; for a recorded run, of the original run.
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # A recorded run: when the original run happened.
    recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    steps: Mapped[list["AgentStep"]] = relationship(
        back_populates="run", order_by="AgentStep.id", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_agent_runs_invoice_id", "invoice_id"),
        # One running investigation per invoice.
        Index(
            "uq_agent_runs_invoice_id_running",
            "invoice_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )


class AgentStep(Base):
    """One model call or one tool call of an agent run, in order (`id`)."""

    __tablename__ = "agent_steps"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    # The model step this belongs to (1-based); its tool calls share the number.
    step_no: Mapped[int] = mapped_column(Integer)
    kind: Mapped[AgentStepKind] = mapped_column(_str_enum(AgentStepKind, "agent_step_kind"))
    # Tool calls only: the MCP tool and its one argument.
    tool: Mapped[str | None] = mapped_column(String(50))
    argument: Mapped[str | None] = mapped_column(String(100))
    # Tool calls: the tool's structured result. Model calls: the action the model chose.
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Model calls only.
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    latency_ms: Mapped[int] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped[AgentRun] = relationship(back_populates="steps")

    __table_args__ = (Index("ix_agent_steps_run_id", "run_id"),)


# The size of every stored embedding (ADR-020): the configured model must return vectors of it.
EMBEDDING_DIMENSIONS = 768


class Embedding(Base):
    """The vector of one text under one embedding model (ADR-020), stored once per text.

    Texts are normalised (`booking.text.normalise`) before hashing, so the same line description
    on many invoices is embedded once.
    """

    __tablename__ = "embeddings"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    model: Mapped[str] = mapped_column(String(100))
    text_sha256: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    vector: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (UniqueConstraint("model", "text_sha256"),)


class Booking(Base):
    """The account booked for one invoice line (ADR-020): chosen by a person when approving the
    invoice, or imported history. Booking suggestions are retrieved from these rows.
    """

    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source: Mapped[BookingSource] = mapped_column(_str_enum(BookingSource, "booking_source"))
    # The approved invoice; null for imported history.
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE")
    )
    line_no: Mapped[int] = mapped_column(Integer)
    # Normalised (no spaces, upper case); null when the invoice states none.
    supplier_vat_id: Mapped[str | None] = mapped_column(String(20))
    supplier_name: Mapped[str | None] = mapped_column(Text)
    invoice_number: Mapped[str | None] = mapped_column(String(100))
    issue_date: Mapped[date | None] = mapped_column(Date)
    # The line's item name (BT-153), normalised; the text that is embedded.
    text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(String(64))
    # The SKR03 account (booking/accounts.py).
    account: Mapped[str] = mapped_column(String(8))
    # The top suggestion when the person chose; null when there was none, and for imports.
    suggested_account: Mapped[str | None] = mapped_column(String(8))
    # False when the invoice failed the prompt-injection check: the decision is kept, but its
    # text is never retrieved for another invoice (ADR-020, poisoning of the index).
    searchable: Mapped[bool] = mapped_column(Boolean)
    # Who chose the account; null for imports.
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    # The version of the supplier rule that gave this account (ADR-039); null without one.
    rule_version: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("invoice_id", "line_no"),
        Index("ix_bookings_text_sha256", "text_sha256"),
    )


class SupplierRule(Base):
    """The account a supplier's item is booked to, accepted by an approver (ADR-039). Each
    acceptance for the same item is a new version; at most one of them is active."""

    __tablename__ = "supplier_rules"

    id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"))
    # The item name without its period (`booking.rules.rule_key`).
    line_key: Mapped[str] = mapped_column(Text)
    example_text: Mapped[str] = mapped_column(Text)
    account: Mapped[str] = mapped_column(String(8))
    version: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean)
    accepted_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint(
            "supplier_id", "line_key", "version", name="uq_supplier_rules_supplier_key_version"
        ),
        Index(
            "uq_supplier_rules_active",
            "supplier_id",
            "line_key",
            unique=True,
            postgresql_where=text("active"),
        ),
    )


# Both stemmers (migration 0013): the rulebook is English with German terms.
RULEBOOK_TSVECTOR = (
    "to_tsvector('english', title || ' ' || heading || ' ' || text) || "
    "to_tsvector('german', title || ' ' || heading || ' ' || text)"
)


class RulebookChunk(Base):
    """One section of a rulebook file (docs/rulebook, R3-4b): what the agent's
    `search_rulebook` finds, by vector or by full text."""

    __tablename__ = "rulebook_chunks"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # The file name in docs/rulebook and the heading's anchor in it.
    source: Mapped[str] = mapped_column(String(100))
    anchor: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(Text)
    heading: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    text_sha256: Mapped[str] = mapped_column(String(64))
    # The whole file's SHA-256: the rulebook version the chunk comes from.
    file_sha256: Mapped[str] = mapped_column(String(64))
    # Null until embedded; without a vector the chunk is found by full text only.
    model: Mapped[str | None] = mapped_column(String(100))
    vector: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    tsv: Mapped[str] = mapped_column(TSVECTOR, Computed(RULEBOOK_TSVECTOR, persisted=True))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("source", "anchor"),
        Index("ix_rulebook_chunks_tsv", "tsv", postgresql_using="gin"),
    )


class JobKind(enum.StrEnum):
    """What a job does (ADR-030); each kind has one handler in worker.py."""

    # Read and check a `received` invoice (processing.process_invoice).
    PROCESS = "process"
    # The LLM extraction of a PDF in `awaiting_extraction`.
    EXTRACT = "extract"
    # Embed the invoice's line texts for booking suggestions (ADR-020).
    EMBED = "embed"
    # The exception agent: a started run (payload run_id), or a blocked invoice after processing.
    INVESTIGATE = "investigate"
    # "Run again": read and check an invoice in review once more (a skipped KoSIT check, a
    # failed extraction).
    RERUN = "rerun"
    # The model call that sorts a mail the rules cannot place (ADR-031).
    SORT_MAIL = "sort_mail"
    # The day's Skonto reminder mails (ADR-038).
    SKONTO_REMINDER = "skonto_reminder"


class JobStatus(enum.StrEnum):
    QUEUED = "queued"
    # Claimed by a worker until `locked_until`; after that it counts as interrupted.
    RUNNING = "running"
    DONE = "done"
    # Every attempt failed: shown to approvers, who can queue it again.
    FAILED = "failed"


# A job is open while it waits or runs: one open job per kind and invoice.
OPEN_JOB = "status IN ('queued', 'running')"


class Job(Base):
    """One unit of background work in the PostgreSQL job queue (ADR-030).

    Workers claim the oldest due job with `SELECT ... FOR UPDATE SKIP LOCKED`, so two workers
    never take the same one. A failed attempt is queued again with a backoff until
    `max_attempts`; then the job is `failed` and stays visible.
    """

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[JobKind] = mapped_column(_str_enum(JobKind, "job_kind"))
    status: Mapped[JobStatus] = mapped_column(
        _str_enum(JobStatus, "job_status"), default=JobStatus.QUEUED
    )
    # Jobs go with their invoice (the demo reset deletes invoices).
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE")
    )
    # A sorting job's mail; jobs go with it.
    mail_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("mail_messages.id", ondelete="CASCADE")
    )
    # Plain JSON values the handler needs besides the invoice, for example an agent run's id.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer)
    # Not claimed before this time: the backoff after a failed attempt.
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # A running job's lease; a worker that stopped without finishing loses it.
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The worker that claimed it last (host name and process id).
    locked_by: Mapped[str | None] = mapped_column(String(100))
    # The last failed attempt's error, never document text.
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="attempts_range"),
        # The claim query: due queued jobs, oldest first.
        Index(
            "ix_jobs_queued_run_after",
            "run_after",
            "id",
            postgresql_where=text("status = 'queued'"),
        ),
        Index("ix_jobs_status", "status"),
        Index("ix_jobs_invoice_id", "invoice_id"),
        Index(
            "uq_jobs_kind_invoice_id_open",
            "kind",
            "invoice_id",
            unique=True,
            postgresql_where=text(OPEN_JOB),
        ),
        Index(
            "uq_jobs_kind_mail_id_open",
            "kind",
            "mail_id",
            unique=True,
            postgresql_where=text(OPEN_JOB),
        ),
    )


class MailSource(enum.StrEnum):
    """How a mail reached the inbox (ADR-031)."""

    # Fetched from the configured IMAP mailbox.
    IMAP = "imap"
    # A packaged sample, injected by "send sample mail" (the demo has no mail server).
    SAMPLE = "sample"


class MailStatus(enum.StrEnum):
    # Stored with its text and attachments.
    RECEIVED = "received"
    # Larger than INVOICEGUARD_MAIL_MAX_BYTES: only its headers were read, nothing else.
    TOO_LARGE = "too_large"
    # Not readable as a mail at all.
    UNREADABLE = "unreadable"


class MailType(enum.StrEnum):
    """What a mail is (P2 sorting): a closed list. A label for people; it never changes an
    invoice's status."""

    INVOICE = "invoice"
    REMINDER = "reminder"
    ORDER_CONFIRMATION = "order_confirmation"
    QUESTION = "question"
    OTHER = "other"


class MailTypeSource(enum.StrEnum):
    # A rule in code (inbox/sorting.py) placed it.
    RULE = "rule"
    # The one model call for mails the rules cannot place.
    MODEL = "model"


class AttachmentOutcome(enum.StrEnum):
    """What became of one attachment (ADR-031)."""

    # A new invoice, through the upload path.
    INVOICE = "invoice"
    # The same file (SHA-256) is already an invoice; linked to it.
    DUPLICATE = "duplicate"
    # Not an XML or PDF whose extension and content agree.
    NOT_INVOICE = "not_invoice"
    # Larger than INVOICEGUARD_MAX_UPLOAD_BYTES.
    TOO_LARGE = "too_large"
    # Refused by a rule: demo mode and a PDF without e-invoice XML, or too many attachments.
    REFUSED = "refused"


class MailMessage(Base):
    """One received mail (ADR-031). Its headers and text are untrusted data: shown as text,
    scanned for prompt injections, never followed (links) and never put in a system prompt.
    The raw message is kept in the file storage under its SHA-256.
    """

    __tablename__ = "mail_messages"

    id: Mapped[uuid.UUID] = _uuid_pk()
    source: Mapped[MailSource] = mapped_column(_str_enum(MailSource, "mail_source"))
    status: Mapped[MailStatus] = mapped_column(_str_enum(MailStatus, "mail_status"))
    # Of the raw message; the same message twice is stored once.
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    # Relative to the storage root; null when only the headers were read (too large).
    storage_path: Mapped[str | None] = mapped_column(String(255))
    # The headers as sent, cut to their column sizes; the sender can write anything here.
    message_id: Mapped[str | None] = mapped_column(String(255))
    from_address: Mapped[str | None] = mapped_column(String(320))
    # The From address's domain, lower case: what the sender checks compare (ADR-031).
    from_domain: Mapped[str | None] = mapped_column(String(255))
    from_name: Mapped[str | None] = mapped_column(String(255))
    reply_to: Mapped[str | None] = mapped_column(String(320))
    subject: Mapped[str | None] = mapped_column(Text)
    # The Date header; null when missing or not a date.
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When we received it: the start of the receipt-to-queue time and of the archive record.
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # The plain text (from text/plain, or text/html without its markup), cut to a limit.
    body_text: Mapped[str | None] = mapped_column(Text)
    # The prompt-injection scan of subject and text (R2-4): the findings, empty when none.
    injection_findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    # The receiving server's SPF, DKIM and DMARC verdicts (inbox/signals.py); null without an
    # Authentication-Results header from it.
    authentication: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Null until sorted: the model has not run yet, or cannot (no key, budget, a failed job).
    mail_type: Mapped[MailType | None] = mapped_column(_str_enum(MailType, "mail_type"))
    type_source: Mapped[MailTypeSource | None] = mapped_column(
        _str_enum(MailTypeSource, "mail_type_source")
    )
    # The rule that placed it ("invoice_attachment", "bulk_mail"); null for the model.
    type_rule: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = _created_at()

    attachments: Mapped[list["MailAttachment"]] = relationship(
        back_populates="mail", order_by="MailAttachment.position", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_mail_messages_received_at", "received_at"),)


class MailAttachment(Base):
    """One attachment of a mail and what became of it; the bytes are in the raw message, and
    an invoice's file in the storage like an upload's."""

    __tablename__ = "mail_attachments"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    mail_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mail_messages.id", ondelete="CASCADE"))
    # 1-based, in the order of the message.
    position: Mapped[int] = mapped_column(Integer)
    # The sender's file name, for display only (never a path).
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[AttachmentOutcome] = mapped_column(
        _str_enum(AttachmentOutcome, "attachment_outcome")
    )
    # The invoice it became, or the existing one it duplicates; null otherwise. Kept when the
    # demo reset deletes invoices.
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL")
    )
    # Why it is not an invoice, for people.
    detail: Mapped[str | None] = mapped_column(Text)

    mail: Mapped[MailMessage] = relationship(back_populates="attachments")

    __table_args__ = (
        UniqueConstraint("mail_id", "position"),
        Index("ix_mail_attachments_invoice_id", "invoice_id"),
    )


class ArchiveKind(enum.StrEnum):
    """What an archive record holds (ADR-032)."""

    # An invoice file as received (upload or mail attachment).
    ORIGINAL = "original"
    # A received mail as it arrived, with all its attachments.
    MAIL = "mail"
    # The KoSIT report (XML), or what the validation said when there is no report (JSON).
    VALIDATION_REPORT = "validation_report"


class ArchiveSource(enum.StrEnum):
    UPLOAD = "upload"
    MAIL = "mail"


class ArchiveRecord(Base):
    """Append-only archive of every received file (ADR-032, §147 AO): the original bytes, their
    SHA-256, the receipt time, the source, the validation reports and the retention date.

    A trigger rejects UPDATE and DELETE (migration 0020), and the api's role may only read and
    insert. A file processed again gets a new validation report row; nothing is overwritten. No
    foreign keys: the records outlive the working tables (the demo reset deletes invoices; only
    its owner role may empty this table).
    """

    __tablename__ = "archive_records"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[ArchiveKind] = mapped_column(_str_enum(ArchiveKind, "archive_kind"))
    invoice_id: Mapped[uuid.UUID | None]
    mail_id: Mapped[uuid.UUID | None]
    source: Mapped[ArchiveSource] = mapped_column(_str_enum(ArchiveSource, "archive_source"))
    # The sender's or uploader's file name, for display only.
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(100))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    # When the file reached us (a report: when the validation ran).
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The earliest day it may be deleted (§147 Abs. 3 and 4 AO); see archive.py.
    retain_until: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("ix_archive_records_invoice_id", "invoice_id"),
        Index("ix_archive_records_mail_id", "mail_id"),
        Index("ix_archive_records_sha256", "sha256"),
    )


class ViesResult(Base):
    """A cached VIES answer for one VAT ID (ADR-033): only `valid` or `invalid`, never "not
    checkable", so a VIES outage is asked again next time. Kept for INVOICEGUARD_VIES_CACHE_DAYS."""

    __tablename__ = "vies_results"

    # Normalised: country prefix and number, upper case, no spaces.
    vat_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    valid: Mapped[bool] = mapped_column(Boolean)
    # As VIES returns them; Germany returns none ("---" is stored as None).
    name: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
