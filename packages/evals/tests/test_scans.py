"""The scan-like PDFs (P3c): image only, committed for every spec, and how fields are scored."""

import io
from pathlib import Path

from invoiceguard_api.parsing.fields import to_field_rows
from pypdf import PdfReader

from invoiceguard_evals import report, scan_eval, scans
from invoiceguard_evals.render import render
from invoiceguard_evals.specs import truth


def _text(pdf: bytes) -> str:
    return "".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages).strip()


def test_at_least_fifteen_scans_are_committed_without_a_text_layer() -> None:
    files = list(scans.scan_files())

    assert len(files) >= 15
    for spec, content in files:
        assert not _text(content), spec.case_id
        assert (scans.SCANS_DIR / f"{spec.case_id}.truth.json").exists()


def test_a_scan_is_the_same_bytes_for_the_same_seed(tmp_path: Path) -> None:
    pdf = render(scans.specs()[0])

    assert scans.scan(pdf, "a") == scans.scan(pdf, "a")
    assert scans.scan(pdf, "a") != scans.scan(pdf, "b")
    assert len(PdfReader(io.BytesIO(scans.scan(pdf, "a"))).pages) == 1


def test_stored_fields_are_scored_by_value() -> None:
    expected = truth(scans.specs()[0])
    stored = {(row.code, row.line_no): row.value for row in to_field_rows(expected)}

    right = scan_eval.compare(expected, stored)
    assert right["key_terms_right"] and right["wrong"] == []

    stored[("BT-112", None)] = "not a number"
    stored[("BT-84", None)] = " ".join(["DE00", "0000"])
    stored[("BT-48", None)] = stored[("BT-48", None)].lower()
    del stored[("BT-153", 1)]
    wrong = scan_eval.compare(expected, stored)

    assert wrong["wrong"] == ["gross_total", "line 1 item_name", "payee_iban"]
    assert not wrong["key_terms_right"]


def test_the_report_section_states_the_accuracy() -> None:
    summary = {
        "files": 1,
        "extracted": 1,
        "field_accuracy": 0.5,
        "line_accuracy": 1.0,
        "documents_right": 0,
        "blocked": 0,
    }
    case = {"case": "s01_scan", "status": "ready", "wrong": ["gross_total"]}

    markdown = report._scans({"summary": summary, "cases": [case]})

    assert "| Document fields right | 50.0 % |" in markdown
