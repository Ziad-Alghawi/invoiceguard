"""The archive record (ADR-032): every received file, kept as it arrived, append-only.

Retention (§147 AO, checked 2026-11-28 on gesetze-im-internet.de): invoices are Buchungsbelege
(Abs. 1 Nr. 4), kept **eight years** (Abs. 3 Satz 1, since the Bürokratieentlastungsgesetz IV),
counted from the **end of the calendar year** in which the document came into being, here when
it was received (Abs. 4). §14b Abs. 1 UStG also asks eight years for invoices. Mails that carry
invoices are kept as long as the invoices (eight years; a Handelsbrief alone would be six).
`retain_until` is the earliest day a record may go. Abs. 3 Satz 5 (Ablaufhemmung) keeps it
longer while the record matters for taxes whose assessment period is still open, so nothing is
ever deleted automatically.

Records are written in the transaction that receives the file or stores the validation. A file
read again (run again, reopen) gets another validation report; earlier rows stay.
"""

import hashlib
import io
import json
import uuid
import zipfile
from dataclasses import asdict
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from invoiceguard_api.checks.model import Validation
from invoiceguard_api.models import ArchiveKind, ArchiveRecord, ArchiveSource

RETENTION_YEARS = 8
LEGAL_BASIS = "§147 Abs. 1 Nr. 4, Abs. 3 Satz 1 und Abs. 4 AO; §14b Abs. 1 UStG"


def retain_until(received_at: datetime) -> date:
    """The end of the eighth calendar year after the year of receipt (§147 Abs. 3, 4 AO)."""
    return date(received_at.astimezone(UTC).year + RETENTION_YEARS, 12, 31)


def archive_file(
    session: Session,
    kind: ArchiveKind,
    source: ArchiveSource,
    filename: str,
    media_type: str,
    content: bytes,
    received_at: datetime,
    *,
    invoice_id: uuid.UUID | None = None,
    mail_id: uuid.UUID | None = None,
    retain_from: datetime | None = None,
) -> ArchiveRecord:
    """Add one record in the caller's transaction; kept from `retain_from` (default: its
    receipt)."""
    record = ArchiveRecord(
        kind=kind,
        source=source,
        invoice_id=invoice_id,
        mail_id=mail_id,
        filename=filename[:255],
        media_type=media_type,
        sha256=hashlib.sha256(content).hexdigest(),
        size_bytes=len(content),
        content=content,
        received_at=received_at,
        retain_until=retain_until(retain_from or received_at),
    )
    session.add(record)
    return record


def report_content(validation: Validation) -> tuple[str, str, bytes]:
    """The validation report as a file: KoSIT's own XML report, or, without one (validator
    away, no XML to validate), what the validation said, as JSON."""
    if validation.report is not None:
        return "kosit-report.xml", "application/xml", validation.report.encode("utf-8")
    summary = {
        "outcome": validation.outcome,
        "scenario": validation.scenario,
        "reason": validation.reason,
        "messages": [asdict(message) for message in validation.messages],
    }
    content = json.dumps(summary, ensure_ascii=False, indent=1).encode("utf-8")
    return "validation.json", "application/json", content


def archive_validation(
    session: Session, invoice_id: uuid.UUID, mail_id: uuid.UUID | None, validation: Validation
) -> None:
    """Add the validation report of one processing run; the caller commits."""
    filename, media_type, content = report_content(validation)
    original = session.scalar(
        select(ArchiveRecord.received_at)
        .where(ArchiveRecord.invoice_id == invoice_id, ArchiveRecord.kind == ArchiveKind.ORIGINAL)
        .limit(1)
    )
    # A report is kept as long as the invoice it belongs to.
    archive_file(
        session,
        ArchiveKind.VALIDATION_REPORT,
        ArchiveSource.UPLOAD if mail_id is None else ArchiveSource.MAIL,
        filename,
        media_type,
        content,
        datetime.now(UTC),
        invoice_id=invoice_id,
        mail_id=mail_id,
        retain_from=original,
    )


def records_for(session: Session, invoice_id: uuid.UUID) -> list[ArchiveRecord]:
    """The invoice's records and the record of the mail it came with, oldest first."""
    mail_ids = select(ArchiveRecord.mail_id).where(
        ArchiveRecord.invoice_id == invoice_id, ArchiveRecord.mail_id.is_not(None)
    )
    mail = (ArchiveRecord.kind == ArchiveKind.MAIL) & ArchiveRecord.mail_id.in_(mail_ids)
    return list(
        session.scalars(
            select(ArchiveRecord)
            .where((ArchiveRecord.invoice_id == invoice_id) | mail)
            .order_by(ArchiveRecord.id)
        )
    )


def _entry_name(position: int, record: ArchiveRecord) -> str:
    folder = {
        ArchiveKind.ORIGINAL: "original",
        ArchiveKind.MAIL: "mail",
        ArchiveKind.VALIDATION_REPORT: "validation",
    }[record.kind]
    # The sender chose the file name: keep only safe characters, never a path.
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in record.filename) or "file"
    return f"{folder}/{position:02d}-{safe}"


def archive_zip(invoice_id: uuid.UUID, records: list[ArchiveRecord]) -> bytes:
    """A ZIP with every record's bytes and `record.json`: per file its SHA-256, receipt time,
    source and retention date, so a reader can check the bytes without this application."""
    index: list[dict[str, Any]] = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for position, record in enumerate(records, start=1):
            name = _entry_name(position, record)
            archive.writestr(name, record.content)
            index.append(
                {
                    "file": name,
                    "kind": record.kind.value,
                    "source": record.source.value,
                    "filename": record.filename,
                    "media_type": record.media_type,
                    "sha256": record.sha256,
                    "size_bytes": record.size_bytes,
                    "received_at": record.received_at.isoformat(),
                    "retain_until": record.retain_until.isoformat(),
                    "record_id": record.id,
                }
            )
        manifest = {
            "invoice_id": str(invoice_id),
            "legal_basis": LEGAL_BASIS,
            "records": index,
        }
        archive.writestr("record.json", json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    return buffer.getvalue()
