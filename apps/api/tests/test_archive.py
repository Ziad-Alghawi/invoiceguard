"""The archive record (ADR-032): every received file with its bytes, SHA-256, receipt time, source,
validation reports and retention date; append-only for everyone, read and insert for the api."""

import hashlib
import io
import json
import uuid
import zipfile
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session

from conftest import FIXTURES, FinishedInvoice, drain, wait_for_jobs
from invoiceguard_api.archive import archive_zip, records_for, retain_until
from invoiceguard_api.db_roles import APP_ROLE
from invoiceguard_api.inbox.ingest import ingest_mail
from invoiceguard_api.models import ArchiveKind, ArchiveRecord, ArchiveSource, Invoice, MailSource
from invoiceguard_api.services import AppServices
from test_inbox import mail

UBL = (FIXTURES / "ubl_xrechnung.xml").read_bytes()


@pytest.mark.parametrize(
    ("received", "kept_until"),
    [
        (datetime(2026, 11, 28, 21, 0, tzinfo=UTC), date(2034, 12, 31)),
        (datetime(2026, 1, 1, 0, 0, tzinfo=UTC), date(2034, 12, 31)),
        (datetime(2026, 12, 31, 23, 59, tzinfo=UTC), date(2034, 12, 31)),
    ],
)
def test_eight_years_from_the_end_of_the_year_of_receipt(
    received: datetime, kept_until: date
) -> None:
    """§147 Abs. 3 Satz 1 and Abs. 4 AO: Buchungsbelege eight years, counted from the end of the
    calendar year in which they came into being."""
    assert retain_until(received) == kept_until


def upload(client: TestClient, finished: FinishedInvoice) -> str:
    response = client.post("/invoices", files={"file": ("rechnung.xml", UBL, "application/xml")})
    assert response.status_code == 202, response.text
    invoice_id: str = finished(response.headers["location"])["id"]
    return invoice_id


def records(session: Session, invoice_id: str) -> list[ArchiveRecord]:
    session.expire_all()
    return records_for(session, uuid.UUID(invoice_id))


@pytest.mark.usefixtures("seeded")
def test_an_upload_is_archived_with_its_validation_report(
    client: TestClient, finished: FinishedInvoice, db_session: Session, engine: Engine
) -> None:
    invoice_id = upload(client, finished)
    wait_for_jobs(engine)

    original, report = records(db_session, invoice_id)
    assert (original.kind, original.source, original.filename) == (
        ArchiveKind.ORIGINAL,
        ArchiveSource.UPLOAD,
        "rechnung.xml",
    )
    assert original.content == UBL
    assert original.sha256 == hashlib.sha256(UBL).hexdigest()
    assert original.retain_until == date(original.received_at.year + 8, 12, 31)
    # Without a validator in the tests, the report is what the validation said, as JSON.
    assert (report.kind, report.media_type) == (ArchiveKind.VALIDATION_REPORT, "application/json")
    assert json.loads(report.content)["outcome"] == "unavailable"
    assert report.retain_until == original.retain_until


@pytest.mark.usefixtures("seeded")
def test_running_again_adds_a_report_and_overwrites_nothing(
    approver_client: TestClient,
    client: TestClient,
    finished: FinishedInvoice,
    db_session: Session,
    engine: Engine,
) -> None:
    invoice_id = upload(client, finished)
    wait_for_jobs(engine)
    before = [(r.id, r.sha256) for r in records(db_session, invoice_id)]

    assert approver_client.post(f"/invoices/{invoice_id}/rerun").status_code == 202
    wait_for_jobs(engine)

    after = records(db_session, invoice_id)
    assert [(r.id, r.sha256) for r in after[:2]] == before
    assert [r.kind for r in after] == [
        ArchiveKind.ORIGINAL,
        ArchiveKind.VALIDATION_REPORT,
        ArchiveKind.VALIDATION_REPORT,
    ]


