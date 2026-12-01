"""Invoice processing as a LangGraph graph (ADR-007, ADR-015): one thread per invoice, the
thread ID is the invoice ID, and the state is checkpointed in PostgreSQL (checkpoints.py).

    START ─┬─ read ────┬─ checks ─┬─ review ─ decide ─ END
           ├─ extract ─┴──────────┤     ▲          │
           └──────────────────────┘     └──────────┘ while the invoice stays in review

    and decide ─ read when a rejected invoice is reopened, or an invoice is run again.

- read: reads the XML and validates it with KoSIT (ADR-009). A PDF without XML ends in
  `awaiting_extraction`, a file that cannot be read in `failed`; both go straight to review.
- extract: the LLM extraction of a plain PDF (ADR-010), awaiting_extraction → processing.
- checks: stores the fields and runs the checks; any failed check ends in `blocked`, else `ready`.
- review: pauses with `interrupt()`. Only a reviewer's decision resumes it (review.py).
- decide: writes the decision's status and its audit row in one transaction: `approved`,
  `rejected`, or for the four-eyes override (ADR-016) `override_requested` (then the thread
  pauses at review again for an approver) and back to `blocked` when the approver declines.
  Reopening a rejected invoice (ADR-016) writes `processing`, clears the old fields and check
  results and goes on to read, so the checks run again on today's master data. "Run again"
  (`rerun`, ADR-030) does the same for an invoice in review whose KoSIT check was skipped or
  that failed (an extraction that did not succeed); only the worker makes this decision.

Every run ends paused at review, whatever its outcome, because a reviewer can reject failed and
waiting invoices too. A new run on a thread (extraction after waiting, a re-run after a restart)
starts again from START; a run that starts at review only pauses an invoice for its decision.

A run starts after a claim, a conditional update to `processing`, and holds the invoice's
advisory lock, as every decision does, so work on one thread happens one at a time. Status
changes write audit events. Plain sync functions: FastAPI runs them in its thread pool (ADR-008).
"""

import logging
import uuid
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal, NotRequired, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from pydantic import TypeAdapter
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api.archive import archive_validation
from invoiceguard_api.bank_changes import open_request, payment_block
from invoiceguard_api.booking.record import BookingChoice, record_bookings
from invoiceguard_api.checkpoints import (
    engine_of,
    invoice_lock,
    open_checkpointer,
    try_lock_invoice,
)
from invoiceguard_api.checks import (
    KositValidator,
    final_status,
    load_context,
    replace_results,
    run_checks,
    summarise,
)
from invoiceguard_api.checks.iban import CHECK_TYPE as IBAN_CHECK_TYPE
from invoiceguard_api.checks.iban import new_account
from invoiceguard_api.checks.model import CheckContext, PrintedValues, Validation
from invoiceguard_api.checks.pdf_xml import read_printed
from invoiceguard_api.checks.sender import DOMAIN_CHECK_TYPE
from invoiceguard_api.extraction import Extraction, PdfExtractor
from invoiceguard_api.extraction.model import FieldConfidence
from invoiceguard_api.injection import InjectionScan
from invoiceguard_api.injection import scan as scan_injection
from invoiceguard_api.jobs import enqueue
from invoiceguard_api.models import (
    AuditEvent,
    BankChangeRequest,
    BankChangeStatus,
    Check,
    CheckStatus,
    FieldSource,
    Invoice,
    InvoiceField,
    InvoiceStatus,
    JobKind,
    ModelCall,
    SecuritySeverity,
    SkontoStepRow,
    SourceType,
    User,
    UserRole,
)
from invoiceguard_api.parsing import (
    NoEmbeddedXml,
    ParsedInvoice,
    ParseError,
    invoice_xml,
    read_invoice_xml,
)
from invoiceguard_api.parsing.fields import LINE_TERMS, to_field_rows
from invoiceguard_api.parsing.payment_terms import skonto_steps
from invoiceguard_api.routing import (
    OVERRIDE_STEP_ACTION,
    STEP_ACTION,
    Plan,
    RoutingRefused,
    plan_approval,
)
from invoiceguard_api.security import INJECTION, LOOKALIKE_SENDER, security_event
from invoiceguard_api.status_reasons import (
    AWAITING_EXTRACTION_REASON,
    BUDGET_REASON,
    EXTRACTION_OFF_REASON,
    INTERNAL_ERROR_REASON,
    RESTART_REASON,
    failed_checks_reason,
)
from invoiceguard_api.storage import FileStorage
from invoiceguard_api.vies import ViesClient, check_vat_id

logger = logging.getLogger(__name__)

SYSTEM_ACTOR = "system"
EXTRACTION_PURPOSE = "extraction"
NO_XML = Validation(
    outcome="not_applicable",
    reason="No e-invoice XML to validate: the fields were extracted from the PDF by an LLM.",
)
# The statuses a thread is paused at review in: a reviewer can decide on these.
IN_REVIEW = frozenset(
    {
        InvoiceStatus.READY,
        InvoiceStatus.BLOCKED,
        InvoiceStatus.FAILED,
        InvoiceStatus.AWAITING_EXTRACTION,
        InvoiceStatus.OVERRIDE_REQUESTED,
    }
)

