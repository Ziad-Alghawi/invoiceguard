"""Profile detection from the guideline ID and what it means for the checks (ADR-034)."""

import pytest

from invoiceguard_api.checks import kosit, tax
from invoiceguard_api.checks.model import CheckContext, Validation
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import ParsedInvoice, Profile, detect_profile, read_invoice_xml

CEN = "urn:cen.eu:en16931:2017"


@pytest.mark.parametrize(
    ("guideline", "profile"),
    [
        ("urn:factur-x.eu:1p0:minimum", "minimum"),
        ("urn:zugferd.de:2p0:minimum", "minimum"),
        ("urn:factur-x.eu:1p0:basicwl", "basic_wl"),
        (f"{CEN}#compliant#urn:factur-x.eu:1p0:basic", "basic"),
        (f"{CEN}#compliant#urn:zugferd.de:2p0:basic", "basic"),
        (CEN, "en16931"),
        (f"  {CEN}\n", "en16931"),
        (f"{CEN}#conformant#urn:factur-x.eu:1p0:extended", "extended"),
        (f"{CEN}#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0", "xrechnung"),
        (f"{CEN}#compliant#urn:xoev-de:kosit:standard:xrechnung_2.3", "xrechnung"),
        ("urn:example:other", None),
        (None, None),
    ],
)
def test_the_guideline_id_names_the_profile(guideline: str | None, profile: str | None) -> None:
    assert detect_profile(guideline) == profile


@pytest.mark.parametrize(
    ("sample", "profile"),
    [
        ("zugferd2_minimum", "minimum"),
        ("zugferd2_basicwl", "basic_wl"),
        ("zugferd2_basic", "basic"),
        ("zugferd2_extended", "extended"),
        ("cii_xrechnung", "xrechnung"),
        ("ubl_xrechnung", "xrechnung"),
    ],
)
def test_the_readers_detect_the_profile(
    samples: dict[str, bytes], sample: str, profile: Profile
) -> None:
    assert read_invoice_xml(samples[sample]).profile == profile


def _context(invoice: ParsedInvoice) -> CheckContext:
    return CheckContext(
        invoice=invoice,
        validation=Validation(outcome="accepted", scenario="a scenario"),
        supplier=None,
        order=None,
        other_invoices=(),
    )


@pytest.mark.parametrize("sample", ["zugferd2_minimum", "zugferd2_basicwl"])
def test_minimum_and_basic_wl_are_a_format_error(samples: dict[str, bytes], sample: str) -> None:
    context = _context(read_invoice_xml(samples[sample]))

    result = tax.check(context)

    first = result.evidence["findings"][0]
    assert (first["item"], first["error_class"]) == ("profile", "format")
    assert "Format error: not a valid e-invoice" in result.message
    # No lines, so a required detail is missing as well.
    assert result.status is CheckStatus.FAILED
    assert kosit.check(context).status is CheckStatus.WARNING


@pytest.mark.parametrize("sample", ["zugferd2_basic", "zugferd2_extended"])
def test_profiles_with_lines_have_no_format_error(samples: dict[str, bytes], sample: str) -> None:
    context = _context(read_invoice_xml(samples[sample]))

    result = tax.check(context)

    assert result.status is CheckStatus.PASSED
    assert result.evidence["findings"] == []
    assert result.evidence["profile"] in ("basic", "extended")
    assert kosit.check(context).status is CheckStatus.PASSED
