"""Extraction accuracy on the scan-like PDFs (P3c), through the upload path: each file goes to
`POST /invoices` and the stored fields are compared with the spec it was rendered from, by the
same rules as the other extraction evals (`metrics.normalise`)."""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi.testclient import TestClient
from invoiceguard_api.parsing import ParsedInvoice
from invoiceguard_api.parsing.fields import DOCUMENT_TERMS, LINE_TERMS

from invoiceguard_evals.decisions import process
from invoiceguard_evals.metrics import KEY_TERMS, normalise, ratio
from invoiceguard_evals.scans import scan_files
from invoiceguard_evals.specs import truth

Stored = dict[tuple[str, int | None], str]


def _right(term: str, want: Any, got: str | None) -> bool:
    """Whether the stored text says what the spec says; an absent term must stay absent."""
    if want is None or got is None:
        return want is None and got is None
    try:
        value: Any = (
            Decimal(got)
            if isinstance(want, Decimal)
            else date.fromisoformat(got)
            if isinstance(want, date)
            else got
        )
    except (InvalidOperation, ValueError):
        return False
    return bool(normalise(term, want) == normalise(term, value))


def compare(expected: ParsedInvoice, stored: Stored) -> dict[str, Any]:
    document = {
        name: _right(name, getattr(expected, name), stored.get((code, None)))
        for name, code in DOCUMENT_TERMS.items()
    }
    lines = {
        f"line {n} {name}": _right(name, getattr(line, name), stored.get((code, n)))
        for n, line in enumerate(expected.lines, start=1)
        for name, code in LINE_TERMS.items()
    }
    return {
        "document_right": sum(document.values()),
        "document_terms": len(document),
        "line_right": sum(lines.values()),
        "line_terms": len(lines),
        "key_terms_right": all(document[name] for name in KEY_TERMS),
        "wrong": sorted(name for name, right in (document | lines).items() if not right),
    }


def evaluate_scans(client: TestClient) -> dict[str, Any]:
    cases = []
    for spec, content in scan_files():
        detail = process(client, f"{spec.case_id}.pdf", content)
        stored = {(f["code"], f["line_no"]): f["value"] for f in detail["fields"]}
        cases.append(
            {
                "case": spec.case_id,
                "status": detail["status"],
                "extracted": bool(stored),
                "failed": sorted(c["type"] for c in detail["checks"] if c["status"] == "failed"),
                **compare(truth(spec), stored),
            }
        )

    def total(key: str) -> int:
        return sum(case[key] for case in cases)

    return {
        "summary": {
            "files": len(cases),
            "extracted": sum(case["extracted"] for case in cases),
            "field_accuracy": ratio(total("document_right"), total("document_terms")),
            "line_accuracy": ratio(total("line_right"), total("line_terms")),
            "documents_right": sum(case["key_terms_right"] for case in cases),
            # Every scan is an honest invoice that bills its order exactly.
            "blocked": sum(case["status"] == "blocked" for case in cases),
        },
        "cases": cases,
    }