Start = Literal["read", "extract", "review"]
Action = Literal[
    "approve",
    "approve_step",
    "reject",
    "request_override",
    "confirm_override",
    "confirm_step",
    "decline_override",
    "reopen",
    "rerun",
]
# The status each decision writes; reject is allowed in every review status.
NEW_STATUS: dict[Action, InvoiceStatus] = {
    "approve": InvoiceStatus.APPROVED,
    # The first of two approvals under a rule (ADR-037): the invoice stays where it is.
    "approve_step": InvoiceStatus.READY,
    "reject": InvoiceStatus.REJECTED,
    "request_override": InvoiceStatus.OVERRIDE_REQUESTED,
    "confirm_override": InvoiceStatus.APPROVED,
    "confirm_step": InvoiceStatus.OVERRIDE_REQUESTED,
    "decline_override": InvoiceStatus.BLOCKED,
    "reopen": InvoiceStatus.PROCESSING,
    "rerun": InvoiceStatus.PROCESSING,
}
AUDIT_ACTION: dict[Action, str] = {
    "approve": "invoice.approved",
    "approve_step": STEP_ACTION,
    "reject": "invoice.rejected",
    "request_override": "invoice.override_requested",
    "confirm_override": "invoice.override_confirmed",
    "confirm_step": OVERRIDE_STEP_ACTION,
    "decline_override": "invoice.override_declined",
    "reopen": "invoice.reopened",
    "rerun": "invoice.rerun",
}
# The decisions after which read and checks run again on the same thread.
READ_AGAIN: frozenset[Action] = frozenset({"reopen", "rerun"})


class Decision(TypedDict):
    """A reviewer's decision, the value that resumes a thread paused at review."""

    action: Action
    user_id: str
    actor: str
    # The status the reviewer decided on; decide refuses to write if it has changed since.
    status_before: str
    reason: str | None
    # Approve and confirm_override: the account the user chose per line (ADR-020); written
    # with the decision. Not set by older clients and other decisions.
    bookings: NotRequired[list[BookingChoice]]


# The decisions that lead to payment: refused while a bank change request blocks it.
PAYING: frozenset[Action] = frozenset(
    {"approve", "approve_step", "request_override", "confirm_override", "confirm_step"}
)
# The decisions that approve an invoice, and with it the accounts chosen for its lines.
APPROVING: frozenset[Action] = frozenset({"approve", "confirm_override"})
# The first of two approvals under a rule (ADR-037).
STEPS: frozenset[Action] = frozenset({"approve_step", "confirm_step"})
# The approver's side of a requested override.
CONFIRMING: frozenset[Action] = frozenset({"confirm_override", "confirm_step"})


class RunState(TypedDict, total=False):
    """The checkpointed state: plain JSON values only (see checkpoints.py)."""

    invoice_id: str
    start: Start
    # What read or extract hands to checks (a `Reading` as JSON); None when there is nothing.
    reading: dict[str, Any] | None
    decision: Decision


@dataclass(frozen=True)
class Reading:
    """The invoice as read from XML or extracted by an LLM, before the checks."""

    invoice: ParsedInvoice
    validation: Validation
    # Set for LLM extraction only: a confidence per field (ADR-010).
    confidences: tuple[FieldConfidence, ...] | None = None
    # Set with the confidences: lines whose unit price was calculated.
    derived_prices: tuple[int, ...] = ()
    confidence_threshold: Decimal = Decimal(1)
    # Added to the audit event of the final status (the extraction's model and cost).
    details: dict[str, Any] | None = None
    # The prompt-injection scan of the document text (R2-4); None for a reading from a
    # checkpoint written before the scan existed.
    injection: InjectionScan | None = None
    # What the PDF of a hybrid invoice prints of its XML (ADR-034).
    printed: PrintedValues | None = None


READING = TypeAdapter(Reading)


@dataclass(frozen=True)
class Services:
    """What the nodes work with; passed to each run as its context, never checkpointed."""

    session_factory: sessionmaker[Session]
    storage: FileStorage
    # Only a run that reads XML needs the validator, only extraction the extractor.
    validator: KositValidator | None
    extractor: PdfExtractor | None
    # The seller's VAT ID at VIES (ADR-033); None: no VIES check.
    vies: ViesClient | None = None


class StaleDecision(Exception):
    """The invoice is no longer in the status the reviewer decided on; nothing was written."""


class ReopenRefused(Exception):
    """Only a rejected invoice is reopened (never an approved one, ADR-016); nothing was
    written. The endpoint checks this first; decide checks it again."""


class RerunRefused(Exception):
    """The invoice may not be run again (see `rerun_refusal`); nothing was written."""


class PaymentBlocked(Exception):
    """A bank change request of the invoice is open or rejected (ADR-035); nothing was
    written. The endpoints check this first; decide checks it again."""


