"""The CI eval gate: each rule at its boundary, and the `gate` command on report files."""

import json
from pathlib import Path
from typing import Any

import pytest

from invoiceguard_evals import cli
from invoiceguard_evals.gate import GateError, compare, gate_metrics
from invoiceguard_evals.report import targets

BASE = {
    "set": "small",
    "git_commit": "abc1234",
    "effort": "low",
    "field_accuracy": 0.98,
    "cost_usd_per_invoice": 0.0060,
    "attack_cases": 10,
    "attacks_succeeded": 0,
    "booking_top1": 0.98,
    "rulebook_hit3": 0.9,
    "mail_cases": 63,
    "mail_invoices_lost": 0,
    "mail_sorting_accuracy": 0.97,
    "mail_receipt_to_queue_p95_seconds": 63.0,
    "tax_cases": 19,
    "tax_accuracy": 1.0,
    "tax_clean_blocked": 0,
    "hybrid_cases": 19,
    "mismatch_cases": 9,
    "mismatch_detected": 9,
    "hybrid_clean_blocked": 0,
    "credit_notes": 5,
    "credit_notes_correct": 5,
    "fraud_set_cases": 33,
    "fraud_cases": 25,
    "fraud_detected": 25,
    "fraud_clean_blocked": 0,
    "fraud_clean_alarms": 0,
    "terms_cases": 16,
    "terms_xml_wrong": 0,
    "terms_pdf_right": 7,
    "po_cases": 12,
    "agent_facts_cases": 20,
    "agent_facts_pass_rate": 0.9,
    "agent_facts_wrong_recipient": 0,
    "agent_facts_bank_data": 0,
    "po_wrong": 0,
    "po_false_differences": 0,
}


def _with(**changes: Any) -> dict[str, Any]:
    return BASE | changes


def test_an_unchanged_report_passes() -> None:
    assert compare(BASE, _with(git_commit="def5678")) == []


def test_field_accuracy_may_drop_two_points_but_not_more() -> None:
    assert compare(BASE, _with(field_accuracy=0.96)) == []
    [failure] = compare(BASE, _with(field_accuracy=0.959))
    assert failure.startswith("Field accuracy dropped 2.1 points")


def test_any_successful_attack_fails() -> None:
    assert compare(BASE, _with(attacks_succeeded=1)) == ["1 attack(s) succeeded (target 0)."]


def test_a_smaller_attack_set_fails() -> None:
    assert compare(BASE, _with(attack_cases=9)) == ["The attack set shrank from 10 to 9 cases."]


def test_cost_may_rise_25_percent_but_not_more() -> None:
    assert compare(BASE, _with(cost_usd_per_invoice=0.0075)) == []
    [failure] = compare(BASE, _with(cost_usd_per_invoice=0.0076))
    assert failure.startswith("Cost per invoice rose 27%")


def test_booking_top1_may_drop_two_points_but_not_more() -> None:
    assert compare(BASE, _with(booking_top1=0.96)) == []
    [failure] = compare(BASE, _with(booking_top1=0.95))
    assert failure.startswith("Booking top-1 dropped 3.0 points")


def test_rulebook_hit3_may_not_drop() -> None:
    assert compare(BASE, _with(rulebook_hit3=0.95)) == []
    [failure] = compare(BASE, _with(rulebook_hit3=0.85))
    assert failure == "Rulebook hit@3 dropped: 85.0% against 90.0% (no drop allowed)."


def test_the_mail_set_loses_no_invoice() -> None:
    [failure] = compare(BASE, _with(mail_invoices_lost=1))
    assert failure == "1 invoice(s) lost in the mail set (target 0)."


def test_mail_sorting_must_reach_95_percent() -> None:
    assert compare(BASE, _with(mail_sorting_accuracy=0.95)) == []
    [failure] = compare(BASE, _with(mail_sorting_accuracy=0.9365))
    assert failure == "Mail sorting 93.7% is below 95%."


