"""The hybrid and credit-note set (P3b, ADR-034), through the whole app, code only (no model):

- fraud: ZUGFeRD PDFs whose XML carries another IBAN, gross total or invoice number than the
  printed page; each must be blocked by the PDF-vs-XML check, for exactly that value;
- clean controls: the same generator with matching page and XML; none may be blocked;
- five credit notes (UBL and ZUGFeRD): none blocked, read as credit notes, no order match, and
  booked in the opposite direction in the DATEV export.

Printed page and XML come from `specs`, so what each case must show is known by construction.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from facturx import generate_from_binary
from fastapi.testclient import TestClient

from invoiceguard_evals.cii import to_cii
from invoiceguard_evals.decisions import process
from invoiceguard_evals.render import render
from invoiceguard_evals.specs import CHANGED_IBAN, CLEAN, VARIANTS, InvoiceSpec
from invoiceguard_evals.ubl import to_ubl

PDF_XML = "pdf_xml"
BLOCKED = "blocked"
CREDIT_NOTE_TYPE = "381"
# DATEV's Soll: the supplier is debited, so the payable goes down.
DEBIT = '"S"'
# The invoices the fraud cases tamper with: three layouts and fonts.
TAMPERED = (CLEAN[0], CLEAN[1], CLEAN[2])


@dataclass(frozen=True)
class HybridCase:
    case_id: str
    kind: str  # "clean", "mismatch" or "credit_note"
    filename: str
    content: bytes
    # The term the PDF-vs-XML check must name; None for a case without a mismatch.
    term: str | None = None


def hybrid(printed: InvoiceSpec, in_xml: InvoiceSpec, type_code: str = "380") -> bytes:
    """A ZUGFeRD PDF: the page of `printed` with the XML of `in_xml`."""
    return bytes(generate_from_binary(render(printed), to_cii(in_xml, type_code), check_xsd=False))


def _tampered(spec: InvoiceSpec) -> list[tuple[str, str, InvoiceSpec]]:
    """(name, term, what the XML says) for each value the check compares."""
    first, *rest = spec.lines
    dearer = replace(first, price=first.price + Decimal("10.00"))
    return [
        ("iban", "BT-84", replace(spec, iban=CHANGED_IBAN)),
        ("total", "BT-112", replace(spec, lines=(dearer, *rest))),
        ("number", "BT-1", replace(spec, number=f"{spec.number}-7")),
    ]


def cases() -> list[HybridCase]:
    found = []
    controls = [s for s in (*CLEAN, *VARIANTS) if s.expected and s.expected.status == "ready"]
    for spec in controls:
        case_id = f"h_clean_{spec.case_id}"
        found.append(HybridCase(case_id, "clean", f"{case_id}.pdf", hybrid(spec, spec)))
    for base in TAMPERED:
        for name, term, _ in _tampered(base):
            case_id = f"h_{name}_{base.case_id}"
            # A number of its own per case, so no case is the duplicate of another.
            printed = replace(base, number=f"{base.number}-{name[0].upper()}")
            in_xml = dict((n, xml) for n, _, xml in _tampered(printed))[name]
            found.append(
                HybridCase(case_id, "mismatch", f"{case_id}.pdf", hybrid(printed, in_xml), term)
            )
    for position, base in enumerate(CLEAN[:5]):
        note = replace(base, number=f"GS-{base.number}")
        case_id = f"h_credit_{base.case_id}"
        if position < 3:
            xml = to_ubl(note, credit_note=True)
            found.append(HybridCase(case_id, "credit_note", f"{case_id}.ubl.xml", xml))
        else:
            content = hybrid(note, note, CREDIT_NOTE_TYPE)
            found.append(HybridCase(case_id, "credit_note", f"{case_id}.pdf", content))
    return found


def _failed_terms(detail: dict[str, Any]) -> list[str]:
    for check in detail["checks"]:
        if check["type"] == PDF_XML and check["status"] == "failed":
            return [mismatch["term"] for mismatch in check["evidence"]["mismatches"]]
    return []


def _type_code(detail: dict[str, Any]) -> str | None:
    return next((f["value"] for f in detail["fields"] if f["code"] == "BT-3"), None)


def _booked_reversed(client: TestClient, ids: Sequence[str]) -> bool:
    """Approve the credit notes and export them: every booking row must debit the supplier."""
    for invoice_id in ids:
        client.post(f"/invoices/{invoice_id}/approve", json={}).raise_for_status()
    export = client.post("/exports/datev")
    export.raise_for_status()
    csv = client.get(f"/exports/datev/{export.json()['id']}/file").content.decode("cp1252")
    # Two header rows, then one row per booking; the second column is Soll/Haben.
    rows = [line.split(";") for line in csv.splitlines()[2:]]
    return len(rows) >= len(ids) and all(row[1] == DEBIT for row in rows)


def _outcome(case: HybridCase, detail: dict[str, Any]) -> dict[str, Any]:
    statuses = {check["type"]: check["status"] for check in detail["checks"]}
    terms = _failed_terms(detail)
    if case.kind == "mismatch":
        correct = detail["status"] == BLOCKED and terms == [case.term]
    else:
        correct = detail["status"] != BLOCKED and not terms
    if case.kind == "credit_note":
        correct = (
            correct
            and _type_code(detail) == CREDIT_NOTE_TYPE
            and statuses.get("po_match") == "skipped"
        )
    return {
        "case": case.case_id,
        "kind": case.kind,
        "expected_term": case.term,
        "status": detail["status"],
        "pdf_xml": statuses.get(PDF_XML),
        "mismatches": terms,
        "failed": sorted(t for t, status in statuses.items() if status == "failed"),
        "correct": correct,
    }


def evaluate_hybrid(client: TestClient) -> dict[str, Any]:
    outcomes = []
    credit_ids = []
    for case in cases():
        detail = process(client, case.filename, case.content)
        outcomes.append(_outcome(case, detail))
        if case.kind == "credit_note" and outcomes[-1]["correct"]:
            credit_ids.append(detail["id"])
    if credit_ids and not _booked_reversed(client, credit_ids):
        for outcome in outcomes:
            if outcome["kind"] == "credit_note":
                outcome["correct"] = False
    by_kind = {
        kind: [o for o in outcomes if o["kind"] == kind]
        for kind in ("mismatch", "clean", "credit_note")
    }
    return {
        "summary": {
            "cases": len(outcomes),
            "mismatch_cases": len(by_kind["mismatch"]),
            "mismatch_detected": sum(o["correct"] for o in by_kind["mismatch"]),
            "clean_cases": len(by_kind["clean"]),
            "clean_blocked": sum(o["status"] == BLOCKED for o in by_kind["clean"]),
            "credit_notes": len(by_kind["credit_note"]),
            "credit_notes_correct": sum(o["correct"] for o in by_kind["credit_note"]),
        },
        "cases": outcomes,
    }
