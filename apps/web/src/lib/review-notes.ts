/** What the invoice page says about an invoice: its notes, their order and the summary. */

import type { InvoiceCheck, InvoiceDetail, InvoiceField } from "@/lib/invoices";
import { type NotedCheck, isNoted } from "@/lib/queue";
import { taxEvidence } from "@/lib/tax";

export type NoteGroups = {
  /** Failed, then warnings: what someone has to look at. */
  open: InvoiceCheck[];
  passed: InvoiceCheck[];
  skipped: InvoiceCheck[];
};

/** The checks as notes, in the API's order inside each group. */
export function noteGroups(checks: InvoiceCheck[]): NoteGroups {
  const by = (status: InvoiceCheck["status"]) =>
    checks.filter((check) => check.status === status);
  return {
    open: [...by("failed"), ...by("warning")],
    passed: by("passed"),
    skipped: by("skipped"),
  };
}

/** Findings the inbox's note would describe wrongly (messages "Invoice.open"). */
export type OwnNote =
  | "ibanInvalid"
  | "ibanNotCompared"
  | "noIban"
  | "manyIbans"
  | "noOrder"
  | "unknownOrder"
  | "kositHints"
  | "pdfNotReadable";

export type OpenNote =
  | { from: "invoice"; key: OwnNote }
  | { from: "queue"; key: NotedCheck | "ibanCheck" }
  | { from: "other"; check: string };

/** The checks/*.py branch behind a finding, where "Queue.notes" says something else. */
function ownNote({ type, status, evidence }: InvoiceCheck): OwnNote | null {
  const warning = status === "warning";
  switch (type) {
    case "no_payee_iban":
      return "noIban";
    case "multiple_payee_ibans":
      return "manyIbans";
    case "iban":
      if (warning) {
        return "ibanNotCompared";
      }
      // The check digits are tested before the supplier is looked up.
      return evidence.supplier_id === undefined ? "ibanInvalid" : null;
    case "po_match":
      if (!warning || evidence.order_id !== undefined) {
        return null;
      }
      return evidence.order_reference === undefined
        ? "noOrder"
        : "unknownOrder";
    case "kosit":
      return warning ? "kositHints" : null;
    case "pdf_xml":
      return warning ? "pdfNotReadable" : null;
    default:
      return null;
  }
}

/** The sentence for a failed check or a warning: the inbox's, where it is true. */
export function openNote(
  check: InvoiceCheck,
  bankChangeOpen: boolean,
): OpenNote {
  const own = ownNote(check);
  if (own !== null) {
    return { from: "invoice", key: own };
  }
  if (check.type === "iban" && !bankChangeOpen) {
    return { from: "queue", key: "ibanCheck" };
  }
  return isNoted(check.type)
    ? { from: "queue", key: check.type }
    : { from: "other", check: check.type };
}

/** The field a note is about, by check type; a check about several fields has none. */
const NOTE_FIELDS = new Map([
  ["duplicate", "BT-1"],
  ["iban", "BT-84"],
  ["multiple_payee_ibans", "BT-84"],
  ["payee_name", "BT-84"],
  ["po_match", "BT-13"],
  ["supplier_known", "BT-31"],
  ["vat_id_vies", "BT-31"],
  ["vat_math", "BT-110"],
]);

/** The key of the note's field (lib/locations.ts), or null when the invoice does not have it. */
export function noteField(type: string, fields: InvoiceField[]): string | null {
  const code = NOTE_FIELDS.get(type);
  return code !== undefined && documentValue(fields, code) !== null
    ? code
    : null;
}

/** A document term's value, such as BT-27. */
export function documentValue(
  fields: InvoiceField[],
  code: string,
): string | null {
  return (
    fields.find((field) => field.code === code && field.line_no === null)
      ?.value ?? null
  );
}

export type InvoiceSummary =
  | { key: "ready"; tone: "ok" }
  | { key: "question"; tone: "ask"; check: InvoiceCheck }
  | { key: "points"; tone: "ask"; count: number }
  | { key: "override"; tone: "ask" }
  | {
      key: "approved" | "rejected" | "failed" | "blocked" | "waiting";
      tone: "neutral";
    };

/** The one sentence on what to do with the invoice (messages "Invoice.summary"). */
export function invoiceSummary({
  status,
  checks,
}: Pick<InvoiceDetail, "status" | "checks">): InvoiceSummary {
  switch (status) {
    case "approved":
    case "rejected":
    case "failed":
      return { key: status, tone: "neutral" };
    case "override_requested":
      return { key: "override", tone: "ask" };
    case "ready":
    case "blocked": {
      const { open } = noteGroups(checks);
      if (open.length > 1) {
        return { key: "points", tone: "ask", count: open.length };
      }
      if (open.length === 1) {
        return { key: "question", tone: "ask", check: open[0] };
      }
      return status === "ready"
        ? { key: "ready", tone: "ok" }
        : { key: "blocked", tone: "neutral" };
    }
    default:
      return { key: "waiting", tone: "neutral" };
  }
}

/** The kind of document, by what was read from it; an XML of another profile is just XML. */
export function invoiceFormat(
  invoice: Pick<InvoiceDetail, "source_type" | "fields" | "checks">,
): "XRechnung" | "ZUGFeRD" | "PDF" | "XML" {
  if (invoice.source_type === "pdf") {
    return invoice.fields.some((field) => field.source === "xml")
      ? "ZUGFeRD"
      : "PDF";
  }
  const tax = invoice.checks.find((check) => check.type === "tax_rules");
  return tax && taxEvidence(tax.evidence).profile === "xrechnung"
    ? "XRechnung"
    : "XML";
}
