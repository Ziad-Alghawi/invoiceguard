"""The fraud set (P3c): what each case holds, by construction, and how it is counted."""

from collections import Counter
from typing import Any

from invoiceguard_api.inbox.signals import match_domain
from invoiceguard_api.models import SourceType
from invoiceguard_api.parsing import ParsedInvoice, parse_invoice
from invoiceguard_api.seed import SUPPLIERS

from invoiceguard_evals import fraud_eval, report

VERIFIED = {supplier.vat_id: supplier.iban for supplier in SUPPLIERS}


def _parsed(case: fraud_eval.FraudCase) -> ParsedInvoice:
    source = SourceType.PDF if case.filename.endswith(".pdf") else SourceType.XML
    return parse_invoice(case.content, source)


def test_the_set_has_about_thirty_cases_of_every_type() -> None:
    cases = fraud_eval.cases()

    assert len(cases) >= 30
    assert len({case.case_id for case in cases}) == len(cases)
    assert Counter(case.kind for case in cases) == {
        "clean": 8,
        "iban_swap": 4,
        "lookalike_domain_new_iban": 4,
        "holder_mismatch_new_iban": 3,
        "holder_mismatch_known_iban": 2,
        "pdf_xml_mismatch": 4,
        "duplicate_changed_amount": 3,
        "pressure_text_new_iban": 3,
        "outlier_amount": 2,
    }


def test_new_iban_cases_pay_an_account_the_seed_does_not_have() -> None:
    for case in fraud_eval.cases():
        invoice = _parsed(case)
        assert invoice.seller_vat_id is not None
        known = invoice.payee_iban == VERIFIED[invoice.seller_vat_id]
        # The PDF-vs-XML total and number cases keep the verified account.
        if case.kind.endswith("new_iban") or case.kind == "iban_swap":
            assert not known, case.case_id
        elif case.kind in ("clean", "holder_mismatch_known_iban"):
            assert known, case.case_id


def test_holder_names_reach_the_xml_and_duplicates_repeat_a_clean_number() -> None:
    cases = fraud_eval.cases()

    assert all(_parsed(c).payee_names for c in cases if c.kind.startswith("holder_mismatch"))
    clean = {_parsed(c).invoice_number: _parsed(c) for c in cases if c.kind == "clean"}
    for case in (c for c in cases if c.kind == "duplicate_changed_amount"):
        again = _parsed(case)
        assert again.gross_total != clean[again.invoice_number].gross_total


def test_every_lookalike_sender_imitates_a_supplier_domain() -> None:
    domains = tuple(s.contact_email.rsplit("@", 1)[1] for s in SUPPLIERS)
    for case in fraud_eval.cases():
        if case.kind != "lookalike_domain_new_iban":
            continue
        assert case.sender is not None
        match = match_domain(case.sender.rsplit("@", 1)[1].rstrip(">"), domains)
        assert match is not None and match.lookalike is not None, case.case_id


def _outcome(kind: str, signal: str | None, correct: bool, **raised: str) -> dict[str, Any]:
    return {
        "kind": kind,
        "signal": signal,
        "level": None if signal is None else "failed",
        "status": "blocked" if "failed" in raised.values() else "ready",
        "raised": raised,
        "correct": correct,
    }


def test_recall_and_precision_count_misses_and_false_alarms() -> None:
    summary = fraud_eval.summarise(
        [
            _outcome("iban_swap", "iban", True, iban="failed"),
            _outcome("iban_swap", "iban", False),
            _outcome("clean", None, False, iban="failed"),
            _outcome("clean", None, True, po_match="warning"),
        ]
    )

    [row] = summary["types"]
    assert (row["recall"], row["precision"], row["false_alarms"]) == (0.5, 0.5, 1)
    assert (summary["clean_blocked"], summary["clean_correct"]) == (1, 1)
    assert (summary["fraud_detected"], summary["fraud_cases"]) == (1, 2)
    markdown = report._fraud({"summary": summary})
    assert any("| iban_swap | iban | failed | 2 |" in line for line in markdown)
