"""Credit notes (BT-3 = 381) in UBL and CII: reading and the checks that treat them differently."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from invoiceguard_api.checks import duplicate, po_match
from invoiceguard_api.checks.model import CheckContext, OtherInvoice, Validation
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import ParsedInvoice, read_invoice_xml


def test_reads_a_ubl_credit_note(samples: dict[str, bytes]) -> None:
    note = read_invoice_xml(samples["ubl_credit_note"])
    invoice = read_invoice_xml(samples["ubl_xrechnung"])

    assert (note.syntax, note.type_code, note.invoice_number) == ("ubl", "381", "GS-2026-0042")
    assert note.profile == "xrechnung"
    # The due date comes from the payment means; lines and quantities from the credit note's names.
    assert note.due_date == date(2026, 11, 19)
    assert note.lines == invoice.lines
    assert note.model_dump(exclude={"type_code", "invoice_number"}) == invoice.model_dump(
        exclude={"type_code", "invoice_number"}
    )


def test_reads_a_cii_credit_note(samples: dict[str, bytes]) -> None:
    xml = samples["cii_xrechnung"].replace(
        b"<ram:TypeCode>380</ram:TypeCode>", b"<ram:TypeCode>381</ram:TypeCode>"
    )

    assert read_invoice_xml(xml).type_code == "381"


def _context(invoice: ParsedInvoice, other_type: str | None = None) -> CheckContext:
    others: tuple[OtherInvoice, ...] = ()
    if other_type is not None:
        others = (
            OtherInvoice(
                id=uuid.uuid4(),
                invoice_number="2026-IT-0001",
                issue_date=invoice.issue_date,
                gross_total=Decimal(invoice.gross_total),
                status="approved",
                type_code=other_type,
            ),
        )
    return CheckContext(
        invoice=invoice,
        validation=Validation(outcome="accepted"),
        supplier=None,
        order=None,
        other_invoices=others,
    )


def test_a_credit_note_is_not_matched_to_an_order(samples: dict[str, bytes]) -> None:
    result = po_match.check(_context(read_invoice_xml(samples["ubl_credit_note"])))

    assert result.status is CheckStatus.SKIPPED
    assert result.evidence == {"order_reference": "PO-2026-0005"}


@pytest.mark.parametrize(
    ("other_type", "status"), [("380", CheckStatus.PASSED), ("381", CheckStatus.WARNING)]
)
def test_only_the_same_document_type_looks_like_a_duplicate(
    samples: dict[str, bytes], other_type: str, status: CheckStatus
) -> None:
    note = read_invoice_xml(samples["ubl_credit_note"])

    assert duplicate.check(_context(note, other_type)).status is status
