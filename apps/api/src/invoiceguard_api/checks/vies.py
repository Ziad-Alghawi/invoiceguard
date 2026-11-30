"""VIES check of the seller's VAT ID (ADR-033): a warning at most, never a block.

No result at all when VIES is not configured (CI, the demo with made-up VAT IDs) or the invoice
names no seller VAT ID, so those invoices look as they did before.
"""

from invoiceguard_api.checks.model import CheckContext, CheckResult
from invoiceguard_api.models import CheckStatus

CHECK_TYPE = "vat_id_vies"


def check(context: CheckContext) -> list[CheckResult]:
    answer = context.vat_id_check
    if answer is None:
        return []
    evidence = {
        "vat_id": answer.vat_id,
        "outcome": answer.outcome,
        "checked_at": answer.checked_at.isoformat(),
        "name": answer.name,
        "address": answer.address,
        "reason": answer.reason,
        "cached": answer.cached,
    }
    if answer.outcome == "valid":
        message = f"VIES confirms the VAT ID {answer.vat_id} as valid."
        return [CheckResult(CHECK_TYPE, CheckStatus.PASSED, message, evidence)]
    if answer.outcome == "invalid":
        message = (
            f"VIES says the VAT ID {answer.vat_id} is not valid; check it with the supplier and "
            "the master data."
        )
        return [CheckResult(CHECK_TYPE, CheckStatus.WARNING, message, evidence)]
    message = f"Not checkable: VIES gave no answer ({answer.reason}). Not a reason to block."
    return [CheckResult(CHECK_TYPE, CheckStatus.WARNING, message, evidence)]
