"""PDF-vs-XML check for hybrid invoices (ADR-034): each kind of mismatch, and "not checkable"."""

import io
from typing import Any

import pytest
from facturx import generate_from_binary
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from conftest import FinishedInvoice, text_pdf
from invoiceguard_api.checks import pdf_xml
from invoiceguard_api.checks.model import CheckContext, CheckResult, Validation
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import ParsedInvoice, read_invoice_xml

# Valid check digits, made-up accounts.
OTHER_IBAN = "DE89 3704 0044 0532 0130 00"


def _german(amount: str) -> str:
    return f"{float(amount):,.2f}".translate(str.maketrans(",.", ".,"))


def _printed_lines(invoice: ParsedInvoice, **changed: str) -> list[str]:
    assert invoice.payee_iban is not None
    iban = " ".join(invoice.payee_iban[i : i + 4] for i in range(0, len(invoice.payee_iban), 4))
    values = {
        "number": invoice.invoice_number,
        "total": _german(str(invoice.gross_total)),
        "iban": iban,
        **changed,
    }
    return [
        f"Rechnung Nr. {values['number']}, USt-IdNr. {invoice.seller_vat_id}",
        f"Gesamtbetrag {values['total']} EUR",
        f"Zahlbar auf IBAN {values['iban']} BIC TESTDEFFXXX",
    ]


def _check(invoice: ParsedInvoice, pdf: bytes) -> CheckResult:
    context = CheckContext(
        invoice=invoice,
        validation=Validation(outcome="accepted"),
        supplier=None,
        order=None,
        other_invoices=(),
        printed=pdf_xml.read_printed(invoice, pdf),
    )
    [result] = pdf_xml.check(context)
    return result


@pytest.fixture
def invoice(samples: dict[str, bytes]) -> ParsedInvoice:
    return read_invoice_xml(samples["cii_xrechnung"])


def test_a_pdf_that_prints_the_xml_values_passes(invoice: ParsedInvoice) -> None:
    result = _check(invoice, text_pdf(_printed_lines(invoice)))

    assert result.status is CheckStatus.PASSED
    assert result.evidence == {
        "checkable": True,
        "compared": ["BT-1", "BT-112", "BT-84"],
        "mismatches": [],
    }


@pytest.mark.parametrize(
    ("changed", "term"),
    [
        ({"number": "RE-2026-99999"}, "BT-1"),
        ({"total": "9.999,00"}, "BT-112"),
        ({"iban": OTHER_IBAN}, "BT-84"),
    ],
)
def test_each_mismatch_blocks(invoice: ParsedInvoice, changed: dict[str, str], term: str) -> None:
    result = _check(invoice, text_pdf(_printed_lines(invoice, **changed)))

    assert result.status is CheckStatus.FAILED
    assert [mismatch["term"] for mismatch in result.evidence["mismatches"]] == [term]
    assert "fraud signal" in result.message


def test_an_iban_mismatch_names_the_printed_account(invoice: ParsedInvoice) -> None:
    result = _check(invoice, text_pdf(_printed_lines(invoice, iban=OTHER_IBAN)))

    [mismatch] = result.evidence["mismatches"]
    assert mismatch["pdf"] == [OTHER_IBAN.replace(" ", "")]


def test_a_second_account_beside_the_xml_iban_passes(invoice: ParsedInvoice) -> None:
    lines = [*_printed_lines(invoice), f"Weiteres Konto: {OTHER_IBAN}"]

    assert _check(invoice, text_pdf(lines)).status is CheckStatus.PASSED


def test_a_pdf_without_any_iban_is_not_compared_on_it(invoice: ParsedInvoice) -> None:
    result = _check(invoice, text_pdf(_printed_lines(invoice, iban="siehe Vertrag")))

    assert result.status is CheckStatus.PASSED
    assert result.evidence["compared"] == ["BT-1", "BT-112"]


def _blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(595, 842)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("pdf", [_blank_pdf(), b"%PDF-1.7 broken"])
def test_without_a_text_layer_it_is_not_checkable(invoice: ParsedInvoice, pdf: bytes) -> None:
    result = _check(invoice, pdf)

    assert result.status is CheckStatus.WARNING
    assert result.evidence == {"checkable": False}


def test_printed_ibans_reads_spaced_and_compact_forms() -> None:
    text = f"VAT DE999000050, IBAN {OTHER_IBAN} BIC X, or DE89370400440532013000."

    assert pdf_xml.printed_ibans(text) == ("DE89370400440532013000",)


def _pdf_xml_check(body: dict[str, Any]) -> list[dict[str, Any]]:
    return [check for check in body["checks"] if check["type"] == "pdf_xml"]


def test_an_uploaded_hybrid_with_another_printed_iban_is_blocked(
    client: TestClient,
    finished: FinishedInvoice,
    samples: dict[str, bytes],
    invoice: ParsedInvoice,
) -> None:
    pdf = generate_from_binary(
        text_pdf(_printed_lines(invoice, iban=OTHER_IBAN)),
        samples["cii_xrechnung"],
        check_xsd=False,
    )

    response = client.post("/invoices", files={"file": ("hybrid.pdf", pdf, "application/pdf")})
    body = finished(response.headers["location"])

    assert body["status"] == "blocked"
    [check] = _pdf_xml_check(body)
    assert check["status"] == "failed"


def test_an_xml_upload_has_no_pdf_check(
    client: TestClient, finished: FinishedInvoice, samples: dict[str, bytes]
) -> None:
    xml = samples["cii_xrechnung"]

    response = client.post("/invoices", files={"file": ("r.xml", xml, "application/xml")})
    body = finished(response.headers["location"])

    assert _pdf_xml_check(body) == []