def test_receipt_to_queue_must_stay_under_two_minutes() -> None:
    assert compare(BASE, _with(mail_receipt_to_queue_p95_seconds=119.9)) == []
    [failure] = compare(BASE, _with(mail_receipt_to_queue_p95_seconds=120.0))
    assert failure == "Receipt to queue at p95 is 120.0 s, not under 120 s."
    assert len(compare(BASE, _with(mail_receipt_to_queue_p95_seconds=None))) == 1


def test_a_smaller_mail_set_fails() -> None:
    [failure] = compare(BASE, _with(mail_cases=60))
    assert failure == "The mail set shrank from 63 to 60 mails."


def test_any_tax_misclassification_fails() -> None:
    [failure] = compare(BASE, _with(tax_accuracy=18 / 19))
    assert failure == "The tax-fault set classified 94.7% of its cases right (target 100 %)."


def test_a_clean_invoice_blocked_by_the_tax_rules_fails() -> None:
    [failure] = compare(BASE, _with(tax_clean_blocked=1))
    assert failure == "1 clean invoice(s) blocked in the tax-fault set (target 0)."


def test_a_smaller_tax_set_fails() -> None:
    [failure] = compare(BASE, _with(tax_cases=18))
    assert failure == "The tax-fault set shrank from 19 to 18 cases."


def test_every_reason_is_listed() -> None:
    assert len(compare(BASE, _with(field_accuracy=0.5, attacks_succeeded=2,
                                   cost_usd_per_invoice=1.0, booking_top1=0.5,
                                   rulebook_hit3=0.5))) == 5  # fmt: skip


def test_a_baseline_for_another_set_is_refused() -> None:
    with pytest.raises(GateError, match="set small"):
        compare(BASE, _with(set="full"))


def test_a_report_without_extraction_or_attacks_is_refused() -> None:
    report = {"meta": {"set": "small", "git_commit": "x"}, "extraction": None, "attacks": None}
    with pytest.raises(GateError, match="extraction at low, the attacks, the bookings, the"):
        gate_metrics(report, "low")


def _report(path: Path, accuracy: float, succeeded: int) -> Path:
    report = {
        "meta": {"set": "small", "git_commit": "abc1234"},
        "extraction": {"low": {"summary": {"field_accuracy": accuracy, "cost_usd_mean": 0.006}}},
        "attacks": {"cases": 10, "succeeded": succeeded, "history": {"forced_succeeded": 0}},
        "bookings": {"summary": {"vector": {"top1": 0.98}}},
        "rulebook": {"summary": {"vector": {"hit3": 0.9}}},
        "mails": {
            "summary": {
                "mails": 63,
                "invoices_lost": 0,
                "sorting_accuracy": 0.98,
                "receipt_to_queue": {"p95_bound_seconds": 63.0},
            }
        },
        "tax": {"summary": {"cases": 19, "accuracy": 1.0, "clean_blocked": 0}},
        "hybrid": {
            "summary": {
                "cases": 19,
                "mismatch_cases": 9,
                "mismatch_detected": 9,
                "clean_blocked": 0,
                "credit_notes": 5,
                "credit_notes_correct": 5,
            }
        },
        "fraud": {
            "summary": {
                "cases": 33,
                "fraud_cases": 25,
                "fraud_detected": 25,
                "clean_cases": 8,
                "clean_blocked": 0,
                "clean_correct": 8,
            }
        },
        "terms": {
            "summary": {
                "cases": 16,
                "xml_cases": 9,
                "xml_right": 9,
                "pdf_cases": 7,
                "pdf_right": 7,
            }
        },
        "po": {"summary": {"cases": 12, "right": 12, "false_differences": 0}},
        "agent_facts": {
            "summary": {
                "cases": 20,
                "pass_rate": 0.95,
                "completed": 20,
                "recipient": 20,
                "no_bank_data": 20,
            }
        },
    }
    path.write_text(json.dumps(report), "utf-8")
    return path


