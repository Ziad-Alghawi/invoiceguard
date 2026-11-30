"""Invoice upload, list, detail and the original file. An upload adds its processing job in the
same transaction (ADR-030); a worker runs it. Every endpoint needs a logged-in user (ADR-011).
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, BinaryIO, Literal, cast
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, ConfigDict, computed_field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from invoiceguard_api.archive import archive_file, archive_zip, records_for
from invoiceguard_api.auth import CurrentUser, current_user
from invoiceguard_api.bank_changes import (
    BankChangeOut,
    invoice_requests,
    open_request_invoices,
)
from invoiceguard_api.db import DbSession
from invoiceguard_api.filetype import safe_filename, source_type_for
from invoiceguard_api.jobs import enqueue
from invoiceguard_api.locations import FieldToLocate, UnreadablePdf, locate_fields, read_text_layer
from invoiceguard_api.models import (
    ArchiveKind,
    ArchiveSource,
    AuditEvent,
    Check,
    CheckStatus,
    FieldSource,
    Invoice,
    InvoiceField,
    InvoiceStatus,
    JobKind,
    MailMessage,
    MailType,
    ModelCall,
    SourceType,
)
from invoiceguard_api.parsing import NoEmbeddedXml, ParseError, invoice_xml
from invoiceguard_api.parsing.fields import DOCUMENT_TERMS, LINE_TERMS
from invoiceguard_api.processing import rerun_refusal
from invoiceguard_api.settings import Settings
from invoiceguard_api.status_reasons import ReasonCode, reason_code
from invoiceguard_api.storage import FileStorage
from invoiceguard_api.visualization import Language, VisualizationUnavailable, make_static

router = APIRouter(prefix="/invoices", tags=["invoices"], dependencies=[Depends(current_user)])

CHUNK_BYTES = 64 * 1024
# The field name for each EN 16931 term code, for example BT-84 -> payee_iban.
TERM_NAMES = {code: name for name, code in (DOCUMENT_TERMS | LINE_TERMS).items()}
MEDIA_TYPES = {SourceType.XML: "application/xml", SourceType.PDF: "application/pdf"}
RECEIVED_ACTION = "invoice.received"
NO_EMBEDDED_XML_MESSAGE = (
    "This PDF has no embedded e-invoice XML. The demo accepts XRechnung XML and ZUGFeRD / "
    "Factur-X PDFs with embedded XML only; plain PDFs need LLM extraction, which is off here."
)


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: InvoiceStatus
    status_reason: str | None
    source_type: SourceType
    original_filename: str
    sha256: str
    size_bytes: int
    created_at: datetime

    # The reason's code when processing wrote it, so the web can show it in the user's language
    # (ADR-027); null for other text, such as a user's reason or a parser error.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_reason_code(self) -> ReasonCode | None:
        return reason_code(self.status_reason)[0]

    # The failed check types of a `failed_checks` reason, else [].
    @computed_field  # type: ignore[prop-decorator]
    @property
    def status_reason_checks(self) -> list[str]:
        return reason_code(self.status_reason)[1]


class QueueItemOut(InvoiceOut):
    """An invoice in the queue, with the terms a reviewer sorts and picks by (P1)."""

    # BT-27, BT-112, BT-5, BT-9 and BT-3 as stored; null until read, or when the invoice has none.
    supplier: str | None
    gross_total: Decimal | None
    currency: str | None
    due_date: date | None
    # "381" is a credit note (ADR-034).
    type_code: str | None
    # A bank change request of it waits for a decision (ADR-035).
    bank_change_open: bool


QueueSort = Literal["received", "due_date", "-due_date"]


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    type: str
    status: CheckStatus
    message: str
    evidence: dict[str, Any]
    created_at: datetime


class FieldOut(BaseModel):
    code: str
    # The term's name, for example payee_iban for BT-84.
    name: str
    # Null for document-level terms; the 1-based line number for line terms.
    line_no: int | None
    value: str
    source: FieldSource
    # Null for values read from XML; 0..1 for LLM extraction.
    confidence: Decimal | None
    # An LLM confidence below the threshold: the reviewer must compare the value with the PDF.
    low_confidence: bool
    # LLM extraction only: where the value is printed, {"page": 1, "snippet": "..."}.
    evidence: dict[str, Any] | None


class InvoiceMailOut(BaseModel):
    """The mail an invoice came with (ADR-031); its sender fields are untrusted text."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    from_address: str | None
    from_name: str | None
    subject: str | None
    received_at: datetime
    mail_type: MailType | None
    # The receiving server's SPF, DKIM and DMARC verdicts; null without its header.
    authentication: dict[str, Any] | None


