/** What the invoice inbox says about its rows: the note, the group and the greeting. */

import { TIME_ZONE } from "@/i18n/config";
import { type CheckType, isCheckType } from "@/lib/codes";
import type { QueueItem } from "@/lib/invoices";

/** The checks with a note of their own (messages "Queue.notes"); any other gets `other`. */
const NOTED_CHECKS = [
  "iban",
  "po_match",
  "prompt_injection",
  "duplicate",
  "kosit",
  "pdf_xml",
  "payee_name",
  "vat_math",
  "tax_rules",
  "supplier_known",
  "vat_id_vies",
  "sender_domain",
  "sender_authentication",
  "low_confidence",
] as const satisfies readonly CheckType[];

export type NotedCheck = (typeof NOTED_CHECKS)[number];

/** One note per row: its message, how many more there are, and the check when it has no note. */
export type QueueNote =
  | { key: NotedCheck | "ibanCheck" | "override"; more: number }
  | { key: "other"; check: string; more: number };

export function isNoted(check: string): check is NotedCheck {
  return isCheckType(check) && NOTED_CHECKS.some((noted) => noted === check);
}

/**
 * Why an invoice needs a look: an open bank change first, then a requested exception, then the
 * first failed check. Null when there is only a free text to show (its status reason).
 */
export function queueNote(
  invoice: Pick<
    QueueItem,
    "status" | "bank_change_open" | "status_reason_checks"
  >,
): QueueNote | null {
  const { status, bank_change_open, status_reason_checks: checks } = invoice;
  if (bank_change_open) {
    // The failed IBAN check is the same finding.
    return { key: "iban", more: checks.filter((c) => c !== "iban").length };
  }
  if (status === "override_requested") {
    return { key: "override", more: 0 };
  }
  const [first] = checks;
  if (first === undefined) {
    return null;
  }
  const more = checks.length - 1;
  if (first === "iban") {
    // Without an open bank change there is no new account to confirm.
    return { key: "ibanCheck", more };
  }
  return isNoted(first)
    ? { key: first, more }
    : { key: "other", check: first, more };
}

/** Blocked, or waiting for a second person: someone has to look at it. */
export function needsLook(invoice: Pick<QueueItem, "status">): boolean {
  return (
    invoice.status === "blocked" || invoice.status === "override_requested"
  );
}

/** The two cards of "Zu prüfen", each in the page's order. */
export function groupForReview<T extends Pick<QueueItem, "status">>(
  invoices: T[],
): { look: T[]; ready: T[] } {
  return {
    look: invoices.filter(needsLook),
    ready: invoices.filter((invoice) => !needsLook(invoice)),
  };
}

export type Greeting = "morning" | "day" | "evening";

/** Morning before 11, day before 18, else evening, by the company's clock. */
export function greetingAt(now: Date): Greeting {
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", {
      hour: "2-digit",
      hourCycle: "h23",
      timeZone: TIME_ZONE,
    }).format(now),
  );
  if (hour < 11) {
    return "morning";
  }
  return hour < 18 ? "day" : "evening";
}
