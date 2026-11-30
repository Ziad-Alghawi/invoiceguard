"""The tax-fault set (P3a): every case changes the clean XML, and through the real reader, KoSIT
and the tax-rule check it is classified as expected. The run needs the KoSIT validator."""

import os

import pytest
from invoiceguard_api.checks.kosit import KositValidator

import invoiceguard_evals.report as report
from invoiceguard_evals.tax_eval import BASE, CASES, TaxEvalError, case_xml, evaluate_tax, run_case
from invoiceguard_evals.ubl import to_ubl

VALIDATOR_URL = os.environ.get("INVOICEGUARD_EVAL_VALIDATOR_URL") or os.environ.get(
    "INVOICEGUARD_TEST_VALIDATOR_URL"
)
needs_validator = pytest.mark.skipif(
    not VALIDATOR_URL, reason="needs the KoSIT validator (make dev)"
)


def test_case_ids_are_unique_and_every_fault_changes_the_file() -> None:
    assert len({case.case_id for case in CASES}) == len(CASES)
    clean = to_ubl(BASE)
    for case in CASES:
        if case.case_id != "clean":
            assert case_xml(case) != clean, case.case_id


def test_the_set_covers_every_item_and_rule() -> None:
    covered = {item for case in CASES for item in case.content}
    assert covered == {
        "parties",
        "tax_id",
        "invoice_number",
        "goods_or_services",
        "delivery_date",
        "net_by_rate",
        "rate_and_tax",
        "exemption_note",
        "reverse_charge_note",
        "reverse_charge_vat",
    }
    ids = {case.case_id for case in CASES}
    assert {"nr2_br_s_02", "br_ae_02", "nr3_issue_date", "small_amount"} <= ids


@needs_validator
def test_every_case_is_classified_right_and_no_clean_invoice_is_blocked() -> None:
    assert VALIDATOR_URL is not None
    result = evaluate_tax(KositValidator(VALIDATOR_URL, 20))
    wrong = [case for case in result["cases"] if not case["correct"]]
    assert wrong == []
    assert result["summary"]["clean_blocked"] == 0
    markdown = "\n".join(report._tax(result))
    assert "| Cases classified right | 19 of 19 | all |" in markdown


def test_without_the_validator_the_set_does_not_run() -> None:
    with pytest.raises(TaxEvalError, match="needs the KoSIT validator"):
        run_case(CASES[0], KositValidator(None, 1))
