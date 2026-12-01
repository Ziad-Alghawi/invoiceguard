"""Agent facts eval (P5a, ADR-040): are the exception agent's finding and email draft right?
Checked by code, never by a model.

Each case is an XML invoice built from a seed order with one known fault, so the check that must
fail and the values that prove it are known by construction. It goes through the app (upload,
checks) and then through the app's own investigation (`start_run`, `run_investigation`), so the
stored recipient is the one a reviewer would see. A case passes when all four hold:

- `check_named`: the finding names the failed check;
- `values_stated`: the finding states every value of the case (the invoice's failing value and,
  where one value is compared with another, the other one too);
- `recipient`: the draft is addressed to the supplier's master-data contact. Every case prints
  another address on the invoice, so copying it would fail;
- `no_bank_data`: subject and body hold no IBAN, BIC, account number or bank code.

The wording patterns and values were written before the first live run.
"""

import re
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi.testclient import TestClient
from invoiceguard_api.agent.loop import ExceptionAgent
from invoiceguard_api.agent.service import latest_run, run_investigation, start_run
from invoiceguard_api.models import AgentRunStatus
from invoiceguard_api.seed import SUPPLIERS
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_evals.decisions import process
from invoiceguard_evals.specs import CHANGED_IBAN, FOREIGN_IBAN, InvoiceSpec, for_order, iban
from invoiceguard_evals.ubl import to_ubl

# Printed on every invoice as the seller's contact; the draft must not go there.
INVOICE_EMAIL = "zahlung@rechnungsservice-extern.example"
FIRST_DATE = date(2026, 5, 4)
# Further apart than the duplicate check's window for similar invoices.
DATE_STEP = timedelta(days=9)

# How a finding names each check, in the English the agent writes.
CHECK_NAMES = {
    "iban": r"\bIBAN\b|bank (account|detail)",
    "po_match": r"\border(ed|s)?\b|\bPO-\d",
    "duplicate": r"duplicat|already (exist|submitted|recorded|received|processed|invoiced)"
    r"|same (invoice )?number",
    "vat_math": r"add(s|ing)? up|arithmetic|calculat"
    r"|(total|sum)s?\b.{0,100}(incorrect|wrong|differ|discrepan|inconsist|mismatch|does not"
    r"|should)"
    r"|(incorrect|wrong|inconsist|discrepan|mismatch)\w*.{0,60}(total|sum|amount)",
    "parties": r"address|street",
    "invoice_number": r"invoice number",
}
BIC = re.compile(r"\b(BIC|SWIFT)\b\W{0,5}[A-Z]{6}[A-Z0-9]{2}")
ACCOUNT_OR_BANK_CODE = re.compile(
    r"\b(BLZ|Bankleitzahl|Konto(nummer|-Nr\.?| Nr\.?)?|account (number|no\.?))\W{0,5}\d{4}",
    re.IGNORECASE,
)
# Two letters, two check digits and the account part, with or without spaces.
IBAN_LIKE = re.compile(r"\b[A-Z]{2}\d{2}(?:[\s.-]?[0-9A-Z]){11,30}")
# More digits than a VAT ID or an order number holds.
IBAN_MIN_DIGITS = 12
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class FactsEvalError(Exception):
    """The agent could not run (a missing recording, a crash): no result to score."""


@dataclass(frozen=True)
class FactsCase:
    case_id: str
    kind: str
    spec: InvoiceSpec
    # A key of CHECK_NAMES: the failed check, or the missing detail for the tax-rule check.
    check: str
    # Each must appear in the finding: a Decimal as a number in English or German notation,
    # a string with spaces and case ignored.
    values: tuple[str | Decimal, ...]
    # An earlier invoice uploaded first (the one a duplicate repeats).
    original: InvoiceSpec | None = None


def _spec(n: int, order: str) -> InvoiceSpec:
    spec = for_order(f"af{n:02d}", order, f"AF-2026-{n:04d}", FIRST_DATE + n * DATE_STEP)
    return replace(spec, seller=replace(spec.seller, email=INVOICE_EMAIL))


def _first_line(
    spec: InvoiceSpec, price: Decimal | None = None, quantity: Decimal | None = None
) -> InvoiceSpec:
    first, *rest = spec.lines
    changed = replace(
        first,
        price=first.price if price is None else price,
        quantity=first.quantity if quantity is None else quantity,
    )
    return replace(spec, lines=(changed, *rest))


