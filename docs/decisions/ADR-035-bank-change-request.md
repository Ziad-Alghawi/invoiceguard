# ADR-035: Bank change request for a new supplier IBAN

- **Status:** Accepted
- **Date:** 2026-11-30
- **Amends:** ADR-016 (override of a blocked invoice)

## Context

An invoice from a known supplier with a new IBAN is the classic invoice-redirection fraud. Until now it was
`blocked` by the IBAN check, and two people could still override it (ADR-016). The override proves that two
people clicked, not that anyone asked the supplier, and the registry never learned a genuine new account.

## Decision

**A request per invoice and IBAN.** When the checks find a payee IBAN with valid check digits that is not a
verified account of a **known** supplier, they create a `bank_change_requests` row (`open`). Nothing is written
to `supplier_bank_accounts`. A known supplier with no verified account now fails the IBAN check too (it was a
warning). An IBAN with wrong check digits creates no request: it is no account anyone could confirm.

**It blocks payment.** While a request of an invoice is `open` or `rejected`, the invoice cannot be approved,
and no override can be requested or confirmed. The endpoints refuse (`409`) and the `decide` node checks again.
Rejecting the invoice stays possible. This narrows ADR-016: the override no longer covers a new account.

**Two people.** The requester is the user who uploaded the invoice. A mailed or demo invoice has no uploader;
then a user first takes the request on (`submit`) and becomes the requester. Only a **different** user with the
`approver` role can confirm, so the registry never changes on one person's word (PLAN section 5). An attempt to
confirm one's own request is refused and written to the security log.

**Call-back.** Confirming needs the name of the person called and a note. The phone number is not an input: the
server copies it from the supplier master data (`suppliers.phone`) as it was when the request was made (or as it
is now, if there was none then). Without a number in the master data there is no confirmation. A number printed
on the invoice or in the mail is never used.

**Outcomes.** Confirm adds the account to the registry (`verified`, with who confirmed it), confirms other open
requests for the same supplier and IBAN, and queues "run again" for blocked invoices (ADR-030), so the checks
pass or fail on the new master data. Reject (approver, with a reason) leaves the registry alone and the invoice
blocked for good. Both write an audit row on the invoice and a security event
(`bank_change_confirmed`, `bank_change_rejected`).

**Only this way.** The supplier screen edits master data (approvers), never bank accounts.

**Account holder name (added in P3c-2).** The `payee_name` check compares BT-85 (account name) and BT-59
(payee) of the XML with the supplier's name in the master data, ignoring case, umlaut spelling, punctuation and
the legal form. A different name on a verified IBAN is a warning (factoring and group accounts are real); with a
new, invalid or missing IBAN it fails. A plain PDF has no result: the extraction schema has no payee field, and
adding one means recording every extraction again (planned with the P4 schema change).

## Consequences

- A genuine account change now needs a phone call on record before payment.
- Invoices blocked before this change have no request until they are reopened or run again.
- An approver can edit the phone number; the edit is audited with the old and new value, and the snapshot stops
  a later edit from changing an open request's number. A supplier without a number at request time stays weaker.
- A rejected request is not reopened. A wrongly rejected one needs a new invoice from the supplier.
