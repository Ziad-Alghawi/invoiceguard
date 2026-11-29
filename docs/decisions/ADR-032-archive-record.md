# ADR-032: An append-only archive record for every received file

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

A German company must keep its incoming invoices unchanged and readable for years. The
Abgabenordnung sets the periods. **§147 Abs. 1 Nr. 4 AO** lists *Buchungsbelege*, which
include incoming invoices. **§147 Abs. 3 Satz 1 AO** keeps them "acht Jahre" (eight years, ten
before the Bürokratieentlastungsgesetz IV). Books and annual accounts stay at ten years, and
*Handels- und Geschäftsbriefe* (Nr. 2, 3) at six. **§147 Abs. 4 AO**: the period "beginnt mit
dem Schluss des Kalenderjahrs", at the end of the calendar year in which the document came into
being. **§147 Abs. 3 Satz 5 AO** (Ablaufhemmung): the period does not end while the documents
matter for taxes whose assessment period (Festsetzungsfrist) has not run out. **§14b Abs. 1
UStG** also asks eight years for invoices and keeps §147 Abs. 3 AO in force. (Checked on
gesetze-im-internet.de on 2026-11-28.) The GoBD add that records must be complete,
unchangeable, and kept in the form in which they were received, for an e-invoice the XML itself.

Until P2 the app kept the uploaded file in a content-addressed directory (a working copy that the
demo reset deletes), next to an audit log. Nothing recorded the file, its receipt and its
validation as one record that cannot change.

## Decision

**A table `archive_records`, append-only by a trigger, holds every received file with its bytes,
SHA-256, receipt time, source, validation reports and retention date.**

- **Kinds:** `original` (an invoice file, uploaded or from a mail), `mail` (the raw message with
  all its attachments, so the transport is kept too) and `validation_report` (KoSIT's own XML
  report, or as JSON what the validation said when there is none: the validator away, or no XML
  in an extracted PDF).
- **When:** the original in the transaction that creates the invoice (`receive_file`, ADR-031),
  the mail in the transaction that stores it, and a report in the transaction that stores the
  check results. A file read again (run again, reopen) gets another report. Nothing is
  overwritten.
- **Bytes in PostgreSQL** (`bytea`), not in the file storage: the record is then covered by the
  same trigger, privileges and backups, and it cannot drift from its metadata. Files are at most
  10 MiB, mails at most 25 MiB.
- **Retention:** `retain_until` is 31 December of the eighth year after the year of receipt, the
  earliest day a record may go. A report is kept as long as its invoice, and a mail that carries
  an invoice as long as the invoice. Because of the Ablaufhemmung nothing is deleted
  automatically. Deleting is a decision for a person later, outside this app.
- **Never overwritten:** a `BEFORE UPDATE OR DELETE` trigger raises for every role, the owner
  included, as for the audit log (migration 0005). The api's role gets `SELECT, INSERT` only
  (`UPDATE` and `DELETE` from migration 0014's default privileges are revoked). It cannot
  TRUNCATE, disable the trigger or change the table. There are no foreign keys: the records
  outlive the working tables.
- **Download:** `GET /invoices/{id}/archive` gives a ZIP with the invoice's original, its mail,
  every report and `record.json`, listing per file its SHA-256, size, receipt time, source and
  retention date and naming the legal basis. A reader can check the bytes without this app.
- **The demo is not an archive:** its nightly reset runs as the owner and empties the table with
  `TRUNCATE` (no row trigger fires). The app role cannot do that.

## Alternatives

- **The file storage as the archive:** files can be replaced or deleted by anything with the
  volume, and the metadata lives elsewhere.
- **Object storage with a retention lock (S3 Object Lock):** the right tool for a real archive,
  but a cloud dependency the demo does not have. A later export can move records there.
- **An UPDATE to add the report to the original's row:** breaks append-only. A second row is
  simpler and keeps every run.
- **Hash chain or signatures over the rows:** proves order and integrity to an outsider. It is
  worth adding with a real archive export, and the SHA-256 per file is the first step.

## Consequences

- Every received file is kept as received, with what was known about it at the time, and anyone
  can verify it by its hash.
- The database grows by every file twice: the working copy on disk and the record in the
  table. On the demo the nightly reset empties it.
- Not certified: this is not a GoBD-certified archive (no procedural documentation, no audit
  of the operator). The README says so.
- The retention date is a date, not a deletion job. A future job must honour the Ablaufhemmung
  and a person's decision.
