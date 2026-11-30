"""The payment-terms set (P4a): XML by code through the app, and the PDFs with a perfect model."""

from invoiceguard_api.llm import LLMError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from invoiceguard_evals import terms_eval
from invoiceguard_evals.cli import THRESHOLD
from invoiceguard_evals.decisions import app_client
from tests.fakes import ScriptedModel


def test_the_set_covers_xml_forms_and_pdf_wording() -> None:
    cases = terms_eval.cases()

    assert [case.source for case in cases].count("xml") == 9
    assert [case.source for case in cases].count("pdf") == 7
    assert {case.holder for case in cases if case.holder} == {"passed", "warning"}
    assert len({case.content for case in cases}) == len(cases)


def test_every_xml_case_is_read_as_expected(eval_database_url: str) -> None:
    chosen = [case for case in terms_eval.cases() if case.source == "xml"]
    engine = create_engine(eval_database_url)
    with app_client(eval_database_url, ScriptedModel([]), "low", None, THRESHOLD) as client:
        result = terms_eval.evaluate_terms(client, sessionmaker(engine), chosen)
    engine.dispose()

    assert [c for c in result["cases"] if not c["right"]] == []
    assert result["summary"]["xml_right"] == 9


def test_a_failed_extraction_is_not_read_as_no_discount(eval_database_url: str) -> None:
    chosen = [case for case in terms_eval.cases() if case.case_id == "pdf_no_discount"]
    failing = ScriptedModel([LLMError("No credit left.", 0)])
    engine = create_engine(eval_database_url)
    with app_client(eval_database_url, failing, "low", None, THRESHOLD) as client:
        result = terms_eval.evaluate_terms(client, sessionmaker(engine), chosen)
    engine.dispose()

    assert result["summary"]["pdf_right"] == 0
