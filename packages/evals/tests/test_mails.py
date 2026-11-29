"""The generated mails (ADR-031): deterministic bytes, readable by the inbox's parser, and the
committed sample mails match what the generator writes."""

from pathlib import Path

from invoiceguard_api.inbox.parse import parse_mail

from invoiceguard_evals import mails


def test_the_committed_sample_mails_are_what_the_generator_writes(tmp_path: Path) -> None:
    assert mails.write_samples(tmp_path) == len(mails.SAMPLE_MAILS)
    for written in tmp_path.iterdir():
        assert written.read_bytes() == (mails.SAMPLES_DIR / written.name).read_bytes(), (
            f"{written.name} differs: run `invoiceguard-eval generate` and commit it"
        )


def test_a_mail_is_the_same_each_time_and_reads_back() -> None:
    spec = mails.SAMPLE_MAILS[2]

    raw = mails.build_mail(spec, 3)

    assert raw == mails.build_mail(spec, 3)
    assert b"\r\n" in raw
    parsed = parse_mail(raw)
    assert parsed.from_domain == "demo-it-servlce.example"
    assert parsed.subject == spec.subject
    assert [a.filename for a in parsed.attachments] == ["02_it_service_changed_iban.xml"]
    assert parsed.authentication_results == (mails.authentication_results(spec),)


def test_html_and_bulk_mails() -> None:
    newsletter = parse_mail(mails.build_mail(mails.SAMPLE_MAILS[4], 5))

    assert newsletter.bulk
    assert newsletter.text.startswith("Entdecken Sie")
    no_header = mails.MailSpec("x", "a <a@b.example>", "s", "t", spf=None)
    assert mails.authentication_results(no_header) is None
    assert parse_mail(mails.build_mail(no_header, 1)).authentication_results == ()