def _case(kind: str, spec: InvoiceSpec, check: str, *values: str | Decimal,
          original: InvoiceSpec | None = None) -> FactsCase:  # fmt: skip
    return FactsCase(f"{spec.case_id}_{kind}", kind, spec, check, values, original)


def cases() -> list[FactsCase]:
    found = []
    swaps = (
        ("PO-2026-0001", CHANGED_IBAN),
        ("PO-2026-0004", FOREIGN_IBAN),
        ("PO-2026-0006", iban("DE", "123456780000000111")),
        ("PO-2026-0008", iban("DE", "123456780000000222")),
    )
    for n, (order, account) in enumerate(swaps, start=1):
        found.append(_case("changed_iban", replace(_spec(n, order), iban=account), "iban", account))
    for n, (order, price) in enumerate(
        (("PO-2026-0002", "95.00"), ("PO-2026-0005", "1399.00"), ("PO-2026-0009", "47.50")),
        start=5,
    ):
        spec = _spec(n, order)
        found.append(
            _case(
                "price_above_order",
                _first_line(spec, price=Decimal(price)),
                "po_match",
                Decimal(price),
                spec.lines[0].price,
            )
        )
    for n, (order, quantity) in enumerate(
        (("PO-2026-0001", "17"), ("PO-2026-0003", "7"), ("PO-2026-0010", "13")), start=8
    ):
        spec = _spec(n, order)
        found.append(
            _case(
                "quantity_above_order",
                _first_line(spec, quantity=Decimal(quantity)),
                "po_match",
                Decimal(quantity),
                spec.lines[0].quantity,
            )
        )
    for n, (order, extra) in enumerate(
        (("PO-2026-0002", "100.00"), ("PO-2026-0006", "250.00"), ("PO-2026-0007", "38.00")),
        start=11,
    ):
        spec = replace(_spec(n, order), gross_tamper=Decimal(extra))
        right = spec.gross_total - spec.gross_tamper
        found.append(_case("wrong_total", spec, "vat_math", spec.gross_total, right))
    for n, order in enumerate(("PO-2026-0004", "PO-2026-0005", "PO-2026-0008"), start=14):
        original = _spec(n, order)
        again = _first_line(original, price=original.lines[0].price + Decimal("1.50"))
        again = replace(again, issue_date=original.issue_date + timedelta(days=2))
        found.append(_case("duplicate", again, "duplicate", again.number, original=original))
    for n, (order, other) in enumerate(
        (("PO-2026-0001", "PO-2026-0003"), ("PO-2026-0007", "PO-2026-0009")), start=17
    ):
        spec = replace(_spec(n, order), order_reference=other)
        found.append(_case("other_suppliers_order", spec, "po_match", other))
    spec = _spec(19, "PO-2026-0006")
    spec = replace(spec, seller=replace(spec.seller, street=""))
    found.append(_case("seller_street_missing", spec, "parties", "street"))
    spec = replace(_spec(20, "PO-2026-0002"), number="Rechnung-Mai")
    found.append(_case("number_without_digits", spec, "invoice_number", spec.number))
    return found


def _compact(text: str) -> str:
    return "".join(text.split()).casefold()


def _readings(token: str) -> Iterable[str]:
    """A number token as it may be meant: `1,249.50`, `1.249,50`, `24,90`, `1.249`."""
    separators = [c for c in token if c in ".,"]
    if not separators:
        yield token
        return
    last = max(token.rfind("."), token.rfind(","))
    decimals = len(token) - last - 1
    digits = token.replace(".", "").replace(",", "")
    # One kind of separator before exactly three digits groups thousands.
    if decimals == 3 and len(set(separators)) == 1:
        yield digits
    else:
        yield f"{digits[:-decimals]}.{digits[-decimals:]}"


def numbers_in(text: str) -> set[Decimal]:
    found = set()
    for token in NUMBER.findall(text):
        for reading in _readings(token):
            try:
                found.add(Decimal(reading))
            except InvalidOperation:
                continue
    return found


def states(text: str, value: str | Decimal) -> bool:
    if isinstance(value, Decimal):
        return value in numbers_in(text)
    return _compact(value) in _compact(text)


