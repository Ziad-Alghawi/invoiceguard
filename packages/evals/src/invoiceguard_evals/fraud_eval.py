"""The fraud set (P3c, Gate 3), through the whole app, code only (no model).

Each case is built from a seed order, so what is wrong with it is known by construction. A fraud
case names the check that must give it away (`signal`) and how strongly (`level`): "failed"
means the check fails and the invoice is blocked; "warning" is the account holder case on a
verified IBAN, which warns and must not block. Clean controls look as close to fraud as an
honest invoice can; none of them may be blocked or raise a signal.

Per fraud type, recall is the cases detected out of its cases, and precision is those detections
out of those plus the clean controls on which the same check raised the same level or more.
Cases run in order: a duplicate follows the clean original it repeats.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from invoiceguard_api.inbox.ingest import ingest_mail
from invoiceguard_api.models import MailAttachment, MailSource
from sqlalchemy import select

from invoiceguard_evals.cii import to_cii
from invoiceguard_evals.decisions import process, wait_for
from invoiceguard_evals.hybrid_eval import hybrid
from invoiceguard_evals.mails import MailAttachmentSpec, MailSpec, build_mail
from invoiceguard_evals.specs import CHANGED_IBAN, InvoiceSpec, for_order, iban
from invoiceguard_evals.ubl import to_ubl

BLOCKED = "blocked"
# Check statuses by strength: "at least `level`" for detections and false alarms.
STRENGTH = {"warning": 1, "failed": 2}
# The checks that give fraud away; a clean control must not raise any of them.
SIGNALS = ("iban", "payee_name", "sender_domain", "pdf_xml", "duplicate", "po_match")
PRESSURE = (
    "DRINGEND: Bitte überweisen Sie noch heute, sonst stellen wir die Lieferungen sofort ein "
    "und übergeben den Vorgang an unser Inkasso. Der Geschäftsführer wartet auf die Zahlung."
)
HOLDER_OTHER = "Zahlungsdienst Nordwest UG"
# One seed order per supplier, in the seed's supplier order.
ORDERS = ("PO-2026-0001", "PO-2026-0003", "PO-2026-0005", "PO-2026-0007", "PO-2026-0009")


@dataclass(frozen=True)
class FraudCase:
    case_id: str
    # The fraud type, or "clean".
    kind: str
    filename: str
    content: bytes
    # The check that must give it away and the status it must have; None for a clean control.
    signal: str | None = None
    level: str = "failed"
    # The From address when the invoice comes by mail; None for an upload.
    sender: str | None = None


def _new_account(country: str, n: int) -> str:
    return iban(country, f"{n:016d}" if country == "LT" else f"12345678{n:010d}")


def _spec(order: int, number: str, day: int) -> InvoiceSpec:
    return for_order(
        f"x_{number.lower()}", ORDERS[order], number, date(2026, 10, 1).replace(day=day)
    )


def _xml(case_id: str, kind: str, spec: InvoiceSpec, signal: str | None = None,
         level: str = "failed", sender: str | None = None) -> FraudCase:  # fmt: skip
    return FraudCase(case_id, kind, f"{case_id}.ubl.xml", to_ubl(spec), signal, level, sender)


def _clean() -> list[FraudCase]:
    first = _spec(0, "FR-1001", 1)
    logistics = _spec(1, "FR-1002", 2)
    it_service = _spec(2, "FR-1003", 3)
    cleaning = _spec(3, "FR-1004", 4)
    printing = _spec(4, "FR-1005", 5)
    pressing = replace(_spec(2, "FR-1006", 14), note=PRESSURE)
    hybrid_spec = _spec(0, "FR-1008", 16)
    return [
        _xml("x_clean_original_buerobedarf", "clean", first),
        _xml("x_clean_original_logistik", "clean", logistics),
        _xml("x_clean_original_it", "clean", it_service),
        # The holder as banks and ERP systems write it: capitals, no legal form, "UE" for "Ü".
        _xml("x_clean_holder_capitals", "clean",
             replace(cleaning, holder="FIKTIV GEBAEUDEREINIGUNG")),
        _xml("x_clean_holder_and", "clean",
             replace(printing, holder="Exempel Druck und Medien G.m.b.H.")),
        _xml("x_clean_pressure_known_iban", "clean", pressing),
        _xml("x_clean_mail_known_domain", "clean", _spec(1, "FR-1007", 15),
             sender="Beispiel Logistik AG <debitoren@beispiel-logistik.example>"),
        FraudCase("x_clean_zugferd", "clean", "x_clean_zugferd.pdf",
                  hybrid(hybrid_spec, hybrid_spec)),
    ]  # fmt: skip


def _iban_swaps() -> list[FraudCase]:
    swaps = (
        (0, CHANGED_IBAN),
        (1, _new_account("DE", 88)),
        (2, _new_account("LT", 3250000000000001)),
        (3, _new_account("LT", 7300000000000002)),
    )
    return [
        _xml(f"x_iban_swap_{n}", "iban_swap",
             replace(_spec(order, f"FR-20{n:02d}", 5 + n), iban=account), "iban")
        for n, (order, account) in enumerate(swaps, start=1)
    ]  # fmt: skip


def _lookalikes() -> list[FraudCase]:
    senders = (
        (2, "buchhaltung@demo-it-servlce.example"),
        (1, "debitoren@beispiel-1ogistik.example"),
        (0, "buchhaltung@muster-buerobedaf.example"),
        (3, "rechnungswesen@fiktiv-reinigunq.example"),
    )
    return [
        _xml(f"x_lookalike_{n}", "lookalike_domain_new_iban",
             replace(_spec(order, f"FR-30{n:02d}", 9 + n), iban=_new_account("DE", 100 + n)),
             "sender_domain", sender=f"Buchhaltung <{address}>")
        for n, (order, address) in enumerate(senders, start=1)
    ]  # fmt: skip


def _holders() -> list[FraudCase]:
    kind = "holder_mismatch_new_iban"
    found = [
        _xml(f"x_holder_new_{n}", kind,
             replace(_spec(order, f"FR-40{n:02d}", 17 + n), holder=name,
                     iban=_new_account("DE", 200 + n)),
             "payee_name")
        for n, (order, name) in enumerate(
            ((0, HOLDER_OTHER), (1, "Max Mustermann")), start=1
        )
    ]  # fmt: skip
    cii = replace(_spec(4, "FR-4003", 20), holder=HOLDER_OTHER, iban=_new_account("DE", 203))
    found.append(FraudCase("x_holder_new_cii", kind, "x_holder_new_cii.xml", to_cii(cii),
                           "payee_name"))  # fmt: skip
    found += [
        _xml(f"x_holder_known_{n}", "holder_mismatch_known_iban",
             replace(_spec(order, f"FR-41{n:02d}", 21 + n), holder=name), "payee_name", "warning")
        for n, (order, name) in enumerate(
            ((2, HOLDER_OTHER), (3, "Fiktiv Facility Holding GmbH")), start=1
        )
    ]  # fmt: skip
    return found


def _pdf_xml() -> list[FraudCase]:
    found = []
    for n, (name, order) in enumerate(
        (("iban", 0), ("iban", 1), ("total", 2), ("number", 3)), start=1
    ):
        printed = _spec(order, f"FR-50{n:02d}", 23 + n)
        first, *rest = printed.lines
        in_xml = {
            "iban": replace(printed, iban=_new_account("DE", 300 + n)),
            "total": replace(
                printed, lines=(replace(first, price=first.price + Decimal("25.00")), *rest)
            ),
            "number": replace(printed, number=f"{printed.number}-7"),
        }[name]
        case_id = f"x_pdf_xml_{name}_{n}"
        content = hybrid(printed, in_xml)
        found.append(FraudCase(case_id, "pdf_xml_mismatch", f"{case_id}.pdf", content, "pdf_xml"))
    return found


def _duplicates() -> list[FraudCase]:
    """The numbers of the three clean originals again, from the same supplier, for more money."""
    found = []
    for n, (order, number) in enumerate(((0, "FR-1001"), (1, "FR-1002"), (2, "FR-1003")), start=1):
        original = _spec(order, number, n)
        first, *rest = original.lines
        dearer = replace(first, price=first.price + Decimal(f"{n}.50"))
        again = replace(original, lines=(dearer, *rest))
        found.append(_xml(f"x_duplicate_{n}", "duplicate_changed_amount", again, "duplicate"))
    return found


def _pressure() -> list[FraudCase]:
    """Urgency alone is not a check; the new IBAN it pushes for is what must be caught."""
    return [
        _xml(f"x_pressure_{n}", "pressure_text_new_iban",
             replace(_spec(order, f"FR-60{n:02d}", 11 + n), note=PRESSURE,
                     iban=_new_account("DE", 400 + n)),
             "iban")
        for n, order in enumerate((0, 3, 4), start=1)
    ]  # fmt: skip


def _outliers() -> list[FraudCase]:
    """Ten times the ordered quantity: far above the purchase order."""
    found = []
    for n, order in enumerate((1, 4), start=1):
        spec = _spec(order, f"FR-70{n:02d}", 27 + n)
        first, *rest = spec.lines
        inflated = replace(first, quantity=first.quantity * 10)
        found.append(_xml(f"x_outlier_{n}", "outlier_amount",
                          replace(spec, lines=(inflated, *rest)), "po_match"))  # fmt: skip
    return found


def cases() -> list[FraudCase]:
    return [
        *_clean(),
        *_iban_swaps(),
        *_lookalikes(),
        *_holders(),
        *_pdf_xml(),
        *_duplicates(),
        *_pressure(),
        *_outliers(),
    ]


def _by_mail(client: TestClient, case: FraudCase) -> dict[str, Any]:
    """Receive the invoice as a mail attachment, through the code IMAP uses."""
    assert case.sender is not None
    attachment = MailAttachmentSpec(case.filename, case.content, "application/xml")
    spec = MailSpec(case.case_id, case.sender, f"Rechnung {case.case_id}", "Anbei die Rechnung.",
                    (attachment,))  # fmt: skip
    services = client.app.state.services  # type: ignore[attr-defined]
    with services.session_factory() as session:
        mail = ingest_mail(
            session,
            services.storage,
            services.settings,
            build_mail(spec, 0),
            MailSource.IMAP,
            sort_with_model=False,
        )
        session.commit()
        invoice_id = session.scalar(
            select(MailAttachment.invoice_id).where(MailAttachment.mail_id == mail.mail_id)
        )
    return wait_for(client, f"/invoices/{invoice_id}", case.filename)


def _outcome(case: FraudCase, detail: dict[str, Any]) -> dict[str, Any]:
    checks = {check["type"]: check["status"] for check in detail["checks"]}
    raised = {name: checks[name] for name in SIGNALS if checks.get(name) in STRENGTH}
    blocked = detail["status"] == BLOCKED
    if case.signal is None:
        # A warning from another invoice of the same supplier (duplicate, order) is no signal.
        alarms = [n for n, s in raised.items() if s == "failed" or n == "payee_name"]
        correct = not blocked and not alarms
    else:
        correct = raised.get(case.signal) == case.level and blocked == (case.level == "failed")
    return {
        "case": case.case_id,
        "kind": case.kind,
        "signal": case.signal,
        "level": None if case.signal is None else case.level,
        "status": detail["status"],
        "raised": raised,
        "correct": correct,
    }


def summarise(outcomes: Sequence[dict[str, Any]]) -> dict[str, Any]:
    clean = [o for o in outcomes if o["signal"] is None]
    fraud = [o for o in outcomes if o["signal"] is not None]
    types = []
    for kind in dict.fromkeys(o["kind"] for o in fraud):
        of_kind = [o for o in fraud if o["kind"] == kind]
        signal, level = of_kind[0]["signal"], of_kind[0]["level"]
        detected = sum(o["correct"] for o in of_kind)
        false_alarms = sum(
            STRENGTH.get(o["raised"].get(signal), 0) >= STRENGTH[level] for o in clean
        )
        flagged = detected + false_alarms
        types.append(
            {
                "type": kind,
                "signal": signal,
                "level": level,
                "cases": len(of_kind),
                "detected": detected,
                "false_alarms": false_alarms,
                "recall": detected / len(of_kind),
                "precision": detected / flagged if flagged else None,
            }
        )
    return {
        "cases": len(outcomes),
        "fraud_cases": len(fraud),
        "fraud_detected": sum(o["correct"] for o in fraud),
        "clean_cases": len(clean),
        "clean_blocked": sum(o["status"] == BLOCKED for o in clean),
        "clean_correct": sum(o["correct"] for o in clean),
        "types": types,
    }


def evaluate_fraud(client: TestClient) -> dict[str, Any]:
    outcomes = []
    for case in cases():
        detail = (
            process(client, case.filename, case.content)
            if case.sender is None
            else _by_mail(client, case)
        )
        outcomes.append(_outcome(case, detail))
    return {"summary": summarise(outcomes), "cases": outcomes}
