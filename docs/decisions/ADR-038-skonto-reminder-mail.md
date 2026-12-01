# ADR-038: Skonto reminder mail

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

PLAN v2.0 phase P4 asks for a reminder mail before a Skonto date. It is the first mail the app sends on its own. PLAN's
rule "outbound mail only after a person clicks Send" is about mail to suppliers; this one goes to the app's own users.

## Decision

**Only to users.** The recipient is a row of `users`: the first approver of the matching rule (ADR-037), else whoever
approved the invoice, and their deputy while one is active. No address is ever taken from an invoice or a mail, and
there is still no code path that mails a supplier.

**Little invoice text.** The mail holds amounts, dates, a link, the supplier's name from the master data and the
invoice number with everything but letters, digits, spaces and `_ / # -` replaced, cut at 40 characters. So a hostile
invoice cannot put a link or a header into it.

**Daily, on the job queue (ADR-030).** An idle or busy worker adds one `skonto_reminder` job per Europe/Berlin day; it
mails every approved invoice on no payment list (ADR-036) whose discount ends within
`INVOICEGUARD_SKONTO_REMINDER_DAYS` (3).

**No duplicates.** `skonto_reminders` has one row per invoice and deadline, inserted in the transaction that sends. A
failed send writes nothing and the job is retried.

**SMTP with the standard library.** `INVOICEGUARD_SMTP_HOST` unset: no job and no mail. The mail is German; users have
no language setting.

## Alternatives

- **A cron job or scheduler library:** one more process or dependency; the queue and worker exist.
- **One digest per approver:** fewer mails, but "sent once" is harder to say per invoice and deadline.
- **Mail the SMTP provider's API:** a vendor and a new dependency for a few mails.

## Consequences

- Delivery is at least once: a worker killed between sending and committing sends that mail again.
- An invoice approved after the day's run with a discount that ends the same day gets no mail; the Payments page shows
  it. With the default of 3 days there is room for the next run.
- The demo has no mail server, so it sends nothing.
