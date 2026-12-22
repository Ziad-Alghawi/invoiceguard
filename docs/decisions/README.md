# docs/decisions
Architecture Decision Records (ADR-NNN-title.md): every architectural choice and change of direction is written down here first.

New ADRs start from the [template](ADR-000-template.md).

| ADR | Title | Status |
| --- | --- | --- |
| [ADR-001](ADR-001-stack.md) | Technology stack | Accepted |
| [ADR-002](ADR-002-code-vs-llm-boundary.md) | Boundary between deterministic code and LLMs | Accepted |
| [ADR-003](ADR-003-approval-hard-gate.md) | Human approval is a hard gate | Accepted |
| [ADR-004](ADR-004-model-router.md) | Model router with LiteLLM | Accepted |
| [ADR-005](ADR-005-zugferd-xrechnung-reader.md) | Reading ZUGFeRD and XRechnung with factur-x and an own lxml parser | Accepted |
| [ADR-006](ADR-006-demo-auth.md) | Demo authentication with seeded email/password users | Accepted |
| [ADR-007](ADR-007-background-execution.md) | Background execution with FastAPI BackgroundTasks and a status column | Accepted, execution superseded by ADR-030 |
| [ADR-008](ADR-008-sync-database-access.md) | Synchronous SQLAlchemy 2 with psycopg 3 | Accepted |
| [ADR-009](ADR-009-kosit-validator-service.md) | KoSIT validator as its own service, called over HTTP | Accepted |
| [ADR-010](ADR-010-llm-pdf-extraction.md) | LLM extraction of plain PDF invoices | Accepted |
| [ADR-011](ADR-011-session-cookie-auth.md) | Server-side sessions in an HttpOnly cookie, with a lockout | Accepted |
| [ADR-012](ADR-012-review-decisions-in-r1.md) | Review decisions in R1: a status change by one reviewer, override with a reason | Accepted |
| [ADR-013](ADR-013-datev-style-export.md) | DATEV-style booking export (EXTF Buchungsstapel), one row per invoice | Accepted |
| [ADR-014](ADR-014-demo-hosting-single-vps.md) | R1 demo on one VPS with Docker Compose and Caddy | Accepted; hosting superseded by ADR-021 and ADR-024 (k3s since R4-4); lockout consequence amended by ADR-042 |
| [ADR-015](ADR-015-processing-graph-approval-interrupt.md) | Processing graph with LangGraph, approval as `interrupt()` | Accepted |
| [ADR-016](ADR-016-four-eyes-override-and-reopen.md) | Four-eyes override of blocked invoices, and reopening rejected invoices | Accepted |
| [ADR-017](ADR-017-read-only-mcp-servers.md) | Read-only MCP servers with one database role each | Accepted |
| [ADR-018](ADR-018-exception-agent.md) | Exception agent: an own bounded loop outside the graph, with a per-invoice cost cap | Accepted |
| [ADR-019](ADR-019-eval-harness.md) | Evaluation harness with pinned datasets and recorded model replies | Accepted |
| [ADR-020](ADR-020-booking-suggestions-pgvector.md) | Booking suggestions by retrieval over pgvector, with Gemini embeddings | Accepted |
| [ADR-021](ADR-021-platform-k3s-argocd.md) | Platform: k3s on the demo VPS, Helm, Argo CD and GHCR images | Accepted, amended by ADR-023 and ADR-024 |
| [ADR-022](ADR-022-database-roles-and-migrate-step.md) | A restricted database role for the api, migrations as a separate step | Accepted, amended by ADR-023 |
| [ADR-023](ADR-023-helm-chart-and-postgres.md) | Helm chart, a separate PostgreSQL chart and a non-superuser owner | Accepted |
| [ADR-024](ADR-024-edge-and-cluster-bootstrap.md) | Edge to cluster and cluster bootstrap on the demo server | Accepted |
| [ADR-025](ADR-025-metrics-prometheus-local-grafana.md) | Metrics with one small Prometheus on the demo, Grafana on the developer machine | Accepted |
| [ADR-026](ADR-026-default-extraction-model.md) | gemini-3.8-flash stays the default extraction model | Accepted |
| [ADR-027](ADR-027-ui-languages.md) | German and English UI with next-intl, language in a cookie | Accepted |
| [ADR-028](ADR-028-scope-v2-incoming-invoice-desk.md) | Scope v2.0: an incoming-invoice desk | Accepted |
| [ADR-029](ADR-029-document-viewer-and-xrechnung-visualization.md) | Document viewer, click-to-highlight and the XRechnung visualization in the validator's JVM | Accepted |
| [ADR-030](ADR-030-postgres-job-queue-and-worker.md) | A PostgreSQL job queue and a worker process | Accepted |
| [ADR-031](ADR-031-mail-inbox.md) | The mail inbox: IMAP polling in the worker, mails as untrusted data, samples on the demo | Accepted |
| [ADR-032](ADR-032-archive-record.md) | An append-only archive record for every received file | Accepted |
| [ADR-033](ADR-033-tax-rule-check-and-error-classes.md) | Tax-rule check and error classes | Accepted |
| [ADR-034](ADR-034-zugferd-profiles-pdf-xml-and-credit-notes.md) | ZUGFeRD profiles, the PDF-vs-XML check and credit notes | Accepted |
| [ADR-035](ADR-035-bank-change-request.md) | Bank change request for a new supplier IBAN | Accepted |
| [ADR-036](ADR-036-payment-terms-skonto-and-payment-list.md) | Payment terms, Skonto and the payment proposal list | Accepted |
| [ADR-037](ADR-037-approval-routing-and-deputies.md) | Approval routing by cost centre and amount, deputies | Accepted |
| [ADR-038](ADR-038-skonto-reminder-mail.md) | Skonto reminder mail | Accepted |
| [ADR-039](ADR-039-learned-supplier-rules-and-po-line-matching.md) | Learned supplier rules and PO line matching | Accepted |
| [ADR-040](ADR-040-agent-facts-eval.md) | Agent facts eval, judged by code | Accepted |
| [ADR-041](ADR-041-datev-advisor-test-after-release.md) | The DATEV import by a tax advisor comes after v2.0.0 | Accepted |
| [ADR-042](ADR-042-landing-page-and-one-click-demo-login.md) | Landing page and one-click demo login | Accepted |
| [ADR-043](ADR-043-visual-identity-petrol-german-first.md) | Visual identity v3: Petrol, German first, notes on the invoice | Accepted |
