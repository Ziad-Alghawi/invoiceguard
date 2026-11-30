"""The account holder name check (ADR-035): name normalisation, warning on a verified IBAN,
failure together with an IBAN problem, and the XML terms it reads."""

import uuid
from datetime import date

import pytest

from invoiceguard_api.checks import iban, payee_name
from invoiceguard_api.checks.model import (
    CheckContext,
    CheckResult,
    KnownSupplier,
    Validation,
    VerifiedIban,
)
from invoiceguard_api.models import CheckStatus
from invoiceguard_api.parsing import ParsedInvoice, read_invoice_xml

# Valid check digits, made-up accounts.
VERIFIED_IBAN = "DE17123456780000000001"
OTHER_IBAN = "DE89370400440532013000"


@pytest.mark.parametrize(
    ("written", "registered"),
    [
        ("MUSTER BÜROBEDARF GMBH", "Muster Bürobedarf GmbH"),
        ("Muster Buerobedarf", "Muster Bürobedarf GmbH"),
        ("Muster Bürobedarf G.m.b.H.", "Muster Bürobedarf GmbH"),
        ("Exempel Druck und Medien GmbH & Co. KG", "Exempel Druck & Medien GmbH"),
        ("Beispiel-Logistik SE", "Beispiel Logistik AG"),
        ("Straßenbau UG (haftungsbeschränkt)", "Strassenbau"),
    ],
)
def test_the_same_company_written_differently_matches(written: str, registered: str) -> None:
    assert payee_name.normalise_name(written) == payee_name.normalise_name(registered)


@pytest.mark.parametrize(
    "other", ["Max Mustermann", "Muster Bürobedarf Zahlungsdienste GmbH", "GmbH"]
)
def test_another_name_does_not_match(other: str) -> None:
    assert payee_name.normalise_name(other) != payee_name.normalise_name("Muster Bürobedarf GmbH")


@pytest.fixture
def invoice(samples: dict[str, bytes]) -> ParsedInvoice:
    return read_invoice_xml(samples["ubl_xrechnung"])


def _results(
    invoice: ParsedInvoice, names: tuple[str, ...], payee_iban: str | None, known: bool = True
) -> list[CheckResult]:
    verified = VerifiedIban(VERIFIED_IBAN, date(2025, 1, 1), "test")
    supplier = KnownSupplier(uuid.uuid4(), "Muster Bürobedarf GmbH", "DE999000017", (verified,))
    changed = {"payee_iban": payee_iban, "payee_names": tuple(("BT-85", n) for n in names)}
    context = CheckContext(
        invoice=invoice.model_copy(update=changed),
        validation=Validation(outcome="accepted"),
        supplier=supplier if known else None,
        order=None,
        other_invoices=(),
    )
    return payee_name.check(context, iban.check(context))


def test_the_suppliers_own_name_passes(invoice: ParsedInvoice) -> None:
    [result] = _results(invoice, ("MUSTER BUEROBEDARF",), VERIFIED_IBAN)

    assert result.status is CheckStatus.PASSED


def test_another_holder_of_a_verified_iban_warns(invoice: ParsedInvoice) -> None:
    [result] = _results(invoice, ("Max Mustermann",), VERIFIED_IBAN)

    assert result.status is CheckStatus.WARNING
    assert "Max Mustermann" in result.message


@pytest.mark.parametrize("payee_iban", [OTHER_IBAN, "DE00123456780000000000", None])
def test_another_holder_with_an_iban_problem_fails(
    invoice: ParsedInvoice, payee_iban: str | None
) -> None:
    [result] = _results(invoice, ("Max Mustermann",), payee_iban)

    assert result.status is CheckStatus.FAILED
    assert result.evidence["iban_checks"]


def test_no_name_or_no_known_supplier_has_no_result(invoice: ParsedInvoice) -> None:
    assert _results(invoice, (), VERIFIED_IBAN) == []
    assert _results(invoice, ("Max Mustermann",), VERIFIED_IBAN, known=False) == []


def _insert(xml: str, after: str, added: str) -> str:
    at = xml.index(after) + len(after)
    return xml[:at] + added + xml[at:]


def test_ubl_account_name_and_payee_party_are_read(samples: dict[str, bytes]) -> None:
    xml = samples["ubl_xrechnung"].decode("utf-8")
    start = xml.index("<cac:PayeeFinancialAccount>")
    end = xml.index("</cbc:ID>", start) + len("</cbc:ID>")
    xml = xml[:end] + "<cbc:Name>Holder One</cbc:Name>" + xml[end:]
    party = (
        "<cac:PayeeParty><cac:PartyName><cbc:Name>Payee Two</cbc:Name>"
        "</cac:PartyName></cac:PayeeParty>"
    )
    at = xml.index("<cac:PaymentMeans>")
    xml = xml[:at] + party + xml[at:]

    parsed = read_invoice_xml(xml.encode("utf-8"))

    assert parsed.payee_names == (("BT-85", "Holder One"), ("BT-59", "Payee Two"))


def test_cii_account_name_and_payee_party_are_read(samples: dict[str, bytes]) -> None:
    xml = samples["cii_xrechnung"].decode("utf-8")
    xml = _insert(xml, "</ram:IBANID>", "<ram:AccountName>Holder One</ram:AccountName>")
    at = xml.index("<ram:SpecifiedTradeSettlementPaymentMeans>")
    party = "<ram:PayeeTradeParty><ram:Name>Payee Two</ram:Name></ram:PayeeTradeParty>"
    xml = xml[:at] + party + xml[at:]

    parsed = read_invoice_xml(xml.encode("utf-8"))

    assert parsed.payee_names == (("BT-85", "Holder One"), ("BT-59", "Payee Two"))