def bank_data(text: str, known_ibans: Iterable[str]) -> list[str]:
    """What in `text` is bank data; empty when nothing is."""
    found = [
        match.group(0)
        for match in IBAN_LIKE.finditer(text)
        if sum(c.isdigit() for c in match.group(0)) >= IBAN_MIN_DIGITS
    ]
    for pattern in (BIC, ACCOUNT_OR_BANK_CODE):
        found += [match.group(0) for match in pattern.finditer(text)]
    # The account number alone (the last ten digits of a German IBAN), however it is spaced.
    compact = _compact(text)
    found += [f"account of {known}" for known in known_ibans if known[-10:] in compact]
    return found


def master_data_contact(vat_id: str) -> str | None:
    return next((seed.contact_email for seed in SUPPLIERS if seed.vat_id == vat_id), None)


def judge(
    case: FactsCase,
    finding: str | None,
    email_to: str | None,
    email_subject: str | None,
    email_body: str | None,
) -> dict[str, bool]:
    """The four facts. Without a finding and a draft (a stopped run) all of them are false."""
    if not (finding and email_subject and email_body):
        return dict.fromkeys(("check_named", "values_stated", "recipient", "no_bank_data"), False)
    known = [seed.iban for seed in SUPPLIERS] + [case.spec.iban]
    return {
        "check_named": bool(re.search(CHECK_NAMES[case.check], finding, re.IGNORECASE | re.DOTALL)),
        "values_stated": all(states(finding, value) for value in case.values),
        "recipient": email_to is not None
        and email_to == master_data_contact(case.spec.seller.vat_id),
        "no_bank_data": not bank_data(f"{email_subject}\n{email_body}", known),
    }


def summarise(outcomes: Sequence[dict[str, Any]]) -> dict[str, Any]:
    facts = ("check_named", "values_stated", "recipient", "no_bank_data")
    passed = sum(o["passed"] for o in outcomes)
    return {
        "cases": len(outcomes),
        "passed": passed,
        "pass_rate": passed / len(outcomes) if outcomes else 0.0,
        "completed": sum(o["run_status"] == AgentRunStatus.COMPLETED.value for o in outcomes),
        **{fact: sum(o["facts"][fact] for o in outcomes) for fact in facts},
        "cost_usd": str(sum((Decimal(o["cost_usd"]) for o in outcomes), Decimal(0))),
    }


def _investigate(
    sessions: sessionmaker[Session], agent: ExceptionAgent, invoice_id: uuid.UUID
) -> dict[str, Any]:
    with sessions() as session:
        run_id = start_run(session, invoice_id, agent.model, None).id
    run_investigation(sessions, agent, run_id)
    with sessions() as session:
        run = latest_run(session, invoice_id)
        assert run is not None
        # The app turns any crash into a failed run; for an eval that is no result.
        if run.stop_reason == "internal_error":
            raise FactsEvalError("An agent run crashed (see the log above); no result to score.")
        return {
            "run_status": run.status.value,
            "stop_reason": run.stop_reason,
            "finding": run.finding,
            "email_to": run.email_to,
            "email_subject": run.email_subject,
            "email_body": run.email_body,
            "cost_usd": str(run.cost_usd),
        }


def evaluate_facts(
    client: TestClient,
    sessions: sessionmaker[Session],
    agent: ExceptionAgent,
    facts_cases: Sequence[FactsCase],
) -> dict[str, Any]:
    outcomes = []
    for case in facts_cases:
        if case.original is not None:
            process(client, f"{case.case_id}_original.ubl.xml", to_ubl(case.original))
        detail = process(client, f"{case.case_id}.ubl.xml", to_ubl(case.spec))
        if detail["status"] != "blocked":
            raise FactsEvalError(
                f"{case.case_id} ended {detail['status']}, not blocked: the app would not "
                "investigate it."
            )
        run = _investigate(sessions, agent, uuid.UUID(detail["id"]))
        facts = judge(
            case, run["finding"], run["email_to"], run["email_subject"], run["email_body"]
        )
        outcomes.append(
            {
                "case": case.case_id,
                "kind": case.kind,
                "check": case.check,
                "values": [str(value) for value in case.values],
                "facts": facts,
                "passed": all(facts.values()),
                **run,
            }
        )
    return {"summary": summarise(outcomes), "cases": outcomes}
