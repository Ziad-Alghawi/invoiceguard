"""Reset the public demo (ADR-014): delete every invoice, export, stored file and graph thread,
restore the master data and the booking history with its packaged vectors (ADR-020), sync the
rulebook (R3-4b), and process the sample invoices again, so each visitor finds the same queue.

Deletes data, so it runs only with INVOICEGUARD_DEMO_MODE=true, and only as the database owner
(ADR-022): on the demo a Kubernetes CronJob runs it as the owner every night (docs/deploy.md),
locally `make demo-reset` runs it in a one-off `migrate` container; it refuses to run as the api's
restricted role. The audit log is append-only and is kept; the reset itself is an
audit event. LLM costs stay in `model_calls` (the invoice link is
set to null), so a reset does not refill the daily budget.

Run with `make demo-reset` locally, or `uv run invoiceguard-demo-reset` with the owner's database
URL.
"""

import logging
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from importlib.resources import files
from pathlib import Path
from string import Template

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api.archive import archive_file
from invoiceguard_api.booking.history import import_packaged
from invoiceguard_api.checks import KositValidator
from invoiceguard_api.db import make_engine, make_session_factory
from invoiceguard_api.db_roles import APP_ROLE
from invoiceguard_api.extraction import PdfExtractor
from invoiceguard_api.filetype import source_type_for
from invoiceguard_api.invoices import MEDIA_TYPES, add_received
from invoiceguard_api.logging import configure_logging
from invoiceguard_api.models import (
    ApprovalRule,
    ArchiveKind,
    ArchiveRecord,
    ArchiveSource,
    AuditEvent,
    DatevExport,
    Deputy,
    Invoice,
    MailMessage,
    PaymentList,
    SupplierBankAccount,
    SupplierRule,
)
from invoiceguard_api.payments import today
from invoiceguard_api.processing import delete_threads, process_invoice
from invoiceguard_api.rulebook import chunks as rulebook_chunks
from invoiceguard_api.rulebook import index as rulebook_index
from invoiceguard_api.seed import seed_demo_data
from invoiceguard_api.services import make_extractor
from invoiceguard_api.settings import get_settings
from invoiceguard_api.storage import FileStorage

logger = logging.getLogger(__name__)

DEMO_ACTOR = "demo-reset"
SAMPLES = files("invoiceguard_api") / "demo_invoices"
# A sample whose dates are set at each reset, so its Skonto is about to end. Not one of the
# fixed samples: the evals and their recordings use those.
SKONTO_SAMPLE = "07_it_service_skonto.xml"
# Issued this long ago, with 10 days of Skonto: 3 days are left, within the reminder's window.
SKONTO_ISSUED_DAYS_AGO = 7


def sample_invoices() -> list[tuple[str, bytes]]:
    """The demo sample files (name, content), in the order they are loaded."""
    samples = [entry for entry in SAMPLES.iterdir() if entry.name.endswith((".xml", ".pdf"))]
    return [(entry.name, entry.read_bytes()) for entry in sorted(samples, key=lambda e: e.name)]


def recurring_samples() -> list[tuple[str, bytes]]:
    """Earlier months of the IT support (name, content): with the Skonto sample, three invoices
    of one recurring item, enough to try a learned supplier rule (ADR-039). Not part of
    `sample_invoices`, which the evals and their recordings use."""
    found = sorted((SAMPLES / "recurring").iterdir(), key=lambda entry: entry.name)
    return [(entry.name, entry.read_bytes()) for entry in found]


def skonto_sample(day: date) -> tuple[str, bytes]:
    """The Skonto sample (name, content) as of `day`."""
    issued = day - timedelta(days=SKONTO_ISSUED_DAYS_AGO)
    template = Template((SAMPLES / f"{SKONTO_SAMPLE}.template").read_text(encoding="utf-8"))
    content = template.substitute(
        issue_date=issued.isoformat(),
        delivery_date=(issued - timedelta(days=2)).isoformat(),
        due_date=(issued + timedelta(days=30)).isoformat(),
    )
    return SKONTO_SAMPLE, content.encode("utf-8")


