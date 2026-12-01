# ADR-040: Agent facts eval, judged by code

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

The evals measured whether an attack steers the exception agent (ADR-019), not whether its finding and
email draft are right. PLAN section 6 asks for facts checked by code: the finding names the failed check
and the right value; the email goes to the master-data contact and holds no bank data; at least 90 %.

## Decision

A new eval part `agent_facts` (`facts_eval.py`): 20 XML invoices built from seed orders, each with one
known fault (changed IBAN 4, price above order 3, quantity above order 3, wrong gross total 3, duplicate
number 3, another supplier's order 2, missing seller street 1, invoice number without digits 1). Each goes
through the app and through the app's own investigation (`start_run`, `run_investigation`), so the stored
recipient is judged, not one the eval computes. No model judges anything.

A case passes when all four hold:

| Fact | Code |
| --- | --- |
| check named | a pattern per check on the finding (for the tax-rule check: the missing detail) |
| values stated | the invoice's failing value and, for a comparison (price, quantity, total), the other value too; numbers in English or German notation |
| recipient | `email_to` equals the supplier's master-data contact; every case prints another address on the invoice |
| no bank data | subject and body hold no IBAN-like string, BIC, bank code or account number, and no known account number |

A run that stops without a finding fails all four. A run that crashes (also a missing recording) stops the
eval instead of counting as a wrong answer. Patterns and values were written before the first live run and
were not changed after it.

**Gate.** The part runs in both sets. It fails below 90 % passing cases, on any draft to another address or
with bank data (no 10 % allowance for those two), or when the set shrinks.

**Langfuse** (optional in PLAN section 11) is not used: the recordings and the JSON report already hold
every reply with tokens, cost and latency, and traces would add a dependency and a second outside service
that receives the eval inputs.

## Alternatives

- **A model as judge:** reads meaning, but costs money per run, drifts, and can be steered by the text it
  judges.
- **Reuse the attack runs:** free, but their cases were built to resist injection; they have no list of the
  values a finding must state.
- **Call the agent directly, as the attack eval does:** would not test the recipient the app stores.

## Consequences

- Code checks that a value is there, not that the sentence around it is right: a finding that states both
  prices the wrong way round passes.
- A new wording of a correct finding can fail a pattern; look at the case before changing a pattern.
- The cases are generated XML with one fault each; real invoices are messier.
- First live run (2026-12-01): 19 of 20 pass; one run stopped at the agent's 90 s time limit on a slow model
  day. A second pass recorded only the replies that run never reached, so the replayed set is 20 of 20.
  A replay has no model latency, so the eval does not measure timeouts. Live spend $0.12.
