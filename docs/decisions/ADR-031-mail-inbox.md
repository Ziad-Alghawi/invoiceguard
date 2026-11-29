# ADR-031: The mail inbox: IMAP polling in the worker, mails as untrusted data, samples on the demo

- **Status:** Accepted
- **Date:** 2026-11-28

## Context

Most German companies receive invoices by mail: a PDF or an XRechnung XML attached to a short
message, mixed with reminders, order confirmations, questions, newsletters and phishing. P2's goal
is "every invoice arrives". An invoice that comes by mail must reach the queue without anyone
downloading and uploading it, and an invoice must never be lost.

Constraints: no n8n (ADR-028). The mail headers, the text and the attachments are untrusted (PLAN
§5). The demo server has about 1.2 GB free and must not run a public inbox. Dev and CI need a real
IMAP server to test against. Mailpit, named in PLAN §4, has SMTP and a web UI but no IMAP.

## Decision

**The worker polls one IMAP mailbox with the standard library (`imaplib`, `email`), and every mail
goes through one function, `ingest_mail`, that also serves "send sample mail" on the demo.**

- **Settings** come from the environment: `INVOICEGUARD_IMAP_HOST`, `_PORT`, `_SECURITY` (`ssl`,
  `starttls`; `none` only outside prod), `_USER`, `_PASSWORD`, `_FOLDER`, `_POLL_SECONDS` (60).
  Without a host there is no inbox.
- **Polling** happens in the worker loop (ADR-030), under a PostgreSQL advisory lock, so one worker
  polls at a time. A poll searches the unseen mails by UID and reads the size first. A mail larger
  than `INVOICEGUARD_MAIL_MAX_BYTES` (25 MiB) is not downloaded: only its headers are stored,
  as `too_large`. The worker fetches with `BODY.PEEK`, commits the mail, and only then sets
  `\Seen`. After a crash between the two the mail comes again, and its SHA-256 shows it is
  already stored. Nothing is lost and nothing is stored twice.
- **Storing:** the raw message goes to the file storage under its SHA-256, and `mail_messages` holds
  its headers (cut to their sizes, without control characters), the plain text (text/plain, or
  text/html reduced to text, at most 20,000 characters) and the injection findings. Each
  attachment gets a row in `mail_attachments` with its outcome. A PDF or XML attachment becomes an
  invoice through `receive_file`, **the upload path**: the same size limit, type check by
  content and extension, demo rule and SHA-256 duplicate check, and its processing job in the
  same transaction. That is one invoice per attachment, linked to its mail (`invoices.mail_id`).
  A known file is linked as `duplicate`. Other files are `not_invoice`, and too many attachments
  are `refused`. The mail, its rows, invoices and jobs commit together.
- **Untrusted data:** the parser never follows a link, never loads a remote resource and never
  renders HTML. The web shows the text as text. The subject and text get the same
  prompt-injection scan as invoices (R2-4), and a finding is an `injection_suspected` security
  event with the mail's id. Mail text reaches a model only for sorting (P2-3), between labelled
  markers in the user message, never in a system prompt.
- **Sorting:** rules first, in code: a PDF or XML attachment makes a mail an `invoice`, and a
  list or bulk mail (List-Unsubscribe, `Precedence: bulk`) is `other`. A mail the rules cannot
  place gets a `sort_mail` job (ADR-030) with one structured call. The call returns a type from
  a closed list (`invoice`, `reminder`, `order_confirmation`, `question`, `other`) and is logged
  in `model_calls` with the mail's id. It reads at most 4,000 characters of the text and waits
  for midnight over the daily budget. Without a key the mail stays unsorted. The type is a label
  for people: it never creates an invoice and never changes an invoice's status. CI replays
  recorded replies, as for the extraction.
- **Sender signals** are checks with evidence, for mailed invoices only (an upload has no
  sender). `sender_authentication` reads SPF, DKIM and DMARC from the receiving server's
  Authentication-Results header. Only the topmost header counts, or the one from
  `INVOICEGUARD_MAIL_AUTHSERV_ID`, because a sender can add forged ones below it. It passes on
  DMARC pass, else it is a warning. `sender_domain` compares the From domain with the supplier's
  known domains, a new master-data field (`suppliers.email_domains`, filled from the contact
  address at first). The domain or a subdomain passes. A lookalike (look-alike characters,
  another TLD, two edits or fewer, added words; found by code) is a warning and a
  `lookalike_sender_domain` security event. It fails, and so blocks, only together with an IBAN
  problem (a changed, invalid or missing payee IBAN). An unrelated domain is a warning.
- **Dev and CI** run **GreenMail** (`greenmail/standalone:2.1.8`, pinned by digest) with SMTP and
  IMAP, authentication off, a 64 MiB heap. It uses about 90 MiB, measured with `docker stats`. The
  pytest IMAP tests append mails over IMAP and poll them. Each test logs in as a new mailbox.
- **The demo runs no mail server.** "Send sample mail" (`POST /mails/samples/{name}`,
  `INVOICEGUARD_MAIL_SAMPLES=true`) injects a packaged `.eml` file into `ingest_mail`. It gives
  each copy a new Message-ID and Date, so a second send is a new mail whose attachment is a
  duplicate, as when a supplier sends the same invoice again. Sends are limited per user and hour
  like uploads. There is no public address: nobody can mail the demo.

## Alternatives

- **Mailpit, as PLAN §4 said:** no IMAP, so the IMAP code would not be tested against a server.
  It stays an option for outbound mail (P5).
- **A mail server on the demo, with a public address:** it would accept mail from anyone on a
  shared server and use memory that the budget cannot spare. It is also an open door for a
  portfolio demo.
- **A library (imap-tools, aioimaplib):** a new dependency for what `imaplib` does in about 100
  lines.
- **Webhooks from a mail provider (inbound parse):** they tie the app to a provider and need a
  public endpoint.
- **IMAP IDLE (push):** faster pickup, but a long-lived connection to keep alive. A 60 s poll
  keeps receipt to queue well under the 2 min target.

## Consequences

- Invoices arrive without a person, through the same checks as an upload. A mail without an
  invoice is still stored and visible.
- Pickup waits up to the poll interval (60 s by default, 10 s in Compose). The gate measures
  receipt to queue (P2-7).
- `\Seen` is the poller's marker. A person who reads the mailbox in a mail client and leaves a mail
  read hides it from the poller. A dedicated mailbox for invoices is assumed (README).
- The raw mail stays in the storage, and its archive record follows (ADR-032). The demo reset
  deletes mails with the invoices.
- Too-large and unreadable mails are kept with what could be read, so "lost" is always visible.
