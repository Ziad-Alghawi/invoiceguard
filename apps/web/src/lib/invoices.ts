/** Shapes of the InvoiceGuard API responses the review UI reads, and helpers for them. */

import type { BankChange } from "@/lib/bank-changes";
import type { MailType } from "@/lib/mails";
import { TIME_ZONE } from "@/i18n/config";

export type InvoiceStatus =
  | "received"
  | "processing"
  | "awaiting_extraction"
  | "ready"
  | "blocked"
  | "failed"
  | "override_requested"
  | "approved"
  | "rejected";

export type CheckStatus = "passed" | "warning" | "failed" | "skipped";

export type Invoice = {
  id: string;
  status: InvoiceStatus;
  status_reason: string | null;
  /** The reason's code when processing wrote it (ADR-027); null for a user's text. */
  status_reason_code: string | null;
  /** The failed check types of a `failed_checks` reason. */
  status_reason_checks: string[];
  source_type: "xml" | "pdf";
  original_filename: string;
  sha256: string;
  size_bytes: number;
  created_at: string;
};

/** An invoice in the queue (GET /invoices): the terms a reviewer sorts and picks by. */
export type QueueItem = Invoice & {
  bank_change_open: boolean;
  supplier: string | null;
  /** Decimal string such as "5137.23". */
  gross_total: string | null;
  currency: string | null;
  /** ISO date (BT-9). */
  due_date: string | null;
  /** BT-3 (UNTDID 1001). */
  type_code: string | null;
};

/** UNTDID 1001 code 381 (ADR-034). */
export function isCreditNote(typeCode: string | null | undefined): boolean {
  return typeCode === "381";
}

/** The queue's orders (the API's `sort`): received newest first, or by due date. */
export const QUEUE_SORTS = ["received", "due_date", "-due_date"] as const;

export type QueueSort = (typeof QUEUE_SORTS)[number];

export function isQueueSort(value: unknown): value is QueueSort {
  return (
    typeof value === "string" && QUEUE_SORTS.some((sort) => sort === value)
  );
}

/** The due-date column header's next order: soonest first, then latest first, then back. */
export function nextDueSort(current: QueueSort): QueueSort {
  return current === "due_date" ? "-due_date" : "due_date";
}

export type InvoiceField = {
  code: string;
  name: string;
  line_no: number | null;
  value: string;
  /** "derived": calculated from other extracted values, not read. */
  source: "xml" | "llm" | "derived";
  /** Decimal string such as "0.950"; null for values read from XML. */
  confidence: string | null;
  low_confidence: boolean;
  evidence: { page?: number; snippet?: string } | null;
};

export type InvoiceCheck = {
  type: string;
  status: CheckStatus;
  message: string;
  evidence: Record<string, unknown>;
  created_at: string;
};

/** The mail an invoice came with (ADR-031); sender and subject are untrusted text. */
export type InvoiceMail = {
  id: string;
  from_address: string | null;
  from_name: string | null;
  subject: string | null;
  received_at: string;
  mail_type: MailType | null;
  authentication: {
    authserv_id: string;
    spf: string | null;
    dkim: string | null;
    dmarc: string | null;
  } | null;
};

export type InvoiceDetail = Invoice & {
  bank_changes: BankChange[];
  fields: InvoiceField[];
  checks: InvoiceCheck[];
  file_url: string;
  llm_calls: number;
  llm_cost_usd: string;
  // Null for an upload.
  mail: InvoiceMail | null;
  // An approver may run it again (ADR-030).
  can_rerun: boolean;
  archive_url: string;
};

export type AuditEvent = {
  id: number;
  at: string;
  actor: string;
  action: string;
  status_before: string | null;
  status_after: string | null;
  reason: string | null;
  reason_code: string | null;
  reason_checks: string[];
  details: Record<string, unknown>;
};

/** A status reason as the API sent it: its text, and its code when processing wrote it. */
export type Reason = { text: string; code: string | null; checks: string[] };

export function invoiceReason(invoice: Invoice): Reason | null {
  return invoice.status_reason === null
    ? null
    : {
        text: invoice.status_reason,
        code: invoice.status_reason_code,
        checks: invoice.status_reason_checks,
      };
}

export function auditReason(event: AuditEvent): Reason | null {
  return event.reason === null
    ? null
    : {
        text: event.reason,
        code: event.reason_code,
        checks: event.reason_checks,
      };
}

export type Role = "reviewer" | "approver";

export type User = {
  id: string;
  email: string;
  display_name: string;
  role: Role;
};