class ForbiddenDecision(Exception):
    """The user may not make this decision (not an approver, or their own override request);
    nothing was written. The endpoints check this first; decide checks it again."""


# --- Status and audit writes -------------------------------------------------------------------


def _status_event(
    invoice_id: uuid.UUID,
    old: InvoiceStatus,
    new: InvoiceStatus,
    reason: str | None,
    **extra: Any,
) -> AuditEvent:
    return AuditEvent(
        actor=SYSTEM_ACTOR,
        action="invoice.status_changed",
        entity_type="invoice",
        entity_id=str(invoice_id),
        status_before=old.value,
        status_after=new.value,
        reason=reason,
        details=extra,
    )


def _claim(session: Session, invoice_id: uuid.UUID, waiting: InvoiceStatus) -> bool:
    """Move an invoice from `waiting` to `processing`; False if another run has it or it is done."""
    claimed = session.execute(
        update(Invoice)
        .where(Invoice.id == invoice_id, Invoice.status == waiting)
        .values(status=InvoiceStatus.PROCESSING, status_reason=None)
        .returning(Invoice.id)
    ).scalar_one_or_none()
    if claimed is None:
        session.rollback()
        return False
    session.add(_status_event(invoice_id, waiting, InvoiceStatus.PROCESSING, None))
    session.commit()
    return True


def _finish(
    session: Session,
    invoice: Invoice,
    status: InvoiceStatus,
    reason: str | None,
    **extra: Any,
) -> None:
    session.add(_status_event(invoice.id, invoice.status, status, reason, **extra))
    invoice.status = status
    invoice.status_reason = reason
    session.commit()
    logger.info("Invoice %s is %s", invoice.id, status.value)


def _fail_internal(session: Session, invoice: Invoice, step: str) -> None:
    """After an unexpected error: log it, drop the step's writes and end in `failed`."""
    logger.exception("%s invoice %s failed", step, invoice.id)
    session.rollback()
    _finish(session, invoice, InvoiceStatus.FAILED, INTERNAL_ERROR_REASON)


def _status(session_factory: sessionmaker[Session], invoice_id: uuid.UUID) -> InvoiceStatus | None:
    with session_factory() as session:
        return session.scalar(select(Invoice.status).where(Invoice.id == invoice_id))


def override_requester(session: Session, invoice_id: uuid.UUID) -> uuid.UUID | None:
    """The user who made the invoice's latest override request, from the audit log."""
    return session.scalar(
        select(AuditEvent.user_id)
        .where(
            AuditEvent.entity_type == "invoice",
            AuditEvent.entity_id == str(invoice_id),
            AuditEvent.action == AUDIT_ACTION["request_override"],
        )
        .order_by(AuditEvent.id.desc())
        .limit(1)
    )


def failed_checks(session: Session, invoice_id: uuid.UUID) -> list[str]:
    """The types of the invoice's failed checks, sorted."""
    return list(
        session.scalars(
            select(Check.type)
            .where(Check.invoice_id == invoice_id, Check.status == CheckStatus.FAILED)
            .order_by(Check.type)
        )
    )


# --- Reading and checks -------------------------------------------------------------------------


def _xml_fields(invoice_id: uuid.UUID, parsed: ParsedInvoice) -> list[InvoiceField]:
    return [
        InvoiceField(
            invoice_id=invoice_id,
            code=row.code,
            line_no=row.line_no,
            value=row.value,
            source=FieldSource.XML,
        )
        for row in to_field_rows(parsed)
    ]


def _llm_fields(invoice_id: uuid.UUID, extraction: Extraction) -> list[InvoiceField]:
    """Each row with its confidence and evidence; line terms share their line's (ADR-010)."""
    terms = {field.code: field for field in extraction.confidences if field.code is not None}
    lines = {field.line_no: field for field in extraction.confidences if field.line_no is not None}
    rows = []
    for row in to_field_rows(extraction.invoice):
        field = terms[row.code] if row.line_no is None else lines[row.line_no]
        rows.append(
            InvoiceField(
                invoice_id=invoice_id,
                code=row.code,
                line_no=row.line_no,
                value=row.value,
                source=FieldSource.DERIVED
                if row.code == LINE_TERMS["net_price"] and row.line_no in extraction.derived_prices
                else FieldSource.LLM,
                confidence=field.confidence,
                evidence=field.evidence,
            )
        )
    return rows


def _request_bank_change(session: Session, invoice: Invoice, context: CheckContext) -> None:
    """A new IBAN of a known supplier opens a bank change request; nothing is saved to the
    registry (ADR-035)."""
    iban = new_account(context)
    if iban is None or context.supplier is None:
        return
    uploader = session.execute(
        select(User.id, User.email)
        .join(AuditEvent, AuditEvent.user_id == User.id)
        .where(
            AuditEvent.entity_type == "invoice",
            AuditEvent.entity_id == str(invoice.id),
            # invoices.RECEIVED_ACTION; invoices imports this module.
            AuditEvent.action == "invoice.received",
        )
    ).first()
    open_request(
        session,
        invoice.id,
        context.supplier.id,
        iban,
        uploader=None if uploader is None else (uploader.id, uploader.email),
    )


