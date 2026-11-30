"""The e-invoice profile a file declares in its guideline ID (BT-24, ADR-034).

The ID is the file's own claim; the validator checks the file against the rules of that profile.
"""

from typing import Literal

Profile = Literal["minimum", "basic_wl", "basic", "en16931", "extended", "xrechnung"]

_EN16931 = "urn:cen.eu:en16931:2017"
_FACTUR_X = ("urn:factur-x.eu:1p0:", "urn:zugferd.de:2p0:")
_PROFILES: tuple[tuple[str, str, Profile], ...] = (
    ("", "minimum", "minimum"),
    ("", "basicwl", "basic_wl"),
    (f"{_EN16931}#compliant#", "basic", "basic"),
    (f"{_EN16931}#conformant#", "extended", "extended"),
)
_ZUGFERD = {
    f"{prefix}{base}{name}": profile for prefix, name, profile in _PROFILES for base in _FACTUR_X
}
# XRechnung 2.x and 3.x, with or without the extension or CVD suffix.
_XRECHNUNG = (
    f"{_EN16931}#compliant#urn:xeinkauf.de:kosit:xrechnung",
    f"{_EN16931}#compliant#urn:xoev-de:kosit:standard:xrechnung",
)
# Profiles that are no invoice for input VAT: header data only, no lines.
NOT_AN_INVOICE: frozenset[Profile] = frozenset({"minimum", "basic_wl"})


def detect_profile(guideline_id: str | None) -> Profile | None:
    """None for a missing or unknown ID."""
    if guideline_id is None:
        return None
    found = " ".join(guideline_id.split())
    if found == _EN16931:
        return "en16931"
    if found.startswith(_XRECHNUNG):
        return "xrechnung"
    return _ZUGFERD.get(found)