@pytest.mark.usefixtures("seeded")
def test_a_mailed_invoice_is_archived_with_its_mail(
    app_services: AppServices, db_session: Session
) -> None:
    raw = mail(attachments=(("rechnung.xml", UBL, "application/xml"),))
    with app_services.session_factory() as session:
        ingested = ingest_mail(
            session,
            app_services.storage,
            app_services.settings,
            raw,
            MailSource.IMAP,
            sort_with_model=False,
        )
        session.commit()
    drain(app_services)
    invoice_id = db_session.scalars(
        select(Invoice.id).where(Invoice.mail_id == ingested.mail_id)
    ).one()

    found = records(db_session, str(invoice_id))

    assert [(r.kind, r.source) for r in found] == [
        (ArchiveKind.MAIL, ArchiveSource.MAIL),
        (ArchiveKind.ORIGINAL, ArchiveSource.MAIL),
        (ArchiveKind.VALIDATION_REPORT, ArchiveSource.MAIL),
    ]
    mail_record, original, _ = found
    assert mail_record.content == raw and mail_record.media_type == "message/rfc822"
    # The attachment's receipt time is the mail's.
    assert original.received_at == mail_record.received_at


@pytest.mark.usefixtures("seeded")
def test_the_archive_download_holds_the_bytes_and_their_record(
    client: TestClient, finished: FinishedInvoice, engine: Engine
) -> None:
    invoice_id = upload(client, finished)
    wait_for_jobs(engine)

    response = client.get(f"/invoices/{invoice_id}/archive")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert f"archive-{invoice_id}.zip" in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("record.json"))
        first = manifest["records"][0]
        assert archive.read(first["file"]) == UBL
    assert first["sha256"] == hashlib.sha256(UBL).hexdigest()
    assert (first["kind"], first["source"]) == ("original", "upload")
    assert manifest["legal_basis"].startswith("§147")
    assert client.get(f"/invoices/{uuid.uuid4()}/archive").status_code == 404


def test_entry_names_never_carry_a_path() -> None:
    record = ArchiveRecord(
        id=1,
        kind=ArchiveKind.ORIGINAL,
        source=ArchiveSource.MAIL,
        filename="../../etc/passwd",
        media_type="application/xml",
        sha256="0" * 64,
        size_bytes=1,
        content=b"x",
        received_at=datetime(2026, 11, 28, tzinfo=UTC),
        retain_until=date(2034, 12, 31),
    )

    with zipfile.ZipFile(io.BytesIO(archive_zip(uuid.uuid4(), [record]))) as archive:
        assert archive.namelist() == ["original/01-.._.._etc_passwd", "record.json"]


# --- Never overwritten --------------------------------------------------------------------------


@pytest.fixture
def one_record(engine: Engine) -> int:
    with Session(engine) as session:
        record = ArchiveRecord(
            kind=ArchiveKind.ORIGINAL,
            source=ArchiveSource.UPLOAD,
            filename="r.xml",
            media_type="application/xml",
            sha256=hashlib.sha256(UBL).hexdigest(),
            size_bytes=len(UBL),
            content=UBL,
            received_at=datetime.now(UTC),
            retain_until=date(2034, 12, 31),
        )
        session.add(record)
        session.commit()
        return record.id


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE archive_records SET content = 'forged' WHERE id = :id",
        "UPDATE archive_records SET retain_until = '2027-01-01' WHERE id = :id",
        "DELETE FROM archive_records WHERE id = :id",
    ],
)
def test_the_trigger_refuses_changes_even_for_the_owner(
    engine: Engine, one_record: int, statement: str
) -> None:
    with engine.connect() as connection, pytest.raises(DBAPIError, match="append-only"):
        connection.execute(text(statement), {"id": one_record})


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE archive_records SET content = 'forged' WHERE id = :id",
        "DELETE FROM archive_records WHERE id = :id",
        "TRUNCATE archive_records",
        "ALTER TABLE archive_records DISABLE TRIGGER archive_records_append_only",
    ],
)
def test_the_app_role_may_only_read_and_insert(
    engine: Engine, one_record: int, statement: str
) -> None:
    with engine.connect() as connection:
        connection.execute(text(f"SET ROLE {APP_ROLE}"))
        assert connection.scalar(text("SELECT count(*) FROM archive_records")) == 1
        with pytest.raises(ProgrammingError, match=r"permission denied|must be owner"):
            connection.execute(text(statement), {"id": one_record})