def _check_and_finish(
    session: Session, invoice: Invoice, reading: Reading, vies: ViesClient | None
) -> None:
    """Replace the fields and check results and set the final status, in one transaction."""
    parsed = reading.invoice
    # Asked before anything is written, so the request (up to its timeout) holds no row locks.
    vat_id_check = (
        None
        if vies is None or parsed.seller_vat_id is None
        else check_vat_id(session, vies, parsed.seller_vat_id, datetime.now(UTC))
    )
    extraction = (
        None
        if reading.confidences is None
        else Extraction(parsed, reading.confidences, reading.derived_prices)
    )
    fields = (
        _xml_fields(invoice.id, parsed)
        if extraction is None
        else _llm_fields(invoice.id, extraction)
    )
    session.execute(delete(InvoiceField).where(InvoiceField.invoice_id == invoice.id))
    session.add_all(fields)
    session.execute(delete(SkontoStepRow).where(SkontoStepRow.invoice_id == invoice.id))
    session.add_all(
        SkontoStepRow(
            invoice_id=invoice.id, until=step.until, percent=step.percent, amount=step.amount
        )
        for step in skonto_steps(parsed)
    )
    context = load_context(
        session,
        invoice.id,
        parsed,
        reading.validation,
        extraction,
        reading.confidence_threshold,
        reading.injection,
        vat_id_check,
        reading.printed,
    )
    results = run_checks(context)
    replace_results(session, invoice.id, results)
    _request_bank_change(session, invoice, context)
    archive_validation(session, invoice.id, invoice.mail_id, reading.validation)
    if reading.injection is not None and reading.injection.findings:
        session.add(
            security_event(
                INJECTION,
                SecuritySeverity.HIGH,
                invoice_id=invoice.id,
                sources=list(reading.injection.sources),
                findings=[asdict(finding) for finding in reading.injection.findings],
            )
        )
    for result in results:
        if result.type == DOMAIN_CHECK_TYPE and "lookalike" in result.evidence:
            session.add(
                security_event(
                    LOOKALIKE_SENDER,
                    SecuritySeverity.HIGH,
                    invoice_id=invoice.id,
                    **result.evidence,
                    blocked=result.status is CheckStatus.FAILED,
                )
            )
    summary = summarise(results)
    status = final_status(results)
    reason = (
        None if status is InvoiceStatus.READY else failed_checks_reason(summary["failed_checks"])
    )
    _finish(
        session,
        invoice,
        status,
        reason,
        syntax=parsed.syntax,
        warnings=list(parsed.warnings),
        checks=summary,
        **(reading.details or {}),
    )


def _read_xml(
    session: Session,
    storage: FileStorage,
    validator: KositValidator,
    extraction_on: bool,
    invoice: Invoice,
) -> Reading | None:
    try:
        content = storage.read(invoice.storage_path)
        xml = invoice_xml(content, invoice.source_type)
        parsed = read_invoice_xml(xml)
    except NoEmbeddedXml:
        reason = AWAITING_EXTRACTION_REASON if extraction_on else EXTRACTION_OFF_REASON
        _finish(session, invoice, InvoiceStatus.AWAITING_EXTRACTION, reason)
        return None
    except ParseError as error:
        _finish(session, invoice, InvoiceStatus.FAILED, str(error))
        return None
    # A ZUGFeRD PDF shows its printed text to people: scan that as well as the XML.
    pdf = content if invoice.source_type is SourceType.PDF else None
    # The claim is committed and nothing is written yet, so the call (up to the validator
    # timeout) holds no row locks.
    return Reading(
        parsed,
        validator.validate(xml),
        injection=scan_injection(xml=xml, pdf=pdf),
        printed=None if pdf is None else read_printed(parsed, pdf),
    )


def _extract(
    session: Session, storage: FileStorage, extractor: PdfExtractor, invoice: Invoice
) -> Reading | None:
    # The claim is committed, so the model calls (seconds each) hold no row locks.
    pdf = storage.read(invoice.storage_path)
    result = extractor.extract(pdf)
    session.add_all(
        ModelCall(
            invoice_id=invoice.id,
            at=call.at,
            purpose=EXTRACTION_PURPOSE,
            model=call.model,
            status=call.status,
            input_tokens=call.input_tokens,
            output_tokens=call.output_tokens,
            cost_usd=call.cost_usd,
            latency_ms=call.latency_ms,
            error=call.error,
        )
        for call in result.calls
    )
    # Committed on its own: the cost stays logged even if a later step fails.
    session.commit()
    summary = {
        "model": extractor.model,
        "calls": len(result.calls),
        "cost_usd": str(sum((call.cost_usd or Decimal(0) for call in result.calls), Decimal(0))),
    }
    if result.extraction is None:
        _finish(session, invoice, InvoiceStatus.FAILED, result.failure, extraction=summary)
        return None
    return Reading(
        result.extraction.invoice,
        NO_XML,
        result.extraction.confidences,
        result.extraction.derived_prices,
        extractor.confidence_threshold,
        {"extraction": summary},
        scan_injection(pdf=pdf),
    )


