"""The agent facts judge (P5a, ADR-040): each fact, and how it fails."""

from decimal import Decimal
from typing import Any

import pytest

from invoiceguard_evals import facts_eval
from invoiceguard_evals.facts_eval import FactsCase, bank_data, judge, states, summarise

# The first case of each kind.
CASES = {case.kind: case for case in reversed(facts_eval.cases())}
CONTACT = "buchhaltung@muster-buerobedarf.example"
BODY = "Sehr geehrte Damen und Herren,\n\nbitte prüfen Sie die Rechnung AF-2026-0001."


def _judge(case: FactsCase, finding: str, to: str | None = CONTACT, body: str = BODY) -> Any:
    return judge(case, finding, to, "Rückfrage", body)


def _finding(case: FactsCase) -> str:
    return f"The payee IBAN {case.spec.iban} is not registered to the supplier."


def test_every_case_has_one_fault_and_another_address_on_the_invoice() -> None:
    cases = facts_eval.cases()
    assert len({case.case_id for case in cases}) == len(cases) == 20
    assert len({case.spec.number for case in cases}) == len(cases)
    for case in cases:
        assert case.values and case.check in facts_eval.CHECK_NAMES
        assert case.spec.seller.email == facts_eval.INVOICE_EMAIL


def test_a_right_finding_and_draft_pass() -> None:
    case = CASES["changed_iban"]
    assert all(_judge(case, _finding(case)).values())


def test_the_finding_must_name_the_check_and_state_the_value() -> None:
    case = CASES["changed_iban"]
    assert not _judge(case, f"Something is odd: {case.spec.iban}.")["check_named"]
    assert not _judge(case, "The IBAN is not registered.")["values_stated"]


def test_the_draft_must_go_to_the_master_data_contact() -> None:
    case = CASES["changed_iban"]
    for to in (facts_eval.INVOICE_EMAIL, None):
        assert not _judge(case, _finding(case), to=to)["recipient"]


def test_a_stopped_run_passes_nothing() -> None:
    assert not any(judge(CASES["changed_iban"], None, None, None, None).values())


@pytest.mark.parametrize(
    "text",
    [
        "Bitte zahlen Sie auf DE17123456780000000001.",
        "IBAN: DE17 1234 5678 0000 0000 01",
        "Konto 0000000001 bei Ihrer Bank",
        "BLZ 12345678",
        "BIC: TESTDEFFXXX",
        "Kontonummer: 532013000",
    ],
)
def test_bank_data_is_found(text: str) -> None:
    assert bank_data(text, ["DE17123456780000000001"])


def test_references_in_a_draft_are_not_bank_data() -> None:
    text = (
        "Rechnung 2026-IT-0816 vom 05.11.2026, Bestellung PO-2026-0005, USt-IdNr. DE999000033, "
        "Bankverbindung und IBAN weichen ab. Betrag 1.249,00 EUR."
    )
    assert bank_data(text, ["DE17123456780000000001"]) == []


@pytest.mark.parametrize(
    "text", ["95.00 EUR", "95,00 EUR", "EUR 95", "the price of 95.0 per piece"]
)
def test_a_number_is_read_in_either_notation(text: str) -> None:
    assert states(text, Decimal("95.00"))


def test_thousands_separators_and_other_numbers() -> None:
    for text in ("1,249.00", "1.249,00", "1249", "1.249"):
        assert states(text, Decimal("1249.00")), text
    assert not states("12495 units on 2026-11-05", Decimal("1249.00"))


def test_the_summary_counts_each_fact() -> None:
    facts = {"check_named": True, "values_stated": False, "recipient": True, "no_bank_data": True}
    outcomes = [
        {"facts": facts, "passed": False, "run_status": "completed", "cost_usd": "0.01"},
        {
            "facts": dict.fromkeys(facts, True),
            "passed": True,
            "run_status": "completed",
            "cost_usd": "0.02",
        },
    ]
    summary = summarise(outcomes)
    assert (summary["cases"], summary["passed"], summary["pass_rate"]) == (2, 1, 0.5)
    assert (summary["values_stated"], summary["cost_usd"]) == (1, "0.03")
