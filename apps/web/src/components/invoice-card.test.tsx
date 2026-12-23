import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { InvoiceCard, InvoiceNote } from "@/components/invoice-card";
import type { QueueItem } from "@/lib/invoices";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

const BASE: QueueItem = {
  id: "0b8f7f0e-0000-4000-8000-000000000001",
  status: "blocked",
  status_reason: "Failed checks: po_match.",
  status_reason_code: "failed_checks",
  status_reason_checks: ["po_match"],
  source_type: "xml",
  original_filename: "laptops.xml",
  sha256: "0",
  size_bytes: 1,
  created_at: "2026-12-20T09:00:00Z",
  bank_change_open: false,
  supplier: "Demo IT-Service GmbH",
  gross_total: "5137.23",
  currency: "EUR",
  due_date: "2026-11-19",
  type_code: "380",
};

const NOW = new Date("2026-12-23T09:00:00Z");

const note = (invoice: Partial<QueueItem>) =>
  renderWithIntl(<InvoiceNote invoice={{ ...BASE, ...invoice }} />, {
    locale: "de",
  }).container.textContent;

describe("InvoiceNote", () => {
  it("says how many more there are", () => {
    expect(
      note({
        bank_change_open: true,
        status_reason_checks: ["po_match", "iban"],
      }),
    ).toBe("Neues Bankkonto, bitte bestätigen · und 1 weitere");
  });

  it("never shows a bare check name", () => {
    expect(note({ status_reason_checks: ["brand_new"] })).toBe(
      "Prüfung offen: brand_new",
    );
  });

  it("falls back to the status reason", () => {
    expect(
      note({
        status_reason: "Bitte noch einmal prüfen.",
        status_reason_code: null,
        status_reason_checks: [],
      }),
    ).toBe("Bitte noch einmal prüfen.");
  });
});

describe("InvoiceCard", () => {
  const show = (invoice: Partial<QueueItem>, showStatus = false) =>
    renderWithIntl(
      <InvoiceCard
        title="Karte"
        invoices={[{ ...BASE, ...invoice }]}
        now={NOW}
        showStatus={showStatus}
      />,
      { locale: "de" },
    );

  it("shows a ready invoice with its due date, amount, age and file link", () => {
    show({ status: "ready", status_reason: null });
    const table = screen.getByRole("table", { name: "Karte" });
    const text = table.textContent!.replaceAll("\u00a0", " ");
    for (const part of ["fällig 19.11.", "5.137,23 €", "3 Tage"]) {
      expect(text).toContain(part);
    }
    const link = within(table).getByRole("link", { name: "laptops.xml" });
    expect(link.getAttribute("href")).toBe(`/invoices/${BASE.id}`);
    expect(link.hasAttribute("data-queue-link")).toBe(true);
  });

  it("labels the status outside the review cards; only a failure is red", () => {
    show({}, true);
    expect(screen.getByText("gesperrt").className).toContain("text-ask");
    cleanup();
    show({ status: "failed" }, true);
    expect(screen.getByText("fehlgeschlagen").className).toContain(
      "text-destructive",
    );
  });
});
