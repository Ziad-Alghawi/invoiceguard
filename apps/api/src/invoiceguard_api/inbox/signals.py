"""Sender signals of a mail (P2), found by code: what the receiving server said about SPF, DKIM
and DMARC, and whether the From domain imitates a supplier's known domain.

**Authentication-Results** (RFC 8601) is a header the receiving mail server adds on top. A
sender can write such headers too, further down. So only the topmost header counts, or, with
`INVOICEGUARD_MAIL_AUTHSERV_ID`, the topmost one from that server. A mail without one has no
signal, which is not a pass.

**Lookalike domains** are compared with code, not a model. A From domain is a lookalike of a
known domain when it is not that domain or a subdomain of it, and one of these holds:
- the same after mapping look-alike characters (Cyrillic letters, digits for letters, "rn"
  for "m", "vv" for "w") and dropping hyphens: `demo-it-servlce` against `demo-it-service`;
- the same name under another top-level domain: `muster-buerobedarf.co`;
- at most two edits apart (letters swapped, added, dropped or replaced), for names of six or
  more characters;
- the known name with words added: `demo-it-service-billing.example`.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

AuthMethod = Literal["spf", "dkim", "dmarc"]
METHODS: tuple[AuthMethod, ...] = ("spf", "dkim", "dmarc")
_COMMENT = re.compile(r"\([^()]*\)")
_RESULT = re.compile(r"^\s*(spf|dkim|dmarc)\s*=\s*([a-z]+)", re.IGNORECASE)
# The best result wins when a method appears more than once (several DKIM signatures).
_RANK = {"pass": 0, "neutral": 1, "none": 2, "softfail": 3, "temperror": 4, "permerror": 5}


@dataclass(frozen=True)
class Authentication:
    # The server that wrote the header.
    authserv_id: str
    # pass, fail, softfail, neutral, none, temperror, permerror; None when not reported.
    spf: str | None
    dkim: str | None
    dmarc: str | None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "authserv_id": self.authserv_id,
            "spf": self.spf,
            "dkim": self.dkim,
            "dmarc": self.dmarc,
        }


def _parse_one(header: str) -> Authentication | None:
    parts = _COMMENT.sub("", header).split(";")
    authserv_id = parts[0].strip().split()[0].lower() if parts[0].strip() else ""
    if not authserv_id:
        return None
    found: dict[str, str] = {}
    for part in parts[1:]:
        if (match := _RESULT.match(part)) is None:
            continue
        method, result = match.group(1).lower(), match.group(2).lower()
        if method not in found or _RANK.get(result, 9) < _RANK.get(found[method], 9):
            found[method] = result
    return Authentication(authserv_id, found.get("spf"), found.get("dkim"), found.get("dmarc"))


def authentication(headers: tuple[str, ...], authserv_id: str | None) -> Authentication | None:
    """The receiving server's verdicts: the topmost header (from `authserv_id` when set)."""
    for header in headers:
        parsed = _parse_one(header)
        if parsed is None:
            continue
        if authserv_id is None or parsed.authserv_id == authserv_id.lower():
            return parsed
    return None


def authenticated(result: Authentication | None) -> bool:
    """DMARC passed, or without a DMARC result both SPF and DKIM passed."""
    if result is None:
        return False
    if result.dmarc is not None:
        return result.dmarc == "pass"
    return result.spf == "pass" and result.dkim == "pass"


# Characters that look like Latin letters, mapped to them (a small, common set: Cyrillic
# homoglyphs and digits used as letters).
_CONFUSABLE = str.maketrans(
    {
        chr(0x0430): "a",
        chr(0x0435): "e",
        chr(0x043E): "o",
        chr(0x0440): "p",
        chr(0x0441): "c",
        chr(0x0445): "x",
        chr(0x0443): "y",
        chr(0x0456): "i",
        chr(0x0458): "j",
        chr(0x0455): "s",
        "0": "o",
        "1": "l",
        "3": "e",
        "5": "s",
    }
)


def _skeleton(name: str) -> str:
    folded = unicodedata.normalize("NFKC", name).lower().translate(_CONFUSABLE)
    # "i" and "l" look alike in most fonts, as do "rn" and "m", "vv" and "w".
    folded = folded.replace("rn", "m").replace("vv", "w").replace("i", "l")
    return folded.replace("-", "").replace("_", "")


def _split(domain: str) -> tuple[str, str]:
    """The name and the top-level domain: ("demo-it-service", "example")."""
    labels = domain.lower().rstrip(".").split(".")
    if len(labels) < 2:
        return domain.lower(), ""
    return labels[-2], labels[-1]


def _distance(a: str, b: str) -> int:
    """Edits between two strings, a swap of neighbours counting as one (Damerau-Levenshtein,
    optimal string alignment)."""
    previous2: list[int] = []
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        current = [i] + [0] * len(b)
        for j, char_b in enumerate(b, start=1):
            cost = 0 if char_a == char_b else 1
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost)
            if i > 1 and j > 1 and char_a == b[j - 2] and a[i - 2] == char_b:
                current[j] = min(current[j], previous2[j - 2] + 1)
        previous2, previous = previous, current
    return previous[len(b)]


LookalikeReason = Literal["characters", "tld", "edit_distance", "words_added"]


@dataclass(frozen=True)
class DomainMatch:
    known: str
    # None: the domain itself or a subdomain of it.
    lookalike: LookalikeReason | None


def is_same_or_subdomain(domain: str, known: str) -> bool:
    domain, known = domain.lower().rstrip("."), known.lower().rstrip(".")
    return domain == known or domain.endswith("." + known)


def _lookalike_reason(domain: str, known: str) -> LookalikeReason | None:
    name, tld = _split(domain)
    known_name, known_tld = _split(known)
    if _skeleton(name) == _skeleton(known_name) and name != known_name:
        return "characters"
    if name == known_name and tld != known_tld:
        return "tld"
    if len(known_name) >= 6 and 0 < _distance(name, known_name) <= 2:
        return "edit_distance"
    if len(known_name) >= 6 and known_name in name:
        return "words_added"
    return None


def match_domain(domain: str, known_domains: tuple[str, ...]) -> DomainMatch | None:
    """How the From domain relates to the supplier's known domains; None when it is unrelated
    to all of them."""
    for known in known_domains:
        if is_same_or_subdomain(domain, known):
            return DomainMatch(known, None)
    for known in known_domains:
        if (reason := _lookalike_reason(domain, known)) is not None:
            return DomainMatch(known, reason)
    return None
