"""Polling the IMAP mailbox (ADR-031) with the standard library's `imaplib`.

One worker polls at a time: the poll holds a PostgreSQL advisory lock, and a worker that does
not get it skips the round. A poll reads the unseen mails by UID, oldest first, at most
`INVOICEGUARD_IMAP_BATCH_SIZE`. For each one it checks the size first: a mail larger than
`INVOICEGUARD_MAIL_MAX_BYTES` is not downloaded, only its headers (`too_large`). It stores the
mail, commits, and only then marks it `\\Seen`. A crash between the two fetches the mail again
next time, and its SHA-256 shows it was stored, so nothing is lost and nothing is stored twice.
Fetching uses BODY.PEEK, which does not mark the mail as read by itself.
"""

import imaplib
import logging
import re
import ssl
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api.inbox.ingest import ingest_mail
from invoiceguard_api.models import MailSource
from invoiceguard_api.settings import Settings
from invoiceguard_api.storage import FileStorage

logger = logging.getLogger(__name__)

# One poller across all workers.
POLL_LOCK_KEY = "invoiceguard:mailbox"
_SIZE = re.compile(rb"RFC822\.SIZE (\d+)")
# The header block of a mail too large to download; enough for every header we read.
HEADER_LIMIT_BYTES = 64 * 1024


class MailboxError(Exception):
    """The mailbox answered with an error (login, folder, fetch)."""


@dataclass(frozen=True)
class PollResult:
    seen: int
    stored: int


def _check(response: tuple[str, Sequence[object]], what: str) -> Sequence[object]:
    status, data = response
    if status != "OK":
        raise MailboxError(f"IMAP {what} failed: {status}")
    return data


@contextmanager
def connect(settings: Settings) -> Iterator[imaplib.IMAP4]:
    """A logged-in connection with the folder selected; logged out at the end."""
    if settings.imap_host is None or settings.imap_user is None or settings.imap_password is None:
        raise MailboxError("The inbox is not configured")
    timeout = settings.imap_timeout_seconds
    context = ssl.create_default_context()
    client: imaplib.IMAP4
    if settings.imap_security == "ssl":
        client = imaplib.IMAP4_SSL(
            settings.imap_host, settings.imap_port, ssl_context=context, timeout=timeout
        )
    else:
        client = imaplib.IMAP4(settings.imap_host, settings.imap_port, timeout=timeout)
        if settings.imap_security == "starttls":
            client.starttls(ssl_context=context)
    try:
        _check(client.login(settings.imap_user, settings.imap_password.get_secret_value()), "login")
        _check(client.select(settings.imap_folder), "select")
        yield client
    finally:
        with suppress(imaplib.IMAP4.error, OSError):
            client.logout()


def _unseen(client: imaplib.IMAP4, limit: int) -> list[bytes]:
    data = _check(client.uid("SEARCH", "UNSEEN"), "search")
    first = data[0] if data else b""
    uids = first.split() if isinstance(first, bytes) else []
    return sorted(uids, key=int)[:limit]


def _fetch(client: imaplib.IMAP4, uid: bytes, item: str) -> bytes:
    for part in _check(client.uid("FETCH", uid.decode(), item), "fetch"):
        if isinstance(part, tuple) and len(part) == 2 and isinstance(part[1], bytes):
            return part[1]
    raise MailboxError(f"IMAP fetch of {uid!r} returned no message")


def _size(client: imaplib.IMAP4, uid: bytes) -> int:
    for part in _check(client.uid("FETCH", uid.decode(), "(RFC822.SIZE)"), "fetch size"):
        if isinstance(part, bytes) and (match := _SIZE.search(part)):
            return int(match.group(1))
    raise MailboxError(f"IMAP did not report the size of {uid!r}")


def _store_one(
    session_factory: sessionmaker[Session],
    storage: FileStorage,
    settings: Settings,
    client: imaplib.IMAP4,
    uid: bytes,
    sort_with_model: bool,
) -> bool:
    size = _size(client, uid)
    if size > settings.mail_max_bytes:
        raw = _fetch(client, uid, "(BODY.PEEK[HEADER])")[:HEADER_LIMIT_BYTES]
        declared: int | None = size
    else:
        raw, declared = _fetch(client, uid, "(BODY.PEEK[])"), None
    with session_factory() as session:
        ingested = ingest_mail(
            session,
            storage,
            settings,
            raw,
            MailSource.IMAP,
            sort_with_model=sort_with_model,
            declared_size=declared,
        )
        session.commit()
    _check(client.uid("STORE", uid.decode(), "+FLAGS", "(\\Seen)"), "store")
    return ingested.new


def poll_mailbox(
    session_factory: sessionmaker[Session],
    storage: FileStorage,
    settings: Settings,
    *,
    sort_with_model: bool,
) -> PollResult | None:
    """Store the unseen mails; None when another worker is polling right now. With
    `sort_with_model`, mails the rules cannot place get a sorting job."""
    with session_factory() as lock_session:
        got_lock = lock_session.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": POLL_LOCK_KEY},
        )
        if not got_lock:
            return None
        stored = 0
        with connect(settings) as client:
            uids = _unseen(client, settings.imap_batch_size)
            for uid in uids:
                stored += _store_one(
                    session_factory, storage, settings, client, uid, sort_with_model
                )
        lock_session.commit()
    if uids:
        logger.info("Inbox: %d unseen mail(s), %d stored", len(uids), stored)
    return PollResult(len(uids), stored)