class InvoiceDetailOut(InvoiceOut):
    # Document terms first (by code), then the lines in order.
    fields: list[FieldOut]
    # Worst first: failed, warning, skipped, passed.
    checks: list[CheckOut]
    # Download path of the uploaded file, relative to the API root.
    file_url: str
    # LLM calls made for this invoice and their total cost in US dollars (ADR-004). A call
    # without a known price adds nothing here; it fails the invoice instead.
    llm_calls: int
    llm_cost_usd: Decimal
    # The mail the invoice came with; null for an upload.
    mail: InvoiceMailOut | None
    # An approver may run it again (ADR-030): its KoSIT check was skipped, or it failed.
    can_rerun: bool
    # Download path of the archive record (ADR-032), relative to the API root.
    archive_url: str
    # New bank accounts the invoice asked for (ADR-035), oldest first.
    bank_changes: list[BankChangeOut]


# The order a reviewer reads check results in.
SEVERITY_ORDER = (CheckStatus.FAILED, CheckStatus.WARNING, CheckStatus.SKIPPED, CheckStatus.PASSED)


class BoxOut(BaseModel):
    # 1-based page number; the box in fractions of the page, origin at the top left.
    page: int
    x0: float
    y0: float
    x1: float
    y1: float


class FieldLocationOut(BaseModel):
    code: str
    line_no: int | None
    located: bool
    # "text": the value found in the text layer; "evidence": an LLM field found through its
    # stored page and printed text. Null when not located.
    method: Literal["text", "evidence"] | None
    # One box per printed line of the value; empty when not located.
    boxes: list[BoxOut]


class LocationsOut(BaseModel):
    # False for an XML invoice: there is no PDF to point into, and `fields` is empty.
    pdf: bool
    # Same order as the fields of GET /invoices/{id}.
    fields: list[FieldLocationOut]


class ErrorOut(BaseModel):
    detail: str


class DuplicateDetail(BaseModel):
    message: str
    invoice_id: uuid.UUID


class DuplicateOut(BaseModel):
    detail: DuplicateDetail


def _read_limited(file: BinaryIO, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while chunk := file.read(CHUNK_BYTES):
        size += len(chunk)
        if size > max_bytes:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, too_large_message(max_bytes))
        chunks.append(chunk)
    return b"".join(chunks)


def too_large_message(max_bytes: int) -> str:
    return f"File is larger than {max_bytes} bytes."


UNSUPPORTED_MESSAGE = "Upload an XML or PDF invoice; the file extension must match its content."


def add_received(
    session: Session,
    storage: FileStorage,
    filename: str,
    source_type: SourceType,
    content: bytes,
    *,
    actor: str,
    user_id: uuid.UUID | None = None,
    mail_id: uuid.UUID | None = None,
) -> Invoice:
    """Store the file and add the invoice in status `received` with its audit event; the
    caller commits, after adding its processing job (or processing it itself, the demo reset)."""
    sha256 = hashlib.sha256(content).hexdigest()
    invoice = Invoice(
        id=uuid.uuid4(),
        status=InvoiceStatus.RECEIVED,
        source_type=source_type,
        original_filename=filename,
        sha256=sha256,
        size_bytes=len(content),
        storage_path=storage.save(sha256, source_type.value, content),
        mail_id=mail_id,
    )
    details: dict[str, Any] = {
        "filename": filename,
        "sha256": sha256,
        "size_bytes": len(content),
        "source_type": source_type.value,
        "source": "upload" if mail_id is None else "mail",
    }
    if mail_id is not None:
        details["mail_id"] = str(mail_id)
    session.add(invoice)
    session.add(
        AuditEvent(
            actor=actor,
            user_id=user_id,
            action=RECEIVED_ACTION,
            entity_type="invoice",
            entity_id=str(invoice.id),
            details=details,
        )
    )
    return invoice


