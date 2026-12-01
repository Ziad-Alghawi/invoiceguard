"""The PO-line set (P4c): every case through the app, by code."""

from invoiceguard_evals import po_eval
from invoiceguard_evals.cli import THRESHOLD
from invoiceguard_evals.decisions import app_client
from tests.fakes import ScriptedModel


def test_every_case_is_right_and_no_difference_is_false(eval_database_url: str) -> None:
    with app_client(eval_database_url, ScriptedModel([]), "low", None, THRESHOLD) as client:
        result = po_eval.evaluate_po(client, po_eval.cases())

    assert [case for case in result["cases"] if not case["right"]] == []
    assert result["summary"]["false_differences"] == 0
    assert result["summary"]["cases"] == 12
