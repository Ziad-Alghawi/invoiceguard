"""Reading a received mail (ADR-031) with the standard library's `email` package.

Everything here is untrusted: a sender writes the headers, the text and the attachment names.
The parser only reads: it never follows a link, never loads a remote image, never renders HTML
(text/html is reduced to its text) and never decodes more than one message. Header values are
cut to their column sizes and stripped of control characters; the text is cut to
`MAX_TEXT_CHARS`.
"""

import email
import email.policy
import re
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage, Message
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser

# Enough for the sorting model and for people; a mail's text beyond it is not shown or scanned.
MAX_TEXT_CHARS = 20_000
MAX_SUBJECT_CHARS = 500
# Control characters (but tab and line breaks) and the Unicode line and paragraph separators.
_CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u2028\u2029]")
_SPACES = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def clean(value: str | None, limit: int) -> str | None:
    """A header value as one line of printable text, at most `limit` characters."""
    if value is None:
        return None
    text = _SPACES.sub(" ", _CONTROL.sub("", value).replace("\r", " ").replace("\n", " "))
    return text.strip()[:limit] or None


class _TextOnly(HTMLParser):
    """The text of an HTML part: tags, scripts, styles and link targets are dropped."""

    SKIPPED = frozenset({"script", "style", "head", "title"})
    BREAKS = frozenset({"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.SKIPPED:
            self._skip += 1
        elif tag in self.BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIPPED and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_text(html: str) -> str:
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)


def _tidy(text: str) -> str:
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()[:MAX_TEXT_CHARS]


@dataclass(frozen=True)
class Attachment:
    filename: str
    content_type: str
    content: bytes


@dataclass(frozen=True)
class ParsedMail:
    message_id: str | None
    from_address: str | None
    from_domain: str | None
    from_name: str | None
    reply_to: str | None
    subject: str | None
    sent_at: datetime | None
    text: str
    attachments: tuple[Attachment, ...]
    # Every Authentication-Results header, top (added last, by our own server) first.
    authentication_results: tuple[str, ...]
    # Mailing-list and bulk mail markers (List-Unsubscribe, Precedence: bulk), for sorting.
    bulk: bool


def _header(message: Message, name: str) -> str | None:
    try:
        value = message.get(name)
    except (ValueError, IndexError):
        return None
    return None if value is None else str(value)


def _address(value: str | None) -> tuple[str | None, str | None, str | None]:
    """The address, its domain (lower case, IDNA decoded) and the display name."""
    name, raw_address = parseaddr(value or "")
    address = clean(raw_address, 320)
    if address is None or address.count("@") != 1:
        return None, None, clean(name, 255)
    domain = address.rsplit("@", 1)[1].strip().lower().rstrip(".")
    if domain.startswith("xn--"):
        with suppress(UnicodeError):
            domain = domain.encode("ascii").decode("idna")
    return address, domain[:255] or None, clean(name, 255)


def _sent_at(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        sent = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    return sent if sent.tzinfo is not None else None


def _part_text(part: Message) -> str:
    try:
        content = part.get_content() if isinstance(part, EmailMessage) else None
    except (LookupError, ValueError, AssertionError):
        payload = part.get_payload(decode=True)
        content = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else None
    return content if isinstance(content, str) else ""


def _body_text(message: EmailMessage) -> str:
    try:
        body = message.get_body(preferencelist=("plain", "html"))
    except (KeyError, ValueError):
        body = None
    if body is None:
        return ""
    text = _part_text(body)
    if body.get_content_type() == "text/html":
        text = html_text(text)
    return _tidy(text)


def _attachments(message: EmailMessage) -> tuple[Attachment, ...]:
    found = []
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        disposition = part.get_content_disposition()
        if filename is None and disposition != "attachment":
            continue
        payload = part.get_payload(decode=True)
        content = payload if isinstance(payload, bytes) else b""
        found.append(
            Attachment(
                filename=clean(filename, 255) or "attachment",
                content_type=part.get_content_type()[:100],
                content=content,
            )
        )
    return tuple(found)


class UnreadableMail(Exception):
    """The bytes are not a mail the parser can read."""


def parse_mail(raw: bytes, *, headers_only: bool = False) -> ParsedMail:
    """Read one mail; with `headers_only` (a mail too large to download) only its headers."""
    try:
        message = email.message_from_bytes(raw, policy=email.policy.default)
    except (ValueError, TypeError, IndexError) as error:
        raise UnreadableMail(str(error)) from error
    if not isinstance(message, EmailMessage) or not message.keys():
        raise UnreadableMail("No mail headers")
    from_address, from_domain, from_name = _address(_header(message, "From"))
    reply_to, _, _ = _address(_header(message, "Reply-To"))
    return ParsedMail(
        message_id=clean(_header(message, "Message-ID"), 255),
        from_address=from_address,
        from_domain=from_domain,
        from_name=from_name,
        reply_to=reply_to,
        subject=clean(_header(message, "Subject"), MAX_SUBJECT_CHARS),
        sent_at=_sent_at(_header(message, "Date")),
        text="" if headers_only else _body_text(message),
        attachments=() if headers_only else _attachments(message),
        authentication_results=tuple(
            str(value) for value in message.get_all("Authentication-Results", [])
        ),
        bulk=_header(message, "List-Unsubscribe") is not None
        or (_header(message, "Precedence") or "").strip().lower() in {"bulk", "list"},
    )
