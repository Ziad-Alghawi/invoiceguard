# ADR-036: Payment terms, Skonto and the payment proposal list

- **Status:** Accepted
- **Date:** 2026-11-30

## Context

A German supplier often grants a discount for early payment (Skonto). A desk that only approves invoices loses that
money when nobody sees the date. PLAN v2.0 phase P4 asks for payment terms by code, a view of what is at stake, and a
payment proposal list. The app must still never pay anything.

## Decision

**Terms from XML, by code.** Two sources are read, no model involved:

- the `#SKONTO#TAGE=…#PROZENT=…#` lines of the payment terms (BT-20; XRechnung rule BR-DE-18) in UBL and CII, with
  the optional `BASISBETRAG`;
- CII `ApplicableTradePaymentDiscountTerms` (ZUGFeRD EXTENDED), with periods in days only.

Other wording in the payment terms is free text and is not interpreted.

**Terms from plain PDFs.** The extraction schema gets one field, `payment_terms`: a list of percentage, days or last
day, as printed. The same code turns it into dates and amounts. The schema also gets `payee_name` (the account
holder), so the holder check of ADR-035 covers plain PDFs.

**What is stored.** One row per discount in `skonto_terms`: last day, percent, amount. Rules:

- days count from the issue date (or the stated basis date), so paying by the shown day is never late;
- the amount is the stated discount, else the percentage of the stated base, else of the amount due (BT-115);
- a term that gives no discount, or one as large as the amount due, is dropped; a credit note has none.

The rows are not invoice fields, so the agent's case file and its recorded replies do not change. The due date stays
BT-9.

**Open invoices.** The app records no payments. "Open" means approved, not a credit note and not yet on a payment
list. "€ at stake" of an invoice is the largest discount whose last day is today or later (Europe/Berlin); it is lost
if paid after that day. Totals and the metric `invoiceguard_skonto_at_risk_eur` add up euro invoices only.

**Waiting for approval (added in P4b).** The Payments page also lists `ready` and `override_requested` invoices
whose discount is still open, so a discount is seen before it is lost in the approval queue. They are not "open":
not in "€ at stake", the metric, the reminder or a payment list. The demo reset loads one such invoice with dates
relative to today; nothing approves it for the visitor (ADR-003).

**Payment proposal list.** Approvers only. A CSV for a person to check and enter in the bank; the app sends nothing.

- Only open approved invoices with an amount to pay.
- The IBAN written is the verified registry account of the supplier. An invoice is listed only when the IBAN it names
  is one of those accounts: the invoice chooses nothing it could not already have, and no IBAN is copied from it.
- Left out, with the reason: unknown supplier, no payee IBAN on the invoice (for example direct debit), an IBAN that
  is not a verified account (even if two people approved the invoice), nothing to pay.
- As with the DATEV export (ADR-013), an invoice goes onto one list only, so it is not proposed twice. The stored
  file can be downloaded again. Creating and downloading are audited.
- The pay-by day is the last day of the open discount, else the due date; the amount to pay deducts the discount only
  in the first case.
- Text cells that a spreadsheet could read as a formula are prefixed with `'`.

## Consequences

- Invoices processed before this change have no stored discounts until they are read again.
- Free-text terms such as "2 % Skonto innerhalb 10 Tagen" in XML are missed; senders of XRechnung must use the
  `#SKONTO#` format anyway.
- A listed invoice that is not paid after all must be paid by hand from the stored file; there is no "unlist".
- A supplier paid through a factor on an unregistered account is left out until a bank change request adds it.
