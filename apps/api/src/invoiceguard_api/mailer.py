"""Outgoing mail over SMTP (ADR-038), for reminders to the app's own users only. Nothing here
mails a supplier."""

import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal, Protocol

SmtpSecurity = Literal["ssl", "starttls", "none"]


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None:
        """Send one plain-text mail; raises when the server did not take it."""


class SmtpMailer:
    def __init__(
        self,
        host: str,
        port: int,
        security: SmtpSecurity,
        sender: str,
        login: tuple[str, str] | None,
        timeout_seconds: float,
    ) -> None:
        self._host, self._port, self._security = host, port, security
        self._sender, self._login, self._timeout = sender, login, timeout_seconds

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self._sender, to, subject
        # Marks it as automatic, so other systems do not answer it (RFC 3834).
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(body)
        context = ssl.create_default_context()
        server: smtplib.SMTP
        if self._security == "ssl":
            server = smtplib.SMTP_SSL(
                self._host, self._port, timeout=self._timeout, context=context
            )
        else:
            server = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        with server:
            if self._security == "starttls":
                server.starttls(context=context)
            if self._login is not None:
                server.login(*self._login)
            server.send_message(message)
