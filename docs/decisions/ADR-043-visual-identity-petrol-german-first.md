# ADR-043: Visual identity v3: Petrol, German first, notes on the invoice

- **Status:** Accepted
- **Date:** 2026-12-22

## Context

The A1 landing page ([ADR-042](ADR-042-landing-page-and-one-click-demo-login.md)) made the demo easy to enter, but
the product still looked like a generic admin tool. Four design rounds with clickable mock-ups led to a clear brief:
calm and trustworthy for German finance teams, no fear or money talk up front, nothing that looks generated, and a
look of its own.

## Decision

1. **Colours:** a Petrol palette as shadcn tokens (primary `#0F4A58` on paper `#F5F6F5`), with a dark variant. Notes
   use green (fine), amber (one question) and blue (info). Red stays for real errors only.
2. **Type:** Inter for text and Inter Tight for headings, self-hosted by `next/font` at build time. The page still
   loads nothing from other sites.
3. **Language:** German first, with the formal "Sie". Amounts and dates follow the active locale (5.137,23 € /
   €5,137.23). English stays as the second language.
4. **Product idea in the UI:** "a second pair of eyes". Each invoice gets short numbered notes that point at the
   place on the invoice. The landing page shows this with three demo invoices copied from the demo seed.
5. **Copy rules:** every number comes from [docs/results.md](../results.md). No invented customers, logos, quotes or
   certificates. "Server in Deutschland" only says where the demo runs (Hetzner, Nürnberg).

## Consequences

- The logged-in pages get the new colours at once. Their layout follows in later steps.
- The landing samples must be updated when the demo seed changes.
- There is no Impressum or privacy page yet. Links to them are added only when the pages exist.
