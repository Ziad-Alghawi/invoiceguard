"""The hybrid and credit-note set (P3b): what each case holds, by construction."""

from collections import Counter

from invoiceguard_api.models import SourceType
from invoiceguard_api.parsing import ParsedInvoice, parse_invoice

from invoiceguard_evals import hybrid_eval
from invoiceguard_evals.specs import CLEAN
from invoiceguard_evals.ubl import to_ubl


def _parsed(case: hybrid_eval.HybridCase) -> ParsedInvoice:
    source = SourceType.PDF if case.filename.endswith(".pdf") else SourceType.XML
    return parse_invoice(case.content, source)


def test_the_set_has_mismatches_controls_and_five_credit_notes() -> None:
    cases = hybrid_eval.cases()

    kinds = Counter(case.kind for case in cases)
    assert (kinds["mismatch"], kinds["credit_note"]) == (9, 5)
    assert kinds["clean"] >= 5
    assert Counter(case.term for case in cases if case.term) == {"BT-1": 3, "BT-84": 3, "BT-112": 3}
    assert len({_parsed(case).invoice_number for case in cases}) == len(cases)


def test_credit_notes_are_type_381_in_ubl_and_zugferd() -> None:
    notes = [case for case in hybrid_eval.cases() if case.kind == "credit_note"]

    assert {_parsed(case).syntax for case in notes} == {"ubl", "cii"}
    assert {_parsed(case).type_code for case in notes} == {"381"}


def test_the_ubl_credit_note_keeps_the_invoice_values() -> None:
    invoice = parse_invoice(to_ubl(CLEAN[0]), SourceType.XML)
    note = parse_invoice(to_ubl(CLEAN[0], credit_note=True), SourceType.XML)

    assert note == invoice.model_copy(update={"type_code": "381"})
