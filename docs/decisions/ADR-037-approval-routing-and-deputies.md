# ADR-037: Approval routing and deputies

- **Status:** Accepted
- **Date:** 2026-12-01
- **Amends:** ADR-016 (who may approve)

## Context

Any user could approve a `ready` invoice, and any approver could confirm an override. PLAN v2.0 phase P4 asks for
routing by cost centre and amount, and for a deputy while an approver is away.

## Decision

**Cost centre from master data.** A supplier can have a cost centre (`suppliers.cost_centre`, edited by approvers).
It is never read from the invoice: a sender must not choose who approves. An unknown supplier has none.

**Rules** (`approval_rules`): cost centre (or all), "above" a gross amount in EUR, a first approver and optionally a
second. For one invoice, one rule applies: of the rules for its cost centre whose amount is exceeded, the one with the
highest amount; if there is none, the same among the rules for all cost centres. An invoice that is not in euros, or
has no gross total, takes the rule with the highest amount: amounts are not converted, so the strictest rule applies.
No rule applies: ADR-016 is unchanged. Only approvers create and delete rules; both are audited.

**Approving under a rule.** Only the named approvers may approve. With two, the first approval is recorded
(`invoice.approval_step`) and the invoice stays in review; the second approves it. The two are different people, in
any order. The same holds for confirming an override: the confirmers are the rule's approvers, and an approver the
rule names cannot request the override of that invoice, because they could then not confirm it. Reject and decline
stay open to whoever could do them before.

**Where approvals are kept.** In the append-only audit log, like the override requester. Steps count from the last
reopen, run again, override request or declined override. Rules are read at the moment of each decision, and the
graph's decide node checks them again under the invoice lock (ADR-015).

**Unchanged.** Four eyes for blocked invoices (ADR-016) and the bank change block (ADR-035) apply first; routing only
narrows who may decide.

## Alternatives

- **Cost centre from the invoice (BT-19) or the purchase order number:** the sender could route the invoice to the
  approver they prefer.
- **A new status for the second approval:** every status list, filter and metric would change for the same effect.
- **A table of cost centres:** one more screen for a value that only has to match between supplier and rule.

## Consequences

- A rule that names a person who is away blocks approval until a deputy is set or the rule changes.
- An approver can change the rules, including to their own benefit; the audit log shows it.
- The demo reset deletes rules, so a visitor cannot lock the demo for the next one.
