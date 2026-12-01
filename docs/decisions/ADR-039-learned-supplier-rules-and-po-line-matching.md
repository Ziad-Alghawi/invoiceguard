# ADR-039: Learned supplier rules and PO line matching

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

PLAN v2.0 phase P4 asks for supplier rules learned from corrections and for purchase-order lines matched by item ID
(BT-155/BT-156) or order line (BT-132). PLAN section 5: rules come only from approved invoices, only after a person
accepts them, and are listed, versioned and deletable. The order match paired lines by position (ADR-009).

## Decision

### Supplier rules

**What can be learned.** Only the booking account of a line: it is the one value a reviewer corrects today. The cost
centre is supplier master data that a person sets once (ADR-037), and there is no screen to correct an extracted field.

**Key.** The supplier (by its VAT ID in the master data) and the line's item name, lower-cased and without month names,
years and dates, so "IT-Support-Pauschale Oktober 2026" and "... November 2026" are one thing.

**Suggestion.** Computed from the bookings when asked, not stored. For one key, take the newest account and the unbroken
run of approved invoices that booked it. It is suggested when the run has at least 2 invoices and in at least one of
them the person changed the pre-filled account. Bookings of invoices that failed the injection check never count.

**Acceptance.** Only an approver. Each acceptance is a new version for that supplier and key; the earlier version is
switched off. A rule can be switched off, on again, or deleted. Every step is in the audit log.

**Effect.** An active rule pre-fills the line's account and beats the vote (ADR-020); the vote fills the rest. The
invoice page names the rule and its version, and the booking stores the version. The reviewer can still choose another
account. Rules live in the booking module only: no check, the IBAN registry, the amounts and the payment list never
read them.

### PO line matching

**Pairing, per invoice line:** the order line it references (BT-132), else the order line with the same article number
(BT-155 or BT-156), else the most similar description (ratio of at least 0.8), else the only order line left with the
same unit and unit price. Several invoice lines may belong to one order line (split delivery); their quantities are
added up.

**Result per line:** matched, price difference, quantity difference, unit difference, not on the order, or ordered and
not invoiced. Tolerances are unchanged: one cent on a unit price, none on a quantity. More than ordered fails; less
warns.

**Where it is stored:** in the `po_match` evidence under `lines`. The agent's case file leaves that table out; it keeps
the list of differences.

**Item numbers** are read by code from XML. The PDF extraction schema is unchanged, so a plain PDF is matched by
description or price. Credit notes stay out of the order match (ADR-034).

## Alternatives

- **A model that proposes rules:** the same corrections can be counted by code (ADR-002).
- **Apply a rule automatically after N corrections:** a hostile supplier could then teach the system (ASI06).
- **A rule for all lines of a supplier:** wrong for a supplier that sells different things.
- **Embeddings to pair order lines:** a model call per line to compare a handful of descriptions.

## Consequences

- Items whose names differ only by a month or year share a rule; a size or capacity stays part of the key.
- A renamed item gets no rule until it is corrected again.
- Earlier invoices keep their stored order match until they are read again.
