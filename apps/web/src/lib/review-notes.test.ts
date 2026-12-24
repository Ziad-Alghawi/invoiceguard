import { describe, expect, it } from "vitest";

import type { CheckStatus, InvoiceCheck, InvoiceField } from "@/lib/invoices";
import {
  invoiceFormat,
  invoiceSummary,
  noteField,
  noteGroups,
  openNote,
} from "@/lib/review-notes";

const check = (
  type: string,
  status: CheckStatus,
  evidence: Record<string, unknown> = {},
): InvoiceCheck => ({
  type,
  status,
  message: `${type} ${status}`,
  evidence,
  created_at: "2026-12-24T10:00:00Z",
});

const field = (
  code: string,
  { line = null as number | null, source = "xml" as const } = {},
): InvoiceField => ({
  name: code,
  code,
  line_no: line,
  value: "x",
  source,
  confidence: null,
  low_confidence: false,
  evidence: null,
});

describe("invoiceSummary", () => {
  const fine = [check("vat_math", "passed"), check("kosit", "skipped")];

  it("says a ready invoice without findings is fine", () => {
    expect(invoiceSummary({ status: "ready", checks: fine })).toEqual({
      key: "ready",
      tone: "ok",
    });
  });

  it("asks one question for one failed check or one warning", () => {
    const iban = check("iban", "failed");
    expect(
      invoiceSummary({ status: "blocked", checks: [...fine, iban] }),
    ).toEqual({ key: "question", tone: "ask", check: iban });
    const supplier = check("supplier_known", "warning");
    expect(
      invoiceSummary({ status: "ready", checks: [...fine, supplier] }),
    ).toEqual({ key: "question", tone: "ask", check: supplier });
  });

  it("counts several points, failed checks and warnings together", () => {
    const checks = [check("iban", "failed"), check("po_match", "warning")];
    expect(invoiceSummary({ status: "blocked", checks })).toEqual({
      key: "points",
      tone: "ask",
      count: 2,
    });
  });

  it("names a requested exception, whatever the checks say", () => {
    const checks = [check("iban", "failed")];
    expect(invoiceSummary({ status: "override_requested", checks })).toEqual({
      key: "override",
      tone: "ask",
    });
  });

  it.each(["approved", "rejected", "failed"] as const)(
    "is neutral for %s",
    (status) => {
      const checks = [check("iban", "failed")];
      expect(invoiceSummary({ status, checks })).toEqual({
        key: status,
        tone: "neutral",
      });
    },
  );

  it("never calls an unchecked or blocked invoice fine", () => {
    expect(invoiceSummary({ status: "blocked", checks: [] }).key).toBe(
      "blocked",
    );
    for (const status of [
      "received",
      "processing",
      "awaiting_extraction",
    ] as const) {
      expect(invoiceSummary({ status, checks: [] }).key).toBe("waiting");
    }
  });
});

describe("noteGroups", () => {
  it("puts failed before warnings and keeps the API's order inside a group", () => {
    const groups = noteGroups([
      check("kosit", "warning"),
      check("vat_math", "passed"),
      check("iban", "failed"),
      check("duplicate", "passed"),
      check("po_match", "failed"),
      check("prompt_injection", "skipped"),
    ]);
    const types = (checks: InvoiceCheck[]) => checks.map(({ type }) => type);
    expect(types(groups.open)).toEqual(["iban", "po_match", "kosit"]);
    expect(types(groups.passed)).toEqual(["vat_math", "duplicate"]);
    expect(types(groups.skipped)).toEqual(["prompt_injection"]);
  });
});

describe("openNote", () => {
  it("uses the inbox's note where it is true", () => {
    const iban = check("iban", "failed", { supplier_id: "s" });
    expect(openNote(iban, true)).toEqual({ from: "queue", key: "iban" });
    expect(openNote(iban, false)).toEqual({ from: "queue", key: "ibanCheck" });
    expect(
      openNote(check("po_match", "warning", { order_id: "o" }), false),
    ).toEqual({
      from: "queue",
      key: "po_match",
    });
    expect(openNote(check("new_check", "failed"), false)).toEqual({
      from: "other",
      check: "new_check",
    });
  });

  it.each([
    [check("iban", "failed", { invoice_iban: "DE1" }), "ibanInvalid"],
    [check("iban", "warning", { invoice_iban: "DE1" }), "ibanNotCompared"],
    [check("no_payee_iban", "warning"), "noIban"],
    [check("multiple_payee_ibans", "warning"), "manyIbans"],
    [check("po_match", "warning"), "noOrder"],
    [check("po_match", "warning", { order_reference: "P" }), "unknownOrder"],
    [check("kosit", "warning"), "kositHints"],
    [check("pdf_xml", "warning", { checkable: false }), "pdfNotReadable"],
  ])("says what was really found: %o", (found, key) => {
    expect(openNote(found, false)).toEqual({ from: "invoice", key });
  });
});

describe("noteField", () => {
  const fields = ["BT-1", "BT-13", "BT-31", "BT-84", "BT-110"].map((code) =>
    field(code),
  );

  it.each([
    ["iban", "BT-84"],
    ["payee_name", "BT-84"],
    ["multiple_payee_ibans", "BT-84"],
    ["po_match", "BT-13"],
    ["vat_math", "BT-110"],
    ["duplicate", "BT-1"],
    ["supplier_known", "BT-31"],
    ["vat_id_vies", "BT-31"],
    ["kosit", null],
    ["tax_rules", null],
    ["prompt_injection", null],
    ["constructor", null],
  ])("%s points at %s", (type, code) => {
    expect(noteField(type, fields)).toBe(code);
  });

  it("points nowhere when the invoice does not have the field", () => {
    expect(noteField("po_match", [field("BT-1")])).toBeNull();
    expect(noteField("iban", [field("BT-84", { line: 1 })])).toBeNull();
  });
});

describe("invoiceFormat", () => {
  it("goes by what was read from the file", () => {
    const tax = (profile: string) => [
      check("tax_rules", "passed", { profile }),
    ];
    const base = { fields: [], checks: [] };
    expect(invoiceFormat({ ...base, source_type: "pdf" })).toBe("PDF");
    expect(
      invoiceFormat({ ...base, source_type: "pdf", fields: [field("BT-1")] }),
    ).toBe("ZUGFeRD");
    expect(
      invoiceFormat({
        ...base,
        source_type: "xml",
        checks: tax("xrechnung"),
      }),
    ).toBe("XRechnung");
    expect(
      invoiceFormat({ ...base, source_type: "xml", checks: tax("en16931") }),
    ).toBe("XML");
  });
});