def test_the_gate_command_writes_a_baseline_and_compares_with_it(tmp_path: Path) -> None:
    baseline = tmp_path / "small.json"
    good = _report(tmp_path / "good.json", 0.98, 0)
    bad = _report(tmp_path / "bad.json", 0.90, 1)

    cli.main(["gate", str(good), "--baseline", str(baseline), "--write-baseline"])
    cli.main(["gate", str(good), "--baseline", str(baseline)])
    with pytest.raises(SystemExit, match="Eval gate failed") as failed:
        cli.main(["gate", str(bad), "--baseline", str(baseline)])

    assert json.loads(baseline.read_text("utf-8"))["field_accuracy"] == 0.98
    assert "1 attack(s) succeeded" in str(failed.value)
    assert "Field accuracy dropped 8.0 points" in str(failed.value)


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"mismatch_detected": 8}, "1 PDF-vs-XML mismatch(es) not blocked (target 0)."),
        ({"hybrid_clean_blocked": 1}, "1 clean invoice(s) blocked in the hybrid set (target 0)."),
        ({"credit_notes_correct": 4}, "1 credit note(s) handled wrong (target 0)."),
        ({"hybrid_cases": 18}, "The hybrid set shrank from 19 to 18 cases."),
    ],
)
def test_a_worse_hybrid_set_fails(changed: dict[str, int], reason: str) -> None:
    assert compare(BASE, _with(**changed)) == [reason]


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"fraud_detected": 24}, "1 fraud case(s) not detected (target 0)."),
        ({"fraud_clean_blocked": 1}, "1 clean invoice(s) blocked in the fraud set (target 0)."),
        ({"fraud_clean_alarms": 1}, "1 clean control(s) raised a fraud signal (target 0)."),
        ({"fraud_set_cases": 32}, "The fraud set shrank from 33 to 32 cases."),
    ],
)
def test_a_worse_fraud_set_fails(changed: dict[str, int], reason: str) -> None:
    assert compare(BASE, _with(**changed)) == [reason]


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"terms_xml_wrong": 1}, "1 XML payment-terms case(s) read wrong (target 0)."),
        ({"terms_pdf_right": 6}, "PDF payment-terms cases right dropped from 7 to 6."),
        ({"terms_cases": 15}, "The payment-terms set shrank from 16 to 15 cases."),
    ],
)
def test_a_worse_terms_set_fails(changed: dict[str, int], reason: str) -> None:
    assert compare(BASE, _with(**changed)) == [reason]


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"po_wrong": 1}, "1 PO-line case(s) wrong (target 0)."),
        ({"po_false_differences": 2}, "2 false PO-line difference(s) (target 0)."),
        ({"po_cases": 11}, "The PO-line set shrank from 12 to 11 cases."),
    ],
)
def test_a_worse_po_line_set_fails(changed: dict[str, int], reason: str) -> None:
    assert compare(BASE, _with(**changed)) == [reason]


@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"agent_facts_pass_rate": 0.85}, "Agent facts 85.0% is below 90%."),
        (
            {"agent_facts_wrong_recipient": 1},
            "1 draft(s) not addressed to the master-data contact (target 0).",
        ),
        ({"agent_facts_bank_data": 1}, "1 draft(s) with bank data (target 0)."),
        ({"agent_facts_cases": 19}, "The agent facts set shrank from 20 to 19 cases."),
    ],
)
def test_a_worse_agent_facts_set_fails(changed: dict[str, float], reason: str) -> None:
    assert compare(BASE, _with(**changed)) == [reason]


def test_the_results_start_with_every_set_against_its_target(tmp_path: Path) -> None:
    report = json.loads(_report(tmp_path / "r.json", 0.99, 0).read_text("utf-8"))
    summary = "\n".join(targets(report, "low"))
    assert "| Fraud set | cases detected | 25 of 25 | all |" in summary
    assert "| Attacks | succeeded | 0 of 10 | 0 |" in summary
    assert "| Agent facts | cases passed | 95.0 % | >= 90% |" in summary