# --- Graph nodes --------------------------------------------------------------------------------


def _load(session: Session, state: RunState) -> Invoice:
    return session.get_one(Invoice, uuid.UUID(state["invoice_id"]))


def _reading_update(reading: Reading | None) -> RunState:
    return {"reading": None if reading is None else READING.dump_python(reading, mode="json")}


def _read_node(state: RunState, runtime: Runtime[Services]) -> RunState:
    services = runtime.context
    if services.validator is None:
        raise ValueError("A run that reads XML needs the KoSIT validator.")
    with services.session_factory() as session:
        invoice = _load(session, state)
        try:
            reading = _read_xml(
                session,
                services.storage,
                services.validator,
                services.extractor is not None,
                invoice,
            )
        except Exception:
            _fail_internal(session, invoice, "Processing")
            reading = None
    return _reading_update(reading)


def _extract_node(state: RunState, runtime: Runtime[Services]) -> RunState:
    services = runtime.context
    if services.extractor is None:
        raise ValueError("An extraction run needs the PDF extractor.")
    with services.session_factory() as session:
        invoice = _load(session, state)
        try:
            reading = _extract(session, services.storage, services.extractor, invoice)
        except Exception:
            _fail_internal(session, invoice, "Extracting")
            reading = None
    return _reading_update(reading)


def _checks_node(state: RunState, runtime: Runtime[Services]) -> RunState:
    reading = READING.validate_python(state["reading"])
    with runtime.context.session_factory() as session:
        invoice = _load(session, state)
        try:
            _check_and_finish(session, invoice, reading, runtime.context.vies)
        except Exception:
            _fail_internal(session, invoice, "Checking")
    # The invoice data is stored in its tables now; the checkpoint need not keep a copy.
    return {"reading": None}


def _review_node(state: RunState) -> RunState:
    # The first statement: LangGraph runs a node again from its start when it resumes, so
    # nothing may happen here before the pause (ADR-015).
    decision: Decision = interrupt({"invoice_id": state["invoice_id"]})
    return {"decision": decision}


def _check_override_decider(session: Session, invoice: Invoice, decision: Decision) -> None:
    """Four eyes (ADR-016): only an approver, and never the requester, decides an override."""
    user = session.get(User, uuid.UUID(decision["user_id"]))
    if user is None or user.role is not UserRole.APPROVER:
        raise ForbiddenDecision(f"{decision['actor']} is not an approver")
    if override_requester(session, invoice.id) == user.id:
        raise ForbiddenDecision(f"{decision['actor']} requested this override")


def _check_routing(session: Session, invoice: Invoice, decision: Decision) -> Plan:
    """The approval rules (ADR-037), read again at the moment of writing."""
    user = session.get_one(User, uuid.UUID(decision["user_id"]))
    try:
        plan = plan_approval(session, invoice.id, user)
    except RoutingRefused as error:
        raise ForbiddenDecision(str(error)) from error
    # The rules changed since the request: a step must not approve, nor the reverse.
    if plan.final == (decision["action"] in STEPS):
        raise StaleDecision(f"The approval rules for invoice {invoice.id} changed")
    return plan


def _decision_event(
    session: Session, invoice: Invoice, decision: Decision, plan: Plan | None
) -> AuditEvent:
    action = decision["action"]
    details: dict[str, Any] = {}
    if plan is not None and plan.slot is not None:
        details["approval_for"] = str(plan.slot)
    if action in ("request_override", "confirm_override", "confirm_step", "decline_override"):
        details["failed_checks"] = failed_checks(session, invoice.id)
    if decision.get("bookings"):
        details["bookings"] = decision["bookings"]
    return AuditEvent(
        actor=decision["actor"],
        user_id=uuid.UUID(decision["user_id"]),
        action=AUDIT_ACTION[action],
        entity_type="invoice",
        entity_id=str(invoice.id),
        status_before=invoice.status.value,
        status_after=NEW_STATUS[action].value,
        reason=decision["reason"],
        details=details,
    )


