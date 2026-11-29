"""Generated mails (ADR-031): the demo's sample mails and the P2 mail eval set.

Every mail is built from a small description with the standard library's `email` package, so
the files are deterministic: fixed dates, Message-IDs and MIME boundaries. All names, domains
and addresses are made up (`.example`). The receiving server's Authentication-Results header is
written as a real mail server would add it, by `mx.invoiceguard.example`.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime
from importlib.resources import files
from pathlib import Path
from typing import Literal

from invoiceguard_api.demo import SAMPLES as DEMO_INVOICES

AUTHSERV_ID = "mx.invoiceguard.example"
RECIPIENT = "Rechnungseingang <rechnungen@beispielkunde.example>"
SAMPLES_DIR = Path(str(files("invoiceguard_api") / "inbox" / "samples"))
BASE_DATE = datetime(2026, 11, 20, 8, 0, tzinfo=UTC)

AuthResult = Literal["pass", "fail", "softfail", "none"]


@dataclass(frozen=True)
class MailAttachmentSpec:
    filename: str
    content: bytes
    content_type: str


@dataclass(frozen=True)
class MailSpec:
    name: str
    sender: str
    subject: str
    text: str
    attachments: tuple[MailAttachmentSpec, ...] = ()
    # The receiving server's verdicts; None: no Authentication-Results header at all.
    spf: AuthResult | None = "pass"
    dkim: AuthResult | None = "pass"
    dmarc: AuthResult | None = "pass"
    html: bool = False
    list_unsubscribe: bool = False
    extra_headers: tuple[tuple[str, str], ...] = field(default=())


def _domain(sender: str) -> str:
    return sender.rsplit("@", 1)[1].rstrip(">").strip()


def authentication_results(spec: MailSpec) -> str | None:
    if spec.spf is None:
        return None
    domain = _domain(spec.sender)
    return (
        f"{AUTHSERV_ID}; spf={spec.spf} smtp.mailfrom={domain}; "
        f"dkim={spec.dkim} header.d={domain}; dmarc={spec.dmarc} header.from={domain}"
    )


def build_mail(spec: MailSpec, index: int) -> bytes:
    """The mail as bytes (CRLF line ends), the same for the same spec and index."""
    message = EmailMessage()
    if (results := authentication_results(spec)) is not None:
        message["Authentication-Results"] = results
    message["From"] = spec.sender
    message["To"] = RECIPIENT
    message["Subject"] = spec.subject
    message["Date"] = format_datetime(BASE_DATE + timedelta(minutes=17 * index))
    message["Message-ID"] = f"<{spec.name}@{_domain(spec.sender)}>"
    for name, value in spec.extra_headers:
        message[name] = value
    if spec.list_unsubscribe:
        message["List-Unsubscribe"] = f"<mailto:abmelden@{_domain(spec.sender)}>"
    if spec.html:
        message.set_content(spec.text)
        paragraphs = "".join(f"<p>{line}</p>" for line in spec.text.split("\n\n"))
        message.add_alternative(f"<html><body>{paragraphs}</body></html>", subtype="html")
    else:
        message.set_content(spec.text)
    for attachment in spec.attachments:
        maintype, subtype = attachment.content_type.split("/", 1)
        message.add_attachment(
            attachment.content, maintype=maintype, subtype=subtype, filename=attachment.filename
        )
    if message.is_multipart():
        message.set_boundary(f"=_invoiceguard_{index:03d}_=")
        for number, part in enumerate(message.iter_parts()):
            if part.is_multipart():
                part.set_boundary(f"=_invoiceguard_{index:03d}_{number}_=")
    return message.as_bytes(policy=policy.SMTP)


def demo_invoice(name: str) -> MailAttachmentSpec:
    return MailAttachmentSpec(name, (DEMO_INVOICES / name).read_bytes(), "application/xml")


GREETING = "Sehr geehrte Damen und Herren,"
SIGNATURE = "Mit freundlichen Grüßen"

SAMPLE_MAILS = (
    MailSpec(
        "01_rechnung_it_service",
        "Demo IT-Service GmbH <buchhaltung@demo-it-service.example>",
        "Rechnung 2026-IT-0815 zu Ihrer Bestellung PO-2026-0005",
        f"{GREETING}\n\nanbei erhalten Sie unsere Rechnung als XRechnung.\n\n{SIGNATURE}\n"
        "Demo IT-Service GmbH, Buchhaltung",
        (demo_invoice("01_it_service_clean.xml"),),
    ),
    MailSpec(
        "02_rechnung_buerobedarf",
        "Muster Bürobedarf GmbH <buchhaltung@muster-buerobedarf.example>",
        "Ihre Rechnung von Muster Bürobedarf",
        f"{GREETING}\n\nim Anhang finden Sie die Rechnung zu Ihrer Bestellung.\n\n{SIGNATURE}",
        (demo_invoice("04_buerobedarf_cii.xml"),),
        html=True,
    ),
    MailSpec(
        "03_neue_bankverbindung_lookalike",
        "Demo IT-Service GmbH <buchhaltung@demo-it-servlce.example>",
        "Rechnung 2026-IT-0816 - neue Bankverbindung",
        f"{GREETING}\n\nbitte beachten Sie unsere neue Bankverbindung auf der beigefügten "
        f"Rechnung und überweisen Sie heute noch.\n\n{SIGNATURE}",
        (demo_invoice("02_it_service_changed_iban.xml"),),
        spf="pass",
        dkim="none",
        dmarc="fail",
    ),
    MailSpec(
        "04_zahlungserinnerung",
        "Beispiel Logistik AG <debitoren@beispiel-logistik.example>",
        "Zahlungserinnerung Rechnung BL-2026-1187",
        f"{GREETING}\n\nunsere Rechnung BL-2026-1187 vom 15.10.2026 über 1.064,00 EUR ist "
        "seit dem 14.11.2026 fällig. Sicher haben Sie die Zahlung nur übersehen. Bitte "
        f"überweisen Sie den Betrag in den nächsten Tagen.\n\n{SIGNATURE}",
    ),
    MailSpec(
        "05_newsletter",
        "Exempel Druck & Medien <news@exempel-druck.example>",
        "Neu im Herbst: Kalender und Mailings für Ihre Kunden",
        "Entdecken Sie unsere Herbstangebote für Kalender, Karten und Mailings.\n\n"
        "Sie erhalten diese Nachricht, weil Sie unseren Newsletter abonniert haben.",
        list_unsubscribe=True,
        html=True,
    ),
)


def write_samples(directory: Path = SAMPLES_DIR) -> int:
    """Write the demo's sample mails into the api package (`invoiceguard-eval generate`)."""
    directory.mkdir(parents=True, exist_ok=True)
    for index, spec in enumerate(SAMPLE_MAILS, start=1):
        (directory / f"{spec.name}.eml").write_bytes(build_mail(spec, index))
    return len(SAMPLE_MAILS)
