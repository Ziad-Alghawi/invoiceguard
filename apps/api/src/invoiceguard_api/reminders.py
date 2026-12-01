"""The Skonto reminder (ADR-038): a mail to the responsible approver about an approved invoice
that is on no payment list and whose discount ends within a few days. The app still pays nothing.

The recipient is always a user of the app, never an address from an invoice or a mail. Text from
the invoice is limited to its number, with only harmless characters. One mail per invoice and
deadline: the row that records it is written in the same transaction as the send.
"""

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api import payments
from invoiceguard_api.checks.supplier import normalise_vat_id
from invoiceguard_api.mailer import Mailer
from invoiceguard_api.models import AuditEvent, SkontoReminder, SkontoStepRow, Supplier, User
from invoiceguard_api.routing import active_deputies, approval_steps

logger = logging.getLogger(__name__)

REMINDED_ACTION = "invoice.skonto_reminded"
APPROVED_ACTIONS = ("invoice.approved", "invoice.override_confirmed")
MAX_NUMBER_CHARS = 40
# No dots or colons: a mail program must not find a link in an invoice number.
_UNSAFE = re.compile(r"[^0-9A-Za-zÄÖÜäöüß _/#-]")


@dataclass(frozen=True)
class Reminder:
    invoice_id: uuid.UUID
    deadline: date
    recipient: str
    subject: str
    body: str


def _german(amount: Decimal, currency: str) -> str:
    number = f"{amount:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{number} {currency}"


def _responsible(session: Session, invoice_id: uuid.UUID) -> User | None:
    """The first approver the matching rule names, else whoever approved the invoice; their
    deputy while one is active."""
    steps = approval_steps(session, invoice_id)
    user_id = (
        steps[0].approver_id
        if steps
        else session.scalar(
            select(AuditEvent.user_id)
            .where(
                AuditEvent.entity_type == "invoice",
                AuditEvent.entity_id == str(invoice_id),
                AuditEvent.action.in_(APPROVED_ACTIONS),
            )
            .order_by(AuditEvent.id.desc())
            .limit(1)
        )
    )
    if user_id is None:
        return None
    return session.get(User, active_deputies(session, payments.today()).get(user_id, user_id))


def due_reminders(session: Session, day: date, days: int, web_url: str | None) -> list[Reminder]:
    """The mails still to send on `day` for discounts that end within `days` days."""
    invoices = {invoice.id: invoice for invoice in payments.open_invoices(session, day)}
    sent = {
        (row.invoice_id, row.deadline)
        for row in session.scalars(
            select(SkontoReminder).where(SkontoReminder.invoice_id.in_(list(invoices)))
        )
    }
    # The largest discount per invoice and last day.
    ending: dict[tuple[uuid.UUID, date], Decimal] = {}
    for row in session.scalars(
        select(SkontoStepRow).where(
            SkontoStepRow.invoice_id.in_(list(invoices)),
            SkontoStepRow.until >= day,
            SkontoStepRow.until <= day + timedelta(days=days),
        )
    ):
        key = (row.invoice_id, row.until)
        ending[key] = max(row.amount, ending.get(key, row.amount))
    names = {
        normalise_vat_id(vat_id): name
        for vat_id, name in session.execute(select(Supplier.vat_id, Supplier.name))
    }
    reminders = []
    for (invoice_id, deadline), amount in sorted(ending.items(), key=lambda item: item[0][1]):
        if (invoice_id, deadline) in sent:
            continue
        user = _responsible(session, invoice_id)
        if user is None:
            logger.warning("No approver to remind about invoice %s", invoice_id)
            continue
        invoice = invoices[invoice_id]
        # The supplier's name as in the master data, not as the invoice prints it.
        supplier = names.get(
            normalise_vat_id(invoice.seller_vat_id or ""), "nicht in den Stammdaten"
        )
        number = _UNSAFE.sub("_", invoice.number)[:MAX_NUMBER_CHARS]
        until = f"{deadline:%d.%m.%Y}"
        lines = [
            f"Hallo {user.display_name},",
            "",
            "eine freigegebene Rechnung steht noch auf keinem Zahlungsvorschlag.",
            "",
            f"Lieferant: {supplier}",
            f"Rechnungsnummer: {number}",
            f"Zahlbetrag: {_german(invoice.amount_due, invoice.currency)}",
            f"Skonto: {_german(amount, invoice.currency)} bei Zahlung bis {until}",
        ]
        if web_url is not None:
            lines += ["", f"{web_url.rstrip('/')}/invoices/{invoice_id}"]
        lines += ["", "InvoiceGuard zahlt nichts selbst."]
        reminders.append(
            Reminder(
                invoice_id,
                deadline,
                user.email,
                f"Skonto bis {until}: {_german(amount, invoice.currency)}",
                "\n".join(lines) + "\n",
            )
        )
    return reminders


def send_reminders(
    session_factory: sessionmaker[Session],
    mailer: Mailer,
    day: date,
    days: int,
    web_url: str | None,
) -> int:
    """Send what is due; returns how many. A mail that fails is not recorded, the others still
    go out, and the first error is raised so the job is tried again."""
    with session_factory() as session:
        reminders = due_reminders(session, day, days, web_url)
    count = 0
    failure: Exception | None = None
    for reminder in reminders:
        with session_factory() as session:
            claimed = session.execute(
                insert(SkontoReminder)
                .values(
                    invoice_id=reminder.invoice_id,
                    deadline=reminder.deadline,
                    recipient=reminder.recipient,
                )
                .on_conflict_do_nothing()
                .returning(SkontoReminder.invoice_id)
            ).scalar_one_or_none()
            if claimed is None:
                continue
            try:
                mailer.send(reminder.recipient, reminder.subject, reminder.body)
            except Exception as error:
                logger.warning("Reminder for invoice %s not sent", reminder.invoice_id)
                failure = failure or error
                continue
            session.add(
                AuditEvent(
                    actor="system",
                    action=REMINDED_ACTION,
                    entity_type="invoice",
                    entity_id=str(reminder.invoice_id),
                    details={
                        "recipient": reminder.recipient,
                        "deadline": reminder.deadline.isoformat(),
                    },
                )
            )
            session.commit()
            count += 1
    if failure is not None:
        raise failure
    return count
