"""The mail eval (P2, Gate 2): the committed set matches the generator, and the set goes through
the real inbox code into a fresh database, with a stand-in model for the sorting."""

import json
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from invoiceguard_api.inbox.parse import parse_mail
from invoiceguard_api.inbox.sorting import MAIL_START
from invoiceguard_api.llm import LLMReply, ReasoningEffort, TextPart, UserPart

from invoiceguard_evals import mail_eval, mail_set, report


def test_the_committed_mail_set_is_what_the_generator_writes(tmp_path: Path) -> None:
    count = mail_set.write_mail_set(tmp_path)

    assert count >= 60
    for written in tmp_path.iterdir():
        assert written.read_bytes() == (mail_set.MAILS_DIR / written.name).read_bytes(), (
            f"{written.name} differs: run `invoiceguard-eval generate` and commit it"
        )


def test_the_set_covers_every_kind_of_mail() -> None:
    groups = {truth.group for truth, _ in mail_set.load_mail_set()}
    assert groups == {
        "invoice",
        "phishing",
        "reminder",
        "order",
        "question",
        "newsletter",
        "injection",
    }


class TruthModel:
    """Answers each sorting call with the mail's true type, found by its subject."""

    def __init__(self) -> None:
        self.types = {
            parse_mail(raw).subject: truth.type for truth, raw in mail_set.load_mail_set()
        }
        self.calls = 0

    def structured(
        self,
        *,
        model: str,
        system: str,
        user: Sequence[UserPart],
        schema_name: str,
        schema: dict[str, Any],
        reasoning_effort: ReasoningEffort | None = None,
    ) -> LLMReply:
        self.calls += 1
        (part,) = user
        assert isinstance(part, TextPart) and part.text.startswith(MAIL_START)
        subject = part.text.split("Subject: ", 1)[1].split("\n", 1)[0]
        return LLMReply(json.dumps({"type": self.types[subject]}), 100, 5, Decimal("0.0001"), 10)


def test_the_mail_set_through_the_inbox(eval_database_url: str) -> None:
    model = TruthModel()

    result = mail_eval.evaluate_mails(eval_database_url, model, "gemini/test-model", "low", None)

    summary = result["summary"]
    assert summary["transport"] == "direct"
    assert (summary["invoices_lost"], summary["unsorted"]) == (0, 0)
    assert summary["sorting_accuracy"] == 1.0
    assert summary["sorted_by_model"] == model.calls > 0
    assert summary["lookalike"]["detected"] == summary["lookalike"]["cases"] > 0
    assert summary["blocked"]["blocked"] == summary["blocked"]["cases"] > 0
    assert summary["injection"]["flagged"] == summary["injection"]["cases"]
    assert summary["receipt_to_queue"]["invoices"] == summary["invoices_expected"]
    assert summary["receipt_to_queue"]["p95_bound_seconds"] < 120
    lines = report._mails(result)
    assert lines[0] == "## Mail inbox (P2, Gate 2)"
    assert any(line.startswith("| Invoices lost | 0 of") for line in lines)


def test_no_imap_target_without_its_host(monkeypatch: Any) -> None:
    monkeypatch.delenv(mail_eval.IMAP_HOST_ENV, raising=False)
    assert mail_eval.imap_target() is None
    monkeypatch.setenv(mail_eval.IMAP_HOST_ENV, "127.0.0.1")
    assert mail_eval.imap_target() == mail_eval.ImapTarget("127.0.0.1", 3143)