def _clear(
    session_factory: sessionmaker[Session],
    session: Session,
    storage: FileStorage,
    embedding_model: str,
    rulebook_dir: Path | None,
) -> tuple[int, int]:
    """Delete invoices (fields, checks, bookings and jobs cascade), exports and mails (their
    attachments cascade), then their files and threads; restore the master data and the booking
    history."""
    rows = session.execute(select(Invoice.id, Invoice.storage_path)).all()
    mail_paths = list(session.scalars(select(MailMessage.storage_path)))
    paths = [row.storage_path for row in rows]
    exports = session.scalar(select(func.count(DatevExport.id))) or 0
    # Invoices first: they point at the export and the payment list that contain them.
    session.execute(delete(Invoice))
    session.execute(delete(DatevExport))
    session.execute(delete(PaymentList))
    session.execute(delete(MailMessage))
    # The demo is not a real archive (ADR-032): only the owner role, which runs the reset, may
    # empty the append-only table; TRUNCATE fires no row trigger.
    archived = session.scalar(select(func.count(ArchiveRecord.id))) or 0
    session.execute(text("TRUNCATE archive_records"))
    session.add(
        AuditEvent(
            actor=DEMO_ACTOR,
            action="demo.reset",
            entity_type="demo",
            entity_id="demo",
            details={
                "deleted_invoices": len(paths),
                "deleted_exports": exports,
                "deleted_mails": len(mail_paths),
                "deleted_archive_records": archived,
            },
        )
    )
    # Accounts confirmed through bank change requests go: the demo starts from its seed.
    session.execute(delete(SupplierBankAccount))
    # Rules a visitor added would lock the next one out of approving (ADR-037).
    session.execute(delete(ApprovalRule))
    session.execute(delete(Deputy))
    # A rule a visitor accepted would pre-fill the next one's lines (ADR-039).
    session.execute(delete(SupplierRule))
    seed_demo_data(session)
    import_packaged(session, embedding_model)
    session.commit()
    if rulebook_dir is not None:
        # No key on the demo: the packaged vectors only.
        rulebook_index.sync(session, rulebook_chunks.load(rulebook_dir), embedding_model, None)
    for path in [*paths, *(path for path in mail_paths if path is not None)]:
        storage.delete(path)
    delete_threads(session_factory, [row.id for row in rows])
    return len(paths), exports


def reset_demo(
    session_factory: sessionmaker[Session],
    storage: FileStorage,
    validator: KositValidator,
    extractor: PdfExtractor | None,
    embedding_model: str,
    rulebook_dir: Path | None = None,
) -> list[uuid.UUID]:
    """Empty the demo and load the samples; returns the new invoice IDs in loading order.

    The samples are processed here, one after another, not by the API's background tasks.
    """
    with session_factory() as session:
        invoices, exports = _clear(session_factory, session, storage, embedding_model, rulebook_dir)
        logger.info("Deleted %d invoices and %d DATEV exports", invoices, exports)
        ids = []
        samples = [*sample_invoices(), skonto_sample(today()), *recurring_samples()]
        for name, content in samples:
            source_type = source_type_for(name, content)
            if source_type is None:
                raise ValueError(f"Demo sample {name} is not an XML or PDF invoice")
            invoice = add_received(session, storage, name, source_type, content, actor=DEMO_ACTOR)
            archive_file(
                session,
                ArchiveKind.ORIGINAL,
                ArchiveSource.UPLOAD,
                name,
                MEDIA_TYPES[source_type],
                content,
                datetime.now(UTC),
                invoice_id=invoice.id,
            )
            session.commit()
            ids.append(invoice.id)
    for invoice_id in ids:
        process_invoice(session_factory, storage, validator, extractor, invoice_id)
    return ids


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    if not settings.demo_mode:
        sys.exit(
            "Refusing to reset: this deletes every invoice. Set INVOICEGUARD_DEMO_MODE=true on "
            "the demo server only."
        )
    engine = make_engine(str(settings.database_url))
    try:
        with engine.connect() as connection:
            if connection.execute(text("SELECT current_user")).scalar_one() == APP_ROLE:
                sys.exit(
                    f"Refusing to reset as {APP_ROLE}: owner tasks run as the database owner. "
                    "Use `make demo-reset` locally, the demo-reset CronJob on the demo."
                )
        ids = reset_demo(
            make_session_factory(engine),
            FileStorage(settings.storage_dir),
            KositValidator(
                None if settings.validator_url is None else str(settings.validator_url),
                settings.validator_timeout_seconds,
            ),
            make_extractor(settings, None),
            settings.embedding_model,
            settings.rulebook_dir,
        )
    finally:
        engine.dispose()
    logger.info("Demo reset: loaded %d sample invoices", len(ids))
