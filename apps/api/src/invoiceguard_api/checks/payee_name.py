"""Account holder name (BT-85) and payee name (BT-59) against the supplier's name in the master
data (ADR-035). Code only.

Read from XML, or from a plain PDF by the extraction (ADR-036). An invoice that names no payee
has no result, because the payee is then the seller (EN 16931); neither has one from an unknown
supplier.

A different name is a warning while the IBAN is a verified account (factoring and group accounts
are legitimate). Together with an IBAN problem (a new, invalid or missing IBAN) it fails: the
invoice asks to pay someone else, on an account the registry does not know.
"""

import re
import unicodedata

from invoiceguard_api.checks import iban
from invoiceguard_api.checks.model import CheckContext, CheckResult
from invoiceguard_api.models import CheckStatus

CHECK_TYPE = "payee_name"
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})
# Legal forms and their parts, as left after dots are removed ("G.m.b.H." is "gmbh").
_LEGAL_FORMS = frozenset(
    {"ag", "co", "eg", "ek", "ev", "gbr", "gmbh", "haftungsbeschraenkt", "kg", "kgaa", "mbh",
     "ohg", "se", "ug"}
)  # fmt: skip
_IGNORED = _LEGAL_FORMS | {"und"}


def normalise_name(name: str) -> str:
    """A company name for comparison: case, umlauts (ü and ue, ß and ss), punctuation, "&"
    and "und", and the legal form do not count."""
    # NFC first: a decomposed umlaut must become one letter before it is spelled out.
    text = unicodedata.normalize("NFC", name).casefold().translate(_UMLAUTS)
    words = re.findall(r"[^\W_]+", text.replace(".", ""))
    # A name that is only a legal form is compared as it is.
    return " ".join([word for word in words if word not in _IGNORED] or words)


def check(context: CheckContext, results: list[CheckResult]) -> list[CheckResult]:
    """One result when the invoice names a payee and the supplier is known, else none. Reads
    the IBAN results to tell a warning from a fraud signal."""
    supplier = context.supplier
    names = context.invoice.payee_names
    if supplier is None or not names:
        return []
    expected = normalise_name(supplier.name)
    different = [name for _, name in names if normalise_name(name) != expected]
    evidence: dict[str, object] = {
        "supplier_name": supplier.name,
        "names": [{"term": term, "name": name} for term, name in names],
    }
    if not different:
        status = CheckStatus.PASSED
        message = f"The account holder on the invoice matches {supplier.name}."
    elif problems := iban.problems(results):
        evidence["iban_checks"] = problems
        status = CheckStatus.FAILED
        message = (
            f'The invoice asks to pay "{different[0]}", not {supplier.name}, and the payee '
            "IBAN is not a verified one: likely invoice redirection. Do not pay; call the "
            "supplier at a number from the master data."
        )
    else:
        status = CheckStatus.WARNING
        message = (
            f'The invoice names "{different[0]}" as payee, but the supplier is {supplier.name}. '
            "The IBAN is verified; confirm who holds the account."
        )
    return [CheckResult(CHECK_TYPE, status, message, evidence)]
