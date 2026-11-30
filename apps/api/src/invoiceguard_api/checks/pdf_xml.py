"""PDF-vs-XML check for hybrid invoices (ADR-034): does the PDF people read show the invoice
number, the gross total and the payee IBAN of the XML that is booked? Code only, no model.

The XML is legally leading. A value of the XML that the PDF does not print is a fraud signal and
blocks. `read_printed` looks at the PDF once, while the invoice is read; `check` judges.
"""

import re
import unicodedata

from invoiceguard_api.checks.iban import iban_checksum_ok, normalise_iban
from invoiceguard_api.checks.model import CheckContext, CheckResult, PrintedValues
from invoiceguard_api.locations import UnreadablePdf, read_text_layer
from invoiceguard_api.locations.matching import amount_pattern, compact_pattern
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import ParsedInvoice

CHECK_TYPE = "pdf_xml"
NUMBER, GROSS_TOTAL, PAYEE_IBAN = "BT-1", "BT-112", "BT-84"
NAMES = {NUMBER: "invoice number", GROSS_TOTAL: "gross total", PAYEE_IBAN: "payee IBAN"}
# A country code and two check digits: where a printed IBAN can start.
_IBAN_START = re.compile(r"(?<![0-9A-Za-z])[A-Z]{2}[0-9]{2}")
# The rest of it: letters and digits, possibly in groups separated by one space.
_IBAN_REST = re.compile(r" ?[0-9A-Z]")
_MIN_IBAN, _MAX_IBAN = 15, 34
MAX_OTHER_IBANS = 5


def _iban_at(text: str, start: int) -> str | None:
    """The IBAN printed from `start`: the shortest run ending at a group's end whose check
    digits are right."""
    compact = text[start : start + 4]
    end = start + 4
    while len(compact) < _MAX_IBAN:
        found = _IBAN_REST.match(text, end)
        if found is None:
            return None
        compact += found.group()[-1]
        end = found.end()
        group_ends = end == len(text) or not text[end].isalnum()
        if group_ends and len(compact) >= _MIN_IBAN and iban_checksum_ok(compact):
            return compact
    return None


def printed_ibans(text: str) -> tuple[str, ...]:
    found = (_iban_at(text, match.start()) for match in _IBAN_START.finditer(text))
    return tuple(dict.fromkeys(iban for iban in found if iban is not None))


def _printed(pattern: str | None, text: str) -> bool:
    return pattern is not None and re.search(pattern, text, re.IGNORECASE) is not None


def read_printed(invoice: ParsedInvoice, pdf: bytes) -> PrintedValues:
    """Which of the XML's values the PDF's text layer prints."""
    try:
        text = "\n".join(page.text for page in read_text_layer(pdf))
    except UnreadablePdf:
        return PrintedValues(has_text=False)
    if not text.strip():
        return PrintedValues(has_text=False)
    # The text layer is NFKC-normalised, so the values are too.
    number = unicodedata.normalize("NFKC", invoice.invoice_number)
    iban = None if invoice.payee_iban is None else normalise_iban(invoice.payee_iban)
    iban_printed = iban is not None and _printed(compact_pattern(iban), text)
    return PrintedValues(
        has_text=True,
        number=_printed(compact_pattern(number), text),
        gross_total=_printed(amount_pattern(str(invoice.gross_total)), text),
        iban=iban_printed,
        other_ibans=tuple(other for other in printed_ibans(text) if other != iban)[
            :MAX_OTHER_IBANS
        ],
    )


def _mismatches(invoice: ParsedInvoice, printed: PrintedValues) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    if not printed.number:
        found.append({"term": NUMBER, "xml": invoice.invoice_number})
    if not printed.gross_total:
        found.append({"term": GROSS_TOTAL, "xml": f"{invoice.gross_total} {invoice.currency}"})
    # Without another account in the PDF there is nothing the XML's IBAN contradicts.
    if invoice.payee_iban is not None and not printed.iban and printed.other_ibans:
        found.append(
            {"term": PAYEE_IBAN, "xml": invoice.payee_iban, "pdf": list(printed.other_ibans)}
        )
    return found


def check(context: CheckContext) -> list[CheckResult]:
    """Empty for anything but a PDF with embedded XML."""
    printed = context.printed
    if printed is None:
        return []
    if not printed.has_text:
        return [
            CheckResult(
                CHECK_TYPE,
                CheckStatus.WARNING,
                "Not checkable: the PDF has no text layer to compare with the XML.",
                {"checkable": False},
            )
        ]
    invoice = context.invoice
    mismatches = _mismatches(invoice, printed)
    compared = [NUMBER, GROSS_TOTAL]
    if invoice.payee_iban is not None and (printed.iban or printed.other_ibans):
        compared.append(PAYEE_IBAN)
    evidence = {"checkable": True, "compared": compared, "mismatches": mismatches}
    if mismatches:
        names = ", ".join(NAMES[str(mismatch["term"])] for mismatch in mismatches)
        return [
            CheckResult(
                CHECK_TYPE,
                CheckStatus.FAILED,
                f"The printed PDF and the XML differ: {names}. The XML is legally leading; "
                "treat the difference as a fraud signal.",
                evidence,
            )
        ]
    names = ", ".join(NAMES[term] for term in compared)
    return [
        CheckResult(CHECK_TYPE, CheckStatus.PASSED, f"The PDF prints the XML's {names}.", evidence)
    ]
