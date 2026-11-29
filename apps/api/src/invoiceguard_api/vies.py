"""EU VIES check of the seller's VAT ID (ADR-033): the HTTP client (I/O) and its cache.

`POST {url}/check-vat-number` with the country code and number. A reply with `valid` is an
answer; anything else (an error wrapper such as MS_UNAVAILABLE, an HTTP error, a timeout) means
"not checkable", which the check shows as a warning and never as a block. Valid and invalid
answers are cached in `vies_results`; "not checkable" is not, so the next invoice asks again.
"""

import json
import logging
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from invoiceguard_api.checks.model import VatIdCheck
from invoiceguard_api.checks.supplier import normalise_vat_id
from invoiceguard_api.models import ViesResult

logger = logging.getLogger(__name__)

PATH = "check-vat-number"
# Two letters for the member state (EL for Greece, XI for Northern Ireland), then 2 to 12 signs.
VAT_ID = re.compile(r"^([A-Z]{2})([0-9A-Z+*]{2,12})$")
# VIES writes "---" where a member state (Germany among them) gives no name or address.
NOT_GIVEN = "---"
MAX_REASON_CHARS = 200


def _given(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip() or value.strip() == NOT_GIVEN:
        return None
    return value.strip()


def read_reply(body: bytes, vat_id: str, now: datetime) -> VatIdCheck:
    """VIES's JSON reply as a result; anything that is not a clear answer is not checkable."""
    try:
        data = json.loads(body)
    except ValueError:
        return VatIdCheck(vat_id, "not_checkable", now, reason="VIES sent no JSON.")
    if isinstance(data, dict) and isinstance(data.get("valid"), bool):
        return VatIdCheck(
            vat_id,
            "valid" if data["valid"] else "invalid",
            now,
            name=_given(data.get("name")),
            address=_given(data.get("address")),
        )
    errors = data.get("errorWrappers") if isinstance(data, dict) else None
    codes = [str(e.get("error")) for e in errors or [] if isinstance(e, dict)]
    reason = ", ".join(codes)[:MAX_REASON_CHARS] or "VIES gave no answer."
    return VatIdCheck(vat_id, "not_checkable", now, reason=reason)


class ViesClient:
    def __init__(self, url: str, timeout_seconds: float, cache_days: int) -> None:
        self.url = url.rstrip("/") + "/" + PATH
        self.timeout_seconds = timeout_seconds
        self.cache_days = cache_days

    def ask(self, vat_id: str, now: datetime) -> VatIdCheck:
        """One VIES request for a normalised VAT ID; never raises for VIES's own failures."""
        match = VAT_ID.match(vat_id)
        if match is None:
            return VatIdCheck(vat_id, "not_checkable", now, reason="Not a VAT ID format.")
        body = json.dumps({"countryCode": match[1], "vatNumber": match[2]}).encode()
        # The URL comes from our settings, never from the invoice; the VAT ID goes in the body.
        request = urllib.request.Request(
            self.url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                return read_reply(response.read(), vat_id, now)
        except urllib.error.HTTPError as error:
            reason = f"VIES answered HTTP {error.code}."
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            reason = f"VIES is not reachable: {error}"[:MAX_REASON_CHARS]
        logger.warning("VIES check not possible: %s", reason)
        return VatIdCheck(vat_id, "not_checkable", now, reason=reason)


def check_vat_id(
    session: Session, client: ViesClient, raw_vat_id: str, now: datetime
) -> VatIdCheck:
    """The cached answer if it is younger than the client's `cache_days`, else VIES's; a new
    valid or invalid answer replaces the cached one. The caller commits."""
    vat_id = normalise_vat_id(raw_vat_id)
    cached = session.get(ViesResult, vat_id)
    if cached is not None and cached.checked_at > now - timedelta(days=client.cache_days):
        return VatIdCheck(
            vat_id,
            "valid" if cached.valid else "invalid",
            cached.checked_at,
            name=cached.name,
            address=cached.address,
            cached=True,
        )
    answer = client.ask(vat_id, now)
    if answer.outcome != "not_checkable":
        values = {
            "valid": answer.outcome == "valid",
            "name": answer.name,
            "address": answer.address,
            "checked_at": answer.checked_at,
        }
        session.execute(
            insert(ViesResult)
            .values(vat_id=vat_id, **values)
            .on_conflict_do_update(index_elements=[ViesResult.vat_id], set_=values)
        )
    return answer