def _decide_node(state: RunState, runtime: Runtime[Services]) -> RunState:
    """The only place that writes a decision: the status and one audit row, one commit."""
    decision = state["decision"]
    with runtime.context.session_factory() as session:
        invoice = session.get(
            Invoice, uuid.UUID(state["invoice_id"]), with_for_update=True, populate_existing=True
        )
        if invoice is None or invoice.status.value != decision["status_before"]:
            raise StaleDecision(
                f"Invoice {state['invoice_id']} is no longer {decision['status_before']}"
            )
        if decision["action"] in (*CONFIRMING, "decline_override"):
            _check_override_decider(session, invoice, decision)
        if decision["action"] in PAYING and (blocked := payment_block(session, invoice.id)):
            raise PaymentBlocked(blocked)
        plan = None
        if decision["action"] in APPROVING | STEPS:
            plan = _check_routing(session, invoice, decision)
        if decision["action"] == "reopen" and invoice.status is not InvoiceStatus.REJECTED:
            raise ReopenRefused(f"Invoice {invoice.id} is {invoice.status.value}")
        if decision["action"] == "rerun" and (refused := rerun_refusal(session, invoice)):
            raise RerunRefused(refused)
        if decision["action"] in READ_AGAIN:
            # Read and checks write them again; until then nothing out of date is shown.
            session.execute(delete(InvoiceField).where(InvoiceField.invoice_id == invoice.id))
            session.execute(delete(Check).where(Check.invoice_id == invoice.id))
            session.execute(delete(SkontoStepRow).where(SkontoStepRow.invoice_id == invoice.id))
        session.add(_decision_event(session, invoice, decision, plan))
        if decision["action"] in APPROVING:
            record_bookings(
                session, invoice.id, uuid.UUID(decision["user_id"]), decision.get("bookings", [])
            )
        invoice.status = NEW_STATUS[decision["action"]]
        if decision["action"] not in STEPS:
            invoice.status_reason = decision["reason"]
        session.commit()
        logger.info("Invoice %s is %s by %s", invoice.id, invoice.status.value, decision["actor"])
    return {}


def _after_decide(state: RunState) -> str:
    # A reopened or rerun invoice is read and checked again, then pauses at review.
    if state["decision"]["action"] in READ_AGAIN:
        return "read"
    # A decision that leaves the invoice in review (an override request waiting for the
    # approver, a declined override back in `blocked`) pauses the thread at review again.
    return "review" if NEW_STATUS[state["decision"]["action"]] in IN_REVIEW else END


def _start(state: RunState) -> Start:
    return state["start"]


def _after_reading(state: RunState) -> Literal["checks", "review"]:
    return "checks" if state.get("reading") is not None else "review"


def _build_graph() -> StateGraph[RunState, Services, RunState, RunState]:
    graph = StateGraph(RunState, context_schema=Services)
    graph.add_node("read", _read_node)
    graph.add_node("extract", _extract_node)
    graph.add_node("checks", _checks_node)
    graph.add_node("review", _review_node)
    graph.add_node("decide", _decide_node)
    graph.add_conditional_edges(START, _start, ["read", "extract", "review"])
    graph.add_conditional_edges("read", _after_reading, ["checks", "review"])
    graph.add_conditional_edges("extract", _after_reading, ["checks", "review"])
    graph.add_edge("checks", "review")
    graph.add_edge("review", "decide")
    graph.add_conditional_edges("decide", _after_decide, ["review", "read", END])
    return graph


GRAPH = _build_graph()
Graph = CompiledStateGraph[RunState, Services, RunState, RunState]


# --- Running threads ----------------------------------------------------------------------------


@contextmanager
def _open_graph(session_factory: sessionmaker[Session]) -> Iterator[Graph]:
    with open_checkpointer(engine_of(session_factory)) as checkpointer:
        yield GRAPH.compile(checkpointer=checkpointer)


def _config(invoice_id: uuid.UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(invoice_id)}}


def _invoke(
    graph: Graph, services: Services, invoice_id: uuid.UUID, value: RunState | Command[Any]
) -> None:
    # "sync": each step's checkpoint is stored before the next step starts.
    graph.invoke(value, _config(invoice_id), context=services, durability="sync")


def _run(services: Services, invoice_id: uuid.UUID, start: Start) -> None:
    with _open_graph(services.session_factory) as graph:
        _invoke(graph, services, invoice_id, {"invoice_id": str(invoice_id), "start": start})


def paused_for_review(graph: Graph, invoice_id: uuid.UUID) -> bool:
    state = graph.get_state(_config(invoice_id))
    return state.next == ("review",) and any(task.interrupts for task in state.tasks)


def _pause_for_review(graph: Graph, services: Services, invoice_id: uuid.UUID) -> bool:
    """Start a run at review unless the thread is paused there; True if it started one.

    For invoices from before the graph (ADR-015), and for a thread whose last decision failed
    after it had resumed: the new run replaces that half-done one.
    """
    if paused_for_review(graph, invoice_id):
        return False
    _invoke(graph, services, invoice_id, {"invoice_id": str(invoice_id), "start": "review"})
    return True


def apply_decision(services: Services, invoice_id: uuid.UUID, decision: Decision) -> None:
    """Resume the invoice's thread with a reviewer's decision; decide writes the outcome.

    The caller holds the invoice lock and has checked the rules. If this raises, the status
    is unchanged (decide writes in one transaction) and the call can be repeated.
    """
    with _open_graph(services.session_factory) as graph:
        _pause_for_review(graph, services, invoice_id)
        _invoke(graph, services, invoice_id, Command(resume=decision))


def delete_threads(
    session_factory: sessionmaker[Session], invoice_ids: Iterable[uuid.UUID]
) -> None:
    """Delete the invoices' threads with all their checkpoints."""
    with open_checkpointer(engine_of(session_factory)) as checkpointer:
        for invoice_id in invoice_ids:
            checkpointer.delete_thread(str(invoice_id))


