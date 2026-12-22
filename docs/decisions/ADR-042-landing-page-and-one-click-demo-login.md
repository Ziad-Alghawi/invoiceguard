# ADR-042: Landing page and one-click demo login

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

Visitors, often recruiters from a shared link, reach `/`, which shows only an API health line, then a login page
where they must copy a shared email and a long password. Many leave before they see an invoice.

The demo accounts are public by design ([ADR-006](ADR-006-demo-auth.md),
[ADR-014](ADR-014-demo-hosting-single-vps.md)), so their passwords protect nothing, and the lockout after 5 failed
logins ([ADR-011](ADR-011-session-cookie-auth.md)) lets anyone lock them for 15 minutes.

## Decision

1. `/` becomes a landing page (German default, English): what InvoiceGuard does in one sentence, three measured
   numbers from [docs/results.md](../results.md), a link to the 50 s video and to GitHub, and the way in.
2. When the demo logins are configured (the four server-only `DEMO_*` variables), the landing page and the login
   page show two buttons, "Als Prüfer testen" and "Als Freigeber testen". Each is a form POST to a server action
   that reads the credentials on the server and logs in through the existing `/auth/login`. The password never
   reaches the browser. There is no GET login link. Without the variables (local, CI by default) only the normal
   login shows.
3. The login page no longer prints the demo passwords. The manual form stays for other accounts.
4. In demo mode (`INVOICEGUARD_DEMO_MODE=true`) the lockout does not apply to the seeded demo accounts. The API
   knows them from `INVOICEGUARD_SEED_USER_EMAIL` and `INVOICEGUARD_SEED_APPROVER_EMAIL`, the variables the seed
   reads; it does not get their passwords. Failed logins are still written to the audit log. Every other account
   keeps the lockout, and outside demo mode the demo accounts keep it too.
5. The demo accounts keep exactly their current rights. The existing limits stay: 30 uploads an hour, $0.50 model
   budget a day, nightly reset, no outgoing mail.
6. No third-party content on the page: the video is a plain link with a local image, no YouTube embed and no image
   from YouTube's servers. Open Graph and Twitter tags with a local preview image (1200x630), so a link on LinkedIn
   shows a card.

## Alternatives

- **Keep the passwords on the page:** the simplest, but it loses visitors.
- **A passwordless demo endpoint in the API:** a new auth path to secure; the server action reuses the tested one.
- **Log in automatically on the first visit:** surprising, and crawlers would create sessions.

## Consequences

- One click to the queue.
- Anyone can act as the demo users, as before; the nightly reset is the backstop.
- The per-address limit on failed logins (R4-2) still applies to the demo accounts.
- The health line moves to a small footer.