/** The queue tabs: each is one or more statuses passed to `GET /invoices?status=`. */
export const QUEUE_FILTERS = {
  review: { statuses: ["ready", "blocked", "override_requested"] },
  blocked: { statuses: ["blocked"] },
  override: { statuses: ["override_requested"] },
  approved: { statuses: ["approved"] },
  rejected: { statuses: ["rejected"] },
  other: {
    statuses: ["received", "processing", "awaiting_extraction", "failed"],
  },
  all: { statuses: [] },
} as const satisfies Record<string, { statuses: readonly InvoiceStatus[] }>;

export type QueueFilter = keyof typeof QUEUE_FILTERS;

export function isQueueFilter(value: unknown): value is QueueFilter {
  return typeof value === "string" && Object.hasOwn(QUEUE_FILTERS, value);
}

/** Decisions a user can make, as the API enforces them (ADR-016). */
export function canApprove(status: InvoiceStatus): boolean {
  return status === "ready";
}

/** A blocked invoice is approved only through a four-eyes override. */
export function canRequestOverride(status: InvoiceStatus): boolean {
  return status === "blocked";
}

export function canReject(status: InvoiceStatus): boolean {
  return (
    status === "ready" ||
    status === "blocked" ||
    status === "failed" ||
    status === "awaiting_extraction" ||
    status === "override_requested"
  );
}

/** Only a rejected invoice can be reopened; an approved one never (ADR-016). */
export function canReopen(status: InvoiceStatus): boolean {
  return status === "rejected";
}

/** The email of whoever made the latest override request, from the audit history. */
export function overrideRequester(history: AuditEvent[]): string | null {
  const requests = history.filter(
    (event) => event.action === "invoice.override_requested",
  );
  return requests.at(-1)?.actor ?? null;
}

/** Why a user cannot confirm or decline an override: not an approver, or they requested it. */
export type OverrideBlocker = "role" | "requester";

/** Why the user cannot confirm or decline the override, or null when they can. */
export function overrideBlocker(
  user: User,
  requestedBy: string | null,
): OverrideBlocker | null {
  if (user.role !== "approver") {
    return "role";
  }
  if (requestedBy === user.email) {
    return "requester";
  }
  return null;
}

/** "0.550" → "55 %"; null (XML) → null. */
export function confidencePercent(confidence: string | null): string | null {
  if (confidence === null) {
    return null;
  }
  return `${Math.round(Number(confidence) * 100)} %`;
}

/** Date and time in the UI language, always in the company's time zone. */
export function formatDateTime(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: TIME_ZONE,
  }).format(new Date(iso));
}

/** An amount in the invoice's currency, in the UI language; the plain number without one. */
export function formatAmount(
  value: string,
  currency: string | null,
  locale: string,
): string {
  const number = Number(value);
  if (!Number.isFinite(number)) {
    return value;
  }
  try {
    return new Intl.NumberFormat(locale, {
      style: currency ? "currency" : "decimal",
      currency: currency ?? undefined,
      minimumFractionDigits: 2,
    }).format(number);
  } catch {
    // Not an ISO 4217 code: the number and the code as sent.
    return `${new Intl.NumberFormat(locale, { minimumFractionDigits: 2 }).format(number)} ${currency}`;
  }
}

/** A date without time (an ISO date such as BT-9), in the UI language. */
export function formatDate(isoDate: string, locale: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  if (!year || !month || !day) {
    return isoDate;
  }
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, month - 1, day)));
}

/** "19.11.2026" or "19 Nov 2026"; without the year "19.11." or "19 Nov". */
export function formatDay(
  isoDate: string,
  locale: string,
  withYear = true,
): string {
  const day = new Date(isoDate);
  if (Number.isNaN(day.getTime())) {
    return isoDate;
  }
  const german = locale === "de";
  return new Intl.DateTimeFormat(german ? "de-DE" : "en-GB", {
    day: german ? "2-digit" : "numeric",
    month: german ? "2-digit" : "short",
    year: withYear ? "numeric" : undefined,
    timeZone: "UTC",
  }).format(day);
}

/** Whole days since the invoice was received, as counted in the company's time zone. */
export function ageInDays(receivedIso: string, now: Date): number {
  const day = (date: Date) =>
    new Intl.DateTimeFormat("en-CA", { timeZone: TIME_ZONE }).format(date);
  const received = Date.parse(day(new Date(receivedIso)));
  const today = Date.parse(day(now));
  return Math.max(0, Math.round((today - received) / 86_400_000));
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Invoice IDs are UUIDs; checked before one is put into an API path. */
export function isInvoiceId(value: string): boolean {
  return UUID.test(value);
}