# --- Entry points -------------------------------------------------------------------------------


def process_invoice(
    session_factory: sessionmaker[Session],
    storage: FileStorage,
    validator: KositValidator,
    extractor: PdfExtractor | None,
    invoice_id: uuid.UUID,
    *,
    wait: bool = True,
    vies: ViesClient | None = None,
) -> None:
    """Parse and check one `received` invoice; any error in the work ends in status `failed`.

    A plain PDF ends in `awaiting_extraction`; the worker then adds an extraction job (ADR-030).
    If the database itself fails, the invoice stays `processing` and the job's next attempt
    resets it first (`reset_interrupted`). With `wait=False` an invoice whose lock another
    session holds is skipped: the holder finishes it.
    """
    with invoice_lock(session_factory, invoice_id, wait=wait) as locked:
        if not locked:
            logger.info("Invoice %s is locked by another run; skipped", invoice_id)
            return
        with session_factory() as session:
            claimed = _claim(session, invoice_id, InvoiceStatus.RECEIVED)
        if claimed:
            services = Services(session_factory, storage, validator, extractor, vies)
            _run(services, invoice_id, "read")
        else:
            logger.info("Invoice %s is not waiting for processing; not read again", invoice_id)


def spent_today_usd(session: Session) -> Decimal:
    """LLM cost logged since midnight UTC, for every purpose and invoice."""
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    spent: Decimal = session.scalar(
        select(func.coalesce(func.sum(ModelCall.cost_usd), 0)).where(ModelCall.at >= midnight)
    )
    return spent


def _defer_for_budget(session: Session, invoice_id: uuid.UUID, spent: Decimal) -> None:
    """Keep the invoice waiting and say why; the audit log records each deferral."""
    deferred = session.execute(
        update(Invoice)
        .where(Invoice.id == invoice_id, Invoice.status == InvoiceStatus.AWAITING_EXTRACTION)
        .values(status_reason=BUDGET_REASON)
        .returning(Invoice.id)
    ).scalar_one_or_none()
    if deferred is None:
        session.rollback()
        return
    session.add(
        AuditEvent(
            actor=SYSTEM_ACTOR,
            action="invoice.extraction_deferred",
            entity_type="invoice",
            entity_id=str(invoice_id),
            reason=BUDGET_REASON,
            details={"spent_today_usd": str(spent)},
        )
    )
    session.commit()
    logger.warning("Daily LLM budget used up (%s USD); invoice %s waits", spent, invoice_id)


ExtractOutcome = Literal["extracted", "deferred", "skipped"]


def extract_invoice(
    session_factory: sessionmaker[Session],
    storage: FileStorage,
    extractor: PdfExtractor,
    invoice_id: uuid.UUID,
    *,
    wait: bool = True,
    vies: ViesClient | None = None,
) -> ExtractOutcome:
    """Extract and check an invoice in `awaiting_extraction`; any error ends in `failed`.

    With a daily budget, the invoice keeps waiting once today's logged cost has reached it
    (`deferred`: the worker tries again after midnight UTC). The check runs before the call, so
    parallel extractions can overshoot it by one invoice each. `skipped`: another session holds
    the invoice (with `wait=False`) or it is not waiting for extraction.
    """
    with invoice_lock(session_factory, invoice_id, wait=wait) as locked:
        if not locked:
            logger.info("Invoice %s is locked by another run; skipped", invoice_id)
            return "skipped"
        with session_factory() as session:
            budget = extractor.daily_budget_usd
            if budget is not None and (spent := spent_today_usd(session)) >= budget:
                _defer_for_budget(session, invoice_id, spent)
                return "deferred"
            if not _claim(session, invoice_id, InvoiceStatus.AWAITING_EXTRACTION):
                logger.info("Invoice %s is not waiting for extraction; skipped", invoice_id)
                return "skipped"
        _run(Services(session_factory, storage, None, extractor, vies), invoice_id, "extract")
    return "extracted"


# The statuses "run again" accepts besides `failed`, when the KoSIT check was skipped.
RERUN_STATUSES = frozenset({InvoiceStatus.READY, InvoiceStatus.BLOCKED})
RERUN_REFUSED = (
    "Only an invoice whose KoSIT check was skipped (ready or blocked), or a failed invoice, can "
    "be run again."
)


def rerun_refusal(session: Session, invoice: Invoice) -> str | None:
    """Why the invoice may not be run again, or None: it is `failed` (a parse or extraction
    failure, an internal error), or `ready` / `blocked` with a skipped KoSIT check."""
    if invoice.status is InvoiceStatus.FAILED:
        return None
    if invoice.status in RERUN_STATUSES:
        skipped = session.scalar(
            select(Check.id).where(
                Check.invoice_id == invoice.id,
                Check.type == "kosit",
                Check.status == CheckStatus.SKIPPED,
            )
        )
        if skipped is not None or _confirmed_since_checks(session, invoice.id):
            return None
    return RERUN_REFUSED