RefusalReason = Literal["too_large", "unsupported", "needs_xml"]


class FileRefused(Exception):
    """The file cannot become an invoice: too large, not an XML/PDF invoice, or (demo mode) a
    PDF without e-invoice XML. Nothing was written."""

    def __init__(self, reason: RefusalReason, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class Received:
    # The new invoice; None when the same file is already one.
    invoice: Invoice | None
    duplicate_of: uuid.UUID | None = None


def _find_by_sha256(session: Session, sha256: str) -> uuid.UUID | None:
    return session.scalar(select(Invoice.id).where(Invoice.sha256 == sha256))


def _has_embedded_xml(content: bytes) -> bool:
    """On the demo a PDF must carry e-invoice XML (ZUGFeRD / Factur-X); a plain PDF would need
    LLM extraction, which the demo does not run on visitors' files (ADR-014). A file that is not
    readable as a PDF passes: processing ends it in `failed` with the reason."""
    try:
        invoice_xml(content, SourceType.PDF)
    except NoEmbeddedXml:
        return False
    except ParseError:
        return True
    return True


def receive_file(
    session: Session,
    storage: FileStorage,
    settings: Settings,
    filename: str,
    content: bytes,
    *,
    actor: str,
    user_id: uuid.UUID | None = None,
    mail_id: uuid.UUID | None = None,
    received_at: datetime | None = None,
) -> Received:
    """The one way a file becomes an invoice, for uploads and mail attachments (ADR-031): the
    same size limit, type check, demo rule and SHA-256 duplicate check, then the invoice, its
    archive record (ADR-032) and its processing job in the caller's transaction. Flushes, so a
    parallel insert of the same file raises IntegrityError here or at the caller's commit.
    Raises FileRefused."""
    if len(content) > settings.max_upload_bytes:
        raise FileRefused("too_large", too_large_message(settings.max_upload_bytes))
    filename = safe_filename(filename)
    source_type = source_type_for(filename, content)
    if source_type is None:
        raise FileRefused("unsupported", UNSUPPORTED_MESSAGE)
    if settings.demo_mode and source_type is SourceType.PDF and not _has_embedded_xml(content):
        raise FileRefused("needs_xml", NO_EMBEDDED_XML_MESSAGE)
    existing = _find_by_sha256(session, hashlib.sha256(content).hexdigest())
    if existing is not None:
        return Received(None, existing)
    invoice = add_received(
        session,
        storage,
        filename,
        source_type,
        content,
        actor=actor,
        user_id=user_id,
        mail_id=mail_id,
    )
    archive_file(
        session,
        ArchiveKind.ORIGINAL,
        ArchiveSource.UPLOAD if mail_id is None else ArchiveSource.MAIL,
        filename,
        MEDIA_TYPES[source_type],
        content,
        received_at or datetime.now(UTC),
        invoice_id=invoice.id,
        mail_id=mail_id,
    )
    enqueue(session, JobKind.PROCESS, settings.job_max_attempts, invoice_id=invoice.id)
    session.flush()
    return Received(invoice)


def _duplicate(invoice_id: uuid.UUID) -> HTTPException:
    detail = DuplicateDetail(message="This file was already uploaded.", invoice_id=invoice_id)
    return HTTPException(status.HTTP_409_CONFLICT, detail.model_dump(mode="json"))


def _check_upload_rate(session: Session, user_id: uuid.UUID, max_per_hour: int | None) -> None:
    """Refuse the upload once the user has uploaded `max_per_hour` files in the last hour.

    Counted from the audit log, so parallel uploads can pass the limit by a few files.
    """
    if max_per_hour is None:
        return
    since = datetime.now(UTC) - timedelta(hours=1)
    uploads = session.scalar(
        select(func.count(AuditEvent.id)).where(
            AuditEvent.user_id == user_id,
            AuditEvent.action == RECEIVED_ACTION,
            AuditEvent.at >= since,
        )
    )
    if uploads is not None and uploads >= max_per_hour:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Upload limit reached: {max_per_hour} files per hour. Try again later.",
        )


