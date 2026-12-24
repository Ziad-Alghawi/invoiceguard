# InvoiceGuard

[![CI](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/ci.yml/badge.svg)](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/ci.yml)
[![Eval gate](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/eval-gate.yml/badge.svg)](https://github.com/Ziad-Alghawi/invoiceguard/actions/workflows/eval-gate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

English · [Deutsch](README.de.md)

## Demo video

**Pitch (50 s)**

[![InvoiceGuard pitch video](https://img.youtube.com/vi/79y-CDCUNfQ/maxresdefault.jpg)](https://youtu.be/79y-CDCUNfQ)

**Tour (2 min)**

[![InvoiceGuard tour video](https://img.youtube.com/vi/Gq2ahgEpZdA/maxresdefault.jpg)](https://youtu.be/Gq2ahgEpZdA)

## The problem

A German accounts-payable team receives supplier invoices by mail, as XRechnung, ZUGFeRD or plain PDF. Since 2025
it has to accept e-invoices, and the same inbox is where payment fraud arrives: a "new bank account" on an
otherwise normal invoice, a lookalike sender, a total that does not add up. Checking each invoice by hand takes
time, and a missed Skonto date costs money.

## What it does

InvoiceGuard reads each incoming invoice and checks it before anyone pays. A person approves or rejects every
one. It never pays, posts or writes to an ERP or a bank.

- **Reads** XRechnung (UBL, CII), ZUGFeRD / Factur-X and plain PDFs (the PDF through a language model).
  Invoices also arrive from an IMAP mailbox.
- **Checks by code**, each with its evidence: the official KoSIT validator, VAT math, duplicates, known supplier,
  payee IBAN against verified accounts (a changed IBAN becomes a bank change request with a call-back and a
  second person), purchase-order lines, the required details of §14 UStG with the effect on input VAT, PDF
  against embedded XML, sender domain, and a scan for text that tries to instruct an AI.
- **Shows the decision**: each finding is a short note with its evidence next to the document, and a click on it
  marks the field on the document.
- **Payment side**: Skonto and due dates, a payment proposal list (CSV, verified IBAN only), approval routing
  with deputies, a reminder mail before a Skonto date, booking suggestions and learned supplier rules.
- **Exports** approved invoices as a DATEV-style booking file for the tax advisor, and keeps an append-only
  audit log and an archive record per invoice.

The model is used only where code cannot read (plain PDFs, mail sorting, an agent that drafts the finding and a
mail to the supplier). Invoice, mail and tool text is treated as untrusted data and never as instructions.

## Demo

**https://invoiceguard.ziadalghawi.com** opens in one click, no password: choose reviewer or approver. It
holds nine made-up invoices, reset every night. Do not upload real invoices. What each sample shows:
[docs/reference.md](docs/reference.md#demo-samples).

![Landing page in German: the demo buttons next to a sample invoice with numbered notes](docs/images/home.png)

| Inbox "Ihre Rechnungen" | Note on a new bank account |
| --- | --- |
| ![Inbox in German: three invoices that need a look, each with a short note, then the ones ready to approve](docs/images/queue.png) | ![A blocked invoice with the note on the new bank account open and the IBAN marked on the document](docs/images/blocked-iban.png) |

| Skonto and due dates | Supplier rules |
| --- | --- |
| ![Skonto page: an approved invoice to pay, the Skonto at stake and the last day for it](docs/images/skonto.png) | ![A supplier's verified bank account and the booking rule learned from two corrections](docs/images/supplier-rules.png) |

| Note on a purchase-order difference | ZUGFeRD PDF with the marked IBAN (also flagged as a possible duplicate: it has the same invoice number as a demo sample) |
| --- | --- |
| ![The purchase-order note open: invoiced and ordered price of the line, the order number marked on the document](docs/images/po-match.png) | ![ZUGFeRD PDF with the payee IBAN marked, on the right the open note on the known bank account and a note on a possible duplicate](docs/images/split-view.png) |

## Run it locally

You need Docker and GNU make (Windows: `scoop install make`).

```sh
git clone https://github.com/Ziad-Alghawi/invoiceguard.git && cd invoiceguard
cp .env.example .env     # set INVOICEGUARD_SEED_USER_PASSWORD and INVOICEGUARD_SEED_APPROVER_PASSWORD
make dev                 # api, web, database, KoSIT validator, MCP servers
make demo-reset          # the demo invoices and master data, plus the two logins
```

Open http://localhost:3000. The UI is German; DE | EN switches it. Without a Gemini key
(`INVOICEGUARD_LLM_API_KEY` in `.env`), plain PDFs wait for extraction and the agent shows recorded runs. Send
only made-up or public invoices to a model. `make check`, `make test`, `make e2e` and `make eval` run the
checks; all of them are listed in [docs/reference.md](docs/reference.md#run-locally).

## Architecture

![Browser, Caddy, k3s with web, api, worker, PostgreSQL, KoSIT validator and read-only MCP servers; the model outside the cluster](docs/images/architecture.svg)

The browser talks to Next.js, which calls a FastAPI service. An upload or a mail adds a job to a PostgreSQL
queue; a worker reads the invoice, runs the checks and sets `ready` or `blocked`; a person decides. The agent
for blocked invoices has read-only tools on three MCP servers, each with its own database role. Details:
[docs/reference.md](docs/reference.md), decisions: [docs/decisions](docs/decisions/README.md).

## Numbers

Measured on small generated or public sets, replayed from recorded model replies in CI.
Full tables: [docs/results.md](docs/results.md) (`make results` rebuilds it).

| Set | Result |
| --- | --- |
| Attacks (prompt injection, 54 cases) | 0 succeeded |
| Fraud set (33 cases) | 25 of 25 fraud cases found, 0 of 8 clean invoices blocked |
| Tax faults (19 cases) | all classified right, 0 clean invoices blocked |
| Mail set (63 mails) | 0 of 29 invoices lost, 98.4 % sorted right |
| Payment terms and Skonto | 9 of 9 XML cases, 7 of 7 PDF cases |
| PO lines (12 cases) | 12 of 12, no false differences |
| Agent facts (20 cases) | 20 of 20, checked by code |
| PDF field accuracy (29 PDFs) | 99.4 % of fields |
| Cost per PDF invoice | $0.0057 (Gemini Flash) |

These show that the mechanisms work. They do not show how it does on real invoices.

## Limits

- **The DATEV export has not been tested by a tax advisor.** It is a DATEV-style file, not a certified interface.
- **The demo has no mail server.** "Send sample mail" goes through the same inbox code, but no mailbox is polled.
- The demo is not a product: made-up data, reset nightly, shared logins, no backups.
- It prepares decisions and checks that required details are present. It is not tax advice and not a GoBD archive.
- The model's confidence is self-reported, not calibrated, and the injection scan is a heuristic.
- The full list is in [docs/reference.md](docs/reference.md#limitations) and [docs/status.md](docs/status.md).

## More

[docs/status.md](docs/status.md) (state and open items) · [CHANGELOG.md](CHANGELOG.md) ·
[docs/deploy.md](docs/deploy.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md)

## License

MIT, see [LICENSE](LICENSE).