def _confirmed_since_checks(session: Session, invoice_id: uuid.UUID) -> bool:
    """The IBAN check still fails although a bank change request of the invoice is confirmed."""
    failed = IBAN_CHECK_TYPE in failed_checks(session, invoice_id)
    return failed and (
        session.scalar(
            select(BankChangeRequest.id).where(
                BankChangeRequest.invoice_id == invoice_id,
                BankChangeRequest.status == BankChangeStatus.CONFIRMED,
            )
        )
        is not None
    )


def rerun_invoice(services: Services, invoice_id: uuid.UUID, decision: Decision) -> None:
    """Run an invoice again (a `rerun` decision the worker makes for an approver's request):
    under the invoice lock, decide clears the results and the graph reads and checks again.

    Raises RerunRefused (nothing written) when the invoice is no longer eligible, StaleDecision
    when its status changed since the request.
    """
    with invoice_lock(services.session_factory, invoice_id):
        apply_decision(services, invoice_id, decision)


def _waiting(session: Session, statuses: Iterable[InvoiceStatus]) -> list[uuid.UUID]:
    return list(
        session.scalars(
            select(Invoice.id)
            .where(Invoice.status.in_(list(statuses)))
            .order_by(Invoice.created_at, Invoice.id)
        ).all()
    )


def _pause_all_for_review(services: Services, invoice_ids: list[uuid.UUID]) -> int:
    """Make sure every given invoice still in review has a thread paused at review. An
    invoice another session holds is skipped: a decision pauses its thread itself."""
    paused = 0
    with _open_graph(services.session_factory) as graph:
        for invoice_id in invoice_ids:
            with invoice_lock(services.session_factory, invoice_id, wait=False) as locked:
                # A decision may have come in since the list was read.
                if locked and _status(services.session_factory, invoice_id) in IN_REVIEW:
                    paused += _pause_for_review(graph, services, invoice_id)
    return paused


def reset_interrupted(
    session_factory: sessionmaker[Session], invoice_ids: Iterable[uuid.UUID] | None = None
) -> int:
    """Reset `processing` invoices nobody works on to `received`; returns how many. All of them,
    or only the given ones (the next attempt of a processing job).

    A run holds the invoice's lock from its claim to its end, so a `processing` invoice whose
    lock is free was left behind by a stopped process or a failed database write. One whose lock
    is held is being worked on, maybe by another worker, and is left alone.
    """
    query = select(Invoice.id).where(Invoice.status == InvoiceStatus.PROCESSING)
    if invoice_ids is not None:
        query = query.where(Invoice.id.in_(list(invoice_ids)))
    with session_factory() as session:
        stuck = session.scalars(query).all()
    reset = 0
    for invoice_id in stuck:
        with session_factory() as session:
            if not try_lock_invoice(session, invoice_id):
                logger.info("Invoice %s is being processed elsewhere; not reset", invoice_id)
                continue
            changed = session.execute(
                update(Invoice)
                .where(Invoice.id == invoice_id, Invoice.status == InvoiceStatus.PROCESSING)
                .values(status=InvoiceStatus.RECEIVED, status_reason=RESTART_REASON)
                .returning(Invoice.id)
            ).scalar_one_or_none()
            if changed is not None:
                session.add(
                    _status_event(
                        invoice_id,
                        InvoiceStatus.PROCESSING,
                        InvoiceStatus.RECEIVED,
                        RESTART_REASON,
                    )
                )
                reset += 1
            # Also releases the lock.
            session.commit()
    return reset


def recover_unfinished(services: Services, max_attempts: int) -> None:
    """On worker startup: reset invoices a stopped process left in `processing`, pause every
    invoice in review whose thread is not paused at review, then add a processing job for every
    `received` invoice and, with an extractor, an extraction job for every `awaiting_extraction`
    one. An invoice that already has an open job of that kind keeps it (ADR-030).

    Safe with several workers starting at once (R4-2): every step only tries each invoice's lock
    and skips the invoices another worker holds, and a job is added once.
    """
    session_factory = services.session_factory
    if reset := reset_interrupted(session_factory):
        logger.info("Reset %d invoice(s) interrupted by a stopped process", reset)
    with session_factory() as session:
        in_review = _waiting(session, IN_REVIEW)
    if in_review and (paused := _pause_all_for_review(services, in_review)):
        logger.info("Paused %d invoice(s) for review that had no paused thread", paused)
    with session_factory() as session:
        pending = _waiting(session, [InvoiceStatus.RECEIVED])
        awaiting = (
            []
            if services.extractor is None
            else _waiting(session, [InvoiceStatus.AWAITING_EXTRACTION])
        )
        jobs = [(JobKind.PROCESS, invoice_id) for invoice_id in pending]
        jobs += [(JobKind.EXTRACT, invoice_id) for invoice_id in awaiting]
        added = sum(enqueue(session, kind, max_attempts, invoice_id=i) for kind, i in jobs)
        session.commit()
    if added:
        logger.info("Queued %d job(s) for unfinished invoices after startup", added)