REFUSAL_STATUS: dict[RefusalReason, int] = {
    "too_large": status.HTTP_413_CONTENT_TOO_LARGE,
    "unsupported": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "needs_xml": status.HTTP_422_UNPROCESSABLE_CONTENT,
}


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_409_CONFLICT: {"model": DuplicateOut, "description": "Same file uploaded"},
        status.HTTP_413_CONTENT_TOO_LARGE: {"model": ErrorOut, "description": "File too large"},
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {"model": ErrorOut, "description": "Not XML/PDF"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorOut,
            "description": "Demo mode: a PDF without embedded e-invoice XML",
        },
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "model": ErrorOut,
            "description": "Upload limit per hour reached",
        },
    },
)
def upload_invoice(
    file: UploadFile,
    session: DbSession,
    user: CurrentUser,
    request: Request,
    response: Response,
) -> InvoiceOut:
    """Store an XRechnung/ZUGFeRD XML or PDF file with status `received` and process it later.

    Poll `GET /invoices/{id}` (the Location header) until the status is no longer `received` or
    `processing`. In demo mode a PDF without embedded e-invoice XML is refused (422).
    """
    settings = request.app.state.settings
    _check_upload_rate(session, user.id, settings.upload_max_per_hour)
    content = _read_limited(file.file, settings.max_upload_bytes)
    storage: FileStorage = request.app.state.storage
    try:
        received = receive_file(
            session,
            storage,
            settings,
            file.filename or "",
            content,
            actor=user.email,
            user_id=user.id,
        )
        session.commit()
    except FileRefused as refused:
        raise HTTPException(REFUSAL_STATUS[refused.reason], str(refused)) from None
    except IntegrityError:
        # A parallel upload of the same file won the race to the unique sha256 index.
        session.rollback()
        sha256 = hashlib.sha256(content).hexdigest()
        if (existing_id := _find_by_sha256(session, sha256)) is None:
            raise
        raise _duplicate(existing_id) from None
    if received.invoice is None:
        raise _duplicate(cast(uuid.UUID, received.duplicate_of))
    invoice = received.invoice
    session.refresh(invoice)
    response.headers["Location"] = str(request.url_for("get_invoice", invoice_id=invoice.id))
    return InvoiceOut.model_validate(invoice)


def _document_term(code: str) -> Any:
    """A document term's stored value for each listed invoice (a correlated subquery)."""
    return (
        select(InvoiceField.value)
        .where(
            InvoiceField.invoice_id == Invoice.id,
            InvoiceField.code == code,
            InvoiceField.line_no.is_(None),
        )
        .correlate(Invoice)
        .scalar_subquery()
    )


def _decimal(value: str | None) -> Decimal | None:
    try:
        return None if value is None else Decimal(value)
    except ArithmeticError:
        return None


def _date(value: str | None) -> date | None:
    try:
        return None if value is None else date.fromisoformat(value)
    except ValueError:
        return None


