/** Jobs of the queue (ADR-030), as `GET /jobs` returns them to approvers. */

export const JOB_KINDS = [
  "process",
  "extract",
  "embed",
  "investigate",
  "rerun",
  "sort_mail",
  "skonto_reminder",
] as const;

export type JobKind = (typeof JOB_KINDS)[number];

export type Job = {
  id: number;
  kind: JobKind;
  status: "queued" | "running" | "done" | "failed";
  invoice_id: string | null;
  mail_id: string | null;
  attempts: number;
  max_attempts: number;
  run_after: string;
  last_error: string | null;
  created_at: string;
  finished_at: string | null;
};
