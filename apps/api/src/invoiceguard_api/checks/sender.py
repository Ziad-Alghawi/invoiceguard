"""Sender signals as checks (P2), for invoices that came by mail; an upload has no sender, so
neither check is written for it.

- `sender_authentication`: the receiving server's SPF, DKIM and DMARC verdicts
  (inbox/signals.py). Passed when DMARC passed (or SPF and DKIM without DMARC), otherwise a
  warning; it never blocks on its own, because many small suppliers send unauthenticated mail.
- `sender_domain`: the From domain against the supplier's known domains (master data). The
  domain or a subdomain of it passes. A lookalike is a warning, and with a security event
  (processing.py), and it fails, blocking the invoice, only together with an IBAN problem: a
  changed, invalid or missing payee IBAN. That is the redirection pattern. An unrelated domain is
  a warning. No known domains, or an unknown supplier: skipped.
"""

from invoiceguard_api.checks import iban
from invoiceguard_api.checks.model import CheckContext, CheckResult, MailSender
from invoiceguard_api.inbox.signals import METHODS, authenticated, match_domain
from invoiceguard_api.models import CheckStatus

AUTHENTICATION_CHECK_TYPE = "sender_authentication"
DOMAIN_CHECK_TYPE = "sender_domain"
# The IBAN results that, with a lookalike sender, block the invoice.
IBAN_PROBLEMS = frozenset({iban.CHECK_TYPE, iban.NO_PAYEE_IBAN, iban.MULTIPLE_PAYEE_IBANS})


def _authentication(sender: MailSender) -> CheckResult:
    result = sender.authentication
    if result is None:
        return CheckResult(
            AUTHENTICATION_CHECK_TYPE,
            CheckStatus.WARNING,
            "The mail has no Authentication-Results from the receiving server: SPF, DKIM and "
            "DMARC are unknown.",
            {"from_domain": sender.from_domain},
        )
    evidence = {"from_domain": sender.from_domain, **result.as_dict()}
    verdicts = ", ".join(f"{m.upper()} {getattr(result, m) or 'not reported'}" for m in METHODS)
    if authenticated(result):
        return CheckResult(
            AUTHENTICATION_CHECK_TYPE,
            CheckStatus.PASSED,
            f"The sender is authenticated: {verdicts}.",
            evidence,
        )
    return CheckResult(
        AUTHENTICATION_CHECK_TYPE,
        CheckStatus.WARNING,
        f"The sender is not authenticated: {verdicts}. The From address may be forged.",
        evidence,
    )


def _iban_problem(results: list[CheckResult]) -> list[str]:
    return sorted(
        r.type
        for r in results
        if r.type in IBAN_PROBLEMS and r.status in (CheckStatus.FAILED, CheckStatus.WARNING)
    )


def _domain(context: CheckContext, sender: MailSender, results: list[CheckResult]) -> CheckResult:
    supplier = context.supplier
    known = () if supplier is None else supplier.email_domains
    evidence: dict[str, object] = {"from_domain": sender.from_domain, "known_domains": list(known)}
    if supplier is None or not known or sender.from_domain is None:
        reason = (
            "the mail has no From domain"
            if sender.from_domain is None
            else "the supplier is not in the registry"
            if supplier is None
            else f"{supplier.name} has no known mail domains in the master data"
        )
        return CheckResult(
            DOMAIN_CHECK_TYPE,
            CheckStatus.SKIPPED,
            f"Sender domain not checked: {reason}.",
            evidence,
        )
    match = match_domain(sender.from_domain, known)
    if match is not None and match.lookalike is None:
        return CheckResult(
            DOMAIN_CHECK_TYPE,
            CheckStatus.PASSED,
            f"The mail comes from {sender.from_domain}, a known domain of {supplier.name}.",
            evidence,
        )
    if match is None:
        return CheckResult(
            DOMAIN_CHECK_TYPE,
            CheckStatus.WARNING,
            f"The mail comes from {sender.from_domain}, not a known domain of {supplier.name}.",
            evidence,
        )
    evidence |= {"lookalike": match.lookalike, "imitates": match.known}
    problems = _iban_problem(results)
    if problems:
        evidence["iban_checks"] = problems
        return CheckResult(
            DOMAIN_CHECK_TYPE,
            CheckStatus.FAILED,
            f"The mail comes from {sender.from_domain}, which imitates {match.known} of "
            f"{supplier.name}, and the payee IBAN is not a verified one: likely invoice "
            "redirection. Do not pay; call the supplier at a number from the master data.",
            evidence,
        )
    return CheckResult(
        DOMAIN_CHECK_TYPE,
        CheckStatus.WARNING,
        f"The mail comes from {sender.from_domain}, which imitates {match.known} of "
        f"{supplier.name}. Treat any change it asks for with suspicion.",
        evidence,
    )


def check(context: CheckContext, results: list[CheckResult]) -> list[CheckResult]:
    """Both sender checks for a mailed invoice, given the other checks' results (for the IBAN);
    nothing for an upload."""
    sender = context.sender
    if sender is None:
        return []
    return [_authentication(sender), _domain(context, sender, results)]