@router.get("")
def list_invoices(
    session: DbSession,
    response: Response,
    status_filter: Annotated[list[InvoiceStatus] | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    sort: QueueSort = "received",
) -> list[QueueItemOut]:
    """Invoices with supplier, gross amount, currency and due date. Repeat `status` to filter on
    several statuses.

    `sort`: `received` newest first (default), `due_date` soonest due first, `-due_date` latest
    first; invoices without a due date come last either way. The `X-Total-Count` header holds
    the number of matching invoices, for paging.
    """
    supplier, gross, currency, due, type_code = (
        _document_term(code).label(name)
        for code, name in (
            ("BT-27", "supplier"),
            ("BT-112", "gross_total"),
            ("BT-5", "currency"),
            ("BT-9", "due_date"),
            ("BT-3", "type_code"),
        )
    )
    query = select(Invoice)
    if status_filter:
        query = query.where(Invoice.status.in_(status_filter))
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    response.headers["X-Total-Count"] = str(total)
    # BT-9 is stored as an ISO date (YYYY-MM-DD), so text order is date order.
    order = {
        "received": [Invoice.created_at.desc()],
        "due_date": [due.asc().nulls_last(), Invoice.created_at.desc()],
        "-due_date": [due.desc().nulls_last(), Invoice.created_at.desc()],
    }[sort]
    rows = session.execute(
        query.add_columns(supplier, gross, currency, due, type_code)
        .order_by(*order, Invoice.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    waiting = open_request_invoices(session, [row[0].id for row in rows])
    return [
        QueueItemOut.model_validate(
            {
                **InvoiceOut.model_validate(invoice).model_dump(),
                "supplier": supplier_name,
                "gross_total": _decimal(gross_total),
                "currency": currency_code,
                "due_date": _date(due_date),
                "type_code": type_code_value,
                "bank_change_open": invoice.id in waiting,
            }
        )
        for invoice, supplier_name, gross_total, currency_code, due_date, type_code_value in rows
    ]


def get_invoice_or_404(session: Session, invoice_id: uuid.UUID) -> Invoice:
    invoice = session.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found.")
    return invoice


def _field_out(field: InvoiceField, threshold: Decimal) -> FieldOut:
    return FieldOut(
        code=field.code,
        name=TERM_NAMES.get(field.code, field.code),
        line_no=field.line_no,
        value=field.value,
        source=field.source,
        confidence=field.confidence,
        low_confidence=field.confidence is not None and field.confidence < threshold,
        evidence=field.evidence,
    )


@router.get(
    "/{invoice_id}",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"}},
)
def get_invoice(invoice_id: uuid.UUID, session: DbSession, request: Request) -> InvoiceDetailOut:
    """The invoice with its fields and check results (empty until processing has run)."""
    invoice = get_invoice_or_404(session, invoice_id)
    threshold = request.app.state.settings.extraction_confidence_threshold
    fields = _fields(session, invoice_id)
    checks = session.scalars(select(Check).where(Check.invoice_id == invoice_id)).all()
    ordered = sorted(checks, key=lambda check: (SEVERITY_ORDER.index(check.status), check.type))
    calls, cost = session.execute(
        select(func.count(ModelCall.id), func.coalesce(func.sum(ModelCall.cost_usd), 0)).where(
            ModelCall.invoice_id == invoice_id
        )
    ).one()
    return InvoiceDetailOut.model_validate(
        {
            **InvoiceOut.model_validate(invoice).model_dump(),
            "fields": [_field_out(field, threshold) for field in fields],
            "checks": [CheckOut.model_validate(check) for check in ordered],
            "file_url": request.app.url_path_for("get_invoice_file", invoice_id=invoice_id),
            "llm_calls": calls,
            "llm_cost_usd": cost,
            "mail": None
            if invoice.mail_id is None
            else InvoiceMailOut.model_validate(session.get(MailMessage, invoice.mail_id)),
            "can_rerun": rerun_refusal(session, invoice) is None,
            "archive_url": request.app.url_path_for("get_invoice_archive", invoice_id=invoice_id),
            "bank_changes": invoice_requests(session, invoice_id),
        }
    )


def _fields(session: Session, invoice_id: uuid.UUID) -> list[InvoiceField]:
    return list(
        session.scalars(
            select(InvoiceField)
            .where(InvoiceField.invoice_id == invoice_id)
            .order_by(InvoiceField.line_no.asc().nulls_first(), InvoiceField.code)
        )
    )


@router.get(
    "/{invoice_id}/locations",
    responses={status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"}},
)
def get_invoice_locations(
    invoice_id: uuid.UUID, session: DbSession, request: Request
) -> LocationsOut:
    """Where each field value is printed in the PDF (click-to-highlight, ADR-029).

    Found by code in the PDF's text layer; no model is called. A PDF without a text layer, or one
    pdfminer cannot read, gives every field as not located.
    """
    invoice = get_invoice_or_404(session, invoice_id)
    if invoice.source_type is not SourceType.PDF:
        return LocationsOut(pdf=False, fields=[])
    fields = _fields(session, invoice_id)
    storage: FileStorage = request.app.state.storage
    try:
        pages = read_text_layer(storage.read(invoice.storage_path))
    except UnreadablePdf:
        pages = []
    located = locate_fields(
        [FieldToLocate(f.code, f.line_no, f.value, f.evidence) for f in fields], pages
    )
    return LocationsOut(
        pdf=True,
        fields=[
            FieldLocationOut(
                code=location.code,
                line_no=location.line_no,
                located=location.located,
                method=location.method,
                boxes=[BoxOut(**vars(box)) for box in location.boxes],
            )
            for location in located
        ],
    )


# The view is shown in a sandboxed iframe of the web app; this CSP makes it static wherever it
# is opened: no scripts, no requests, no forms, inline styles and data: images only.
NO_XML_MESSAGE = "This invoice has no e-invoice XML."
VIEW_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; "
    "frame-ancestors 'self'; sandbox"
)


@router.get(
    "/{invoice_id}/view",
    response_class=Response,
    responses={
        status.HTTP_200_OK: {"content": {"text/html": {}}},
        status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice or no XML"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorOut,
            "description": "The visualization is not configured or not reachable",
        },
    },
)
def get_invoice_view(
    invoice_id: uuid.UUID,
    session: DbSession,
    request: Request,
    lang: Language = "de",
    highlight: Annotated[str | None, Query(pattern=r"^BT-\d{1,3}$")] = None,
    line: Annotated[int | None, Query(ge=1)] = None,
) -> Response:
    """The invoice's e-invoice XML as the official KoSIT visualization (ADR-029), static HTML.

    For XML invoices and PDFs with embedded XML (ZUGFeRD). `highlight` marks a business term
    (`BT-84`), `line` picks the invoice line of a line term; the marked value has the anchor
    `#highlight`.
    """
    invoice = get_invoice_or_404(session, invoice_id)
    storage: FileStorage = request.app.state.storage
    try:
        xml = invoice_xml(storage.read(invoice.storage_path), invoice.source_type)
    except (NoEmbeddedXml, ParseError) as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_XML_MESSAGE) from error
    try:
        page = request.app.state.visualizer.render(invoice.sha256, xml, lang)
    except VisualizationUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(error)) from error
    return Response(
        make_static(page, highlight, line),
        media_type="text/html",
        headers={
            "Content-Security-Policy": VIEW_CSP,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


def attachment(filename: str) -> str:
    """Content-Disposition for a download: an ASCII fallback and the UTF-8 name (RFC 6266)."""
    fallback = "".join(
        char if char.isascii() and char.isprintable() and char not in '"\\' else "_"
        for char in filename
    )
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


@router.get(
    "/{invoice_id}/file",
    response_class=Response,
    responses={
        status.HTTP_200_OK: {"content": {"application/xml": {}, "application/pdf": {}}},
        status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"},
    },
)
def get_invoice_file(invoice_id: uuid.UUID, session: DbSession, request: Request) -> Response:
    """The uploaded file as it was received, as a download (never shown inline)."""
    invoice = get_invoice_or_404(session, invoice_id)
    storage: FileStorage = request.app.state.storage
    return Response(
        storage.read(invoice.storage_path),
        media_type=MEDIA_TYPES[invoice.source_type],
        headers={
            "Content-Disposition": attachment(invoice.original_filename),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/{invoice_id}/archive",
    response_class=Response,
    responses={
        status.HTTP_200_OK: {"content": {"application/zip": {}}},
        status.HTTP_404_NOT_FOUND: {"model": ErrorOut, "description": "Unknown invoice"},
    },
)
def get_invoice_archive(invoice_id: uuid.UUID, session: DbSession) -> Response:
    """The invoice's archive record as a ZIP (ADR-032): the file as received, the mail it came
    with, every validation report, and `record.json` with each file's SHA-256, receipt time,
    source and retention date (§147 AO)."""
    invoice = get_invoice_or_404(session, invoice_id)
    content = archive_zip(invoice.id, records_for(session, invoice.id))
    return Response(
        content,
        media_type="application/zip",
        headers={
            "Content-Disposition": attachment(f"archive-{invoice.id}.zip"),
            "X-Content-Type-Options": "nosniff",
        },
    )
