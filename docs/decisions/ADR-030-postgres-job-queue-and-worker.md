# ADR-030: A PostgreSQL job queue and a worker process

- **Status:** Accepted
- **Date:** 2026-11-28

## Context

Until v1, background work ran as FastAPI `BackgroundTasks` inside the api process (ADR-007): after
an upload, the request's thread pool ran processing, then embedding, then the exception agent. A
restart during an LLM call lost the work. Startup recovery then found the invoice again, but only
for processing and extraction. Nothing retried a step that failed for a passing reason (the
database away for a moment, a provider error), and nobody could see such failures.

P2 adds a mailbox (ADR-031): mails arrive whether or not someone is using the web app, and every
attachment must become an invoice, without a single loss. ADR-007 named the conditions for moving
to a worker. Two of them are now true: work is lost on restarts, and the inbox pushes work that
does not come from a request.

Constraints: one 4 GB server with about 1.2 GB free (PLAN §8), no Redis or another broker, the same
image as the api, several workers possible (R4-2 already made processing safe for several pods).

## Decision

A **`jobs` table in PostgreSQL** and an **`invoiceguard-worker` process** from the api image.

- **Adding a job** happens in the transaction of the data it works on (`jobs.enqueue`). An upload
  and its `process` job commit together, so a committed invoice always has its job. A partial
  unique index (`kind, invoice_id` where the status is `queued` or `running`) keeps one open job
  per kind and invoice, so adding one twice (recovery and a request, two workers starting) does
  nothing.
- **Claiming** is one short transaction: `UPDATE jobs SET status = 'running', attempts =
  attempts + 1, locked_until = now() + lease WHERE id = (SELECT id ... WHERE status = 'queued' AND
  run_after <= now() ORDER BY run_after, id LIMIT 1 FOR UPDATE SKIP LOCKED)`. Two workers never
  get the same job and neither waits for the other. The job then runs without a row lock, under
  the invoice's advisory lock as before (ADR-015).
- **Retries:** an exception from a handler is a failed attempt. The job is queued again after
  `INVOICEGUARD_JOB_BACKOFF_SECONDS` (30 s), doubled for each further attempt, until
  `INVOICEGUARD_JOB_MAX_ATTEMPTS` (3). Then it is `failed` with its last error (type and message,
  no document text). Failed jobs stay in the table: approvers see them on the Jobs page and can
  queue one again (`POST /jobs/{id}/retry`, audited). Work that ends the invoice in `failed` by
  itself (a parse error, a failed extraction) is a finished job, not a failed one.
- **Leases:** a claimed job holds a lease (`INVOICEGUARD_JOB_LEASE_SECONDS`, 600 s, longer than an
  extraction with its retry). Every 30 s a worker takes back jobs whose lease ran out (their
  worker was stopped). It queues them again at once, or marks them failed after their last
  attempt. A worker that lost its lease cannot overwrite the result: every finishing update
  checks `locked_by`. A processing job's next attempt first resets the invoice if it was left in
  `processing` with its lock free. An agent run whose job was interrupted is marked failed
  instead of being run twice.
- **Deferral:** an extraction over the daily LLM budget waits until the next midnight UTC and
  does not use an attempt (v1 waited for a restart).
- **Kinds and follow-ups:** `process`, `extract`, `embed`, `investigate`, `rerun`. After an
  invoice is read, the worker adds its follow-ups in this order: the extraction of a PDF that
  waits for one, then the embedding of its lines, then for a blocked invoice the agent
  (`services.add_follow_ups`). A manual "Investigate" adds an `investigate` job for the run it
  started.
- **"Run again"** (`POST /invoices/{id}/rerun`, approvers only) is for an invoice whose KoSIT
  check was skipped (the validator was down) or that failed (for example a failed extraction). It
  adds a `rerun` job. The worker resumes the invoice's paused thread with a `rerun` decision,
  which decide checks again under the lock. The decision clears fields and results and goes on
  to read, like reopening (ADR-016). So the graph stays the only writer of statuses.
- **Recovery** moves from the api's startup to the worker's: reset `processing` invoices whose
  lock is free, pause invoices in review without a paused thread, and add jobs for `received` and
  `awaiting_extraction` invoices. The api no longer processes anything.
- **Operations:** the worker touches a heartbeat file in every loop (liveness probe and the
  Compose healthcheck) and serves Prometheus metrics on port 8001: `invoiceguard_jobs{status}`
  (counted in the database at each scrape; aggregate with `max`), `invoiceguard_jobs_finished
  {kind, outcome}` with done, retried, failed or deferred, and the processing, LLM and agent
  counters that used to come from the api. Two alerts were added: no worker scraped, and a
  failed job. SIGTERM stops the worker after the current job.

## Alternatives

- **Keep BackgroundTasks:** loses work on restarts, cannot retry, and does not run the mailbox,
  which has no request.
- **Redis with RQ, Celery or arq:** another service to run and secure on a full server, and a
  second place where state lives. PostgreSQL already holds the invoices, and a job must commit
  together with them.
- **A queue library on PostgreSQL (procrastinate, pgqueuer):** a new dependency for about 200
  lines we can test. `SKIP LOCKED` is standard PostgreSQL and documented.
- **LISTEN/NOTIFY instead of polling:** faster pickup, but one more connection mode to get right.
  Polling every second is enough for invoices.
- **Hold the row lock for the whole job:** a stopped worker frees its job at once. But a job
  that crashes the worker is never counted as an attempt, and a long transaction stays open
  during every LLM call.

## Consequences

- Nothing is lost on a restart: a job stays `queued` or comes back after its lease. Passing
  failures retry by themselves, and permanent ones are visible.
- One more Deployment (measured in P2, see `docs/status.md`): the worker imports the same code as
  the api. The api's own memory does not shrink, because it still builds the clients to report
  whether extraction and the agent are on.
- Pickup waits up to `INVOICEGUARD_WORKER_POLL_SECONDS` (1 s) and a job interrupted by a crash
  waits up to the lease (10 min). Both are fine for invoices.
- Tests and the eval harness run a worker thread in the same process (`worker_thread`) and poll
  like a client. A test that needs follow-ups (embedding, the agent) waits for an empty queue.
- `jobs.payload` holds a decision (user id, email, status) for `rerun` and a run id for
  `investigate`, never document text.
- Supersedes ADR-007's BackgroundTasks; its status column and its rule that steps must be safe
  to run twice stay.
