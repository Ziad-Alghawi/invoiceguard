import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppliedRules, appliedRules } from "@/components/applied-rules";
import { PoLineTable } from "@/components/po-line-table";
import { SupplierRules } from "@/components/supplier-rules";
import { type Bookings, preselected } from "@/lib/bookings";
import { poLines } from "@/lib/po-lines";
import type { SupplierRules as Rules } from "@/lib/supplier-rules";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

const RULES: Rules = {
  suggestions: [
    {
      line_key: "wartung",
      example_text: "Wartung <b>Oktober</b>",
      account: "4806",
      account_name: "Wartungskosten",
      invoices: 2,
      corrections: 1,
    },
  ],
  rules: [
    {
      id: "r1",
      line_key: "miete",
      example_text: "Miete",
      account: "4210",
      account_name: "Miete",
      version: 2,
      active: true,
      accepted_by: "Paul Wagner",
      accepted_at: "2026-12-01T10:00:00Z",
    },
  ],
};

const actions = () => ({
  accept: vi.fn(() => async () => ({ error: null })),
  setActive: vi.fn(() => async () => ({ error: null })),
  remove: vi.fn(() => async () => ({ error: null })),
});

describe("SupplierRules", () => {
  it("offers an approver to accept, switch off and delete", () => {
    const calls = actions();
    renderWithIntl(<SupplierRules rules={RULES} actions={calls} />, {
      locale: "de",
    });

    expect(
      screen.getByRole("button", { name: "Regel übernehmen" }),
    ).toBeDefined();
    expect(screen.getByRole("button", { name: "Ausschalten" })).toBeDefined();
    expect(screen.getByText(/Aktiv · Version 2/)).toBeDefined();
    expect(calls.accept).toHaveBeenCalledWith("wartung", "4806");
    expect(calls.setActive).toHaveBeenCalledWith("r1", false);
    // Invoice text is shown as text, never as markup.
    expect(document.querySelector("b")).toBeNull();
  });

  it("shows a reviewer the rules without buttons", () => {
    renderWithIntl(<SupplierRules rules={RULES} actions={null} />);

    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("Only approvers can change rules.")).toBeDefined();
  });
});

const line = {
  line_no: 1,
  text: "Wartung",
  method: "text" as const,
  suggestions: [{ account: "4900", name: "Sonstige", share: 1, sources: [] }],
  rule: { account: "4806", name: "Wartungskosten", version: 1 },
  booked: null,
};
const bookings = (lines: Bookings["lines"]): Bookings => ({
  accounts: [],
  default_account: "4900",
  lines,
});

describe("applied rules", () => {
  it("a rule beats the suggestion and is named on the invoice", () => {
    expect(preselected(line, "4900")).toBe("4806");

    renderWithIntl(
      <AppliedRules rules={appliedRules(bookings([line]), true)} />,
    );

    expect(
      screen.getByText("Line 1: applied rule (version 1): 4806 Wartungskosten"),
    ).toBeDefined();
  });

  it("after approval only what a rule booked", () => {
    const booked = {
      account: "4806",
      name: "Wartungskosten",
      suggested_account: "4806",
      rule_version: null,
    };

    expect(appliedRules(bookings([{ ...line, booked }]), false)).toEqual([]);
    expect(
      appliedRules(
        bookings([{ ...line, booked: { ...booked, rule_version: 3 } }]),
        false,
      ),
    ).toHaveLength(1);
    expect(appliedRules(bookings([line]), false)).toEqual([]);
  });
});

describe("PoLineTable", () => {
  it("shows each line's result", () => {
    const row = {
      item: "Ordner",
      order_line: 2,
      matched_by: "description",
      ordered_quantity: "50.000",
      invoiced_quantity: "60",
      ordered_price: "2.3500",
      invoiced_price: "2.35",
      severity: "failed",
    };
    renderWithIntl(
      <PoLineTable
        lines={poLines({
          lines: [
            { ...row, line_no: 1, results: [] },
            { ...row, line_no: 2, results: ["price", "quantity", "unknown"] },
            {
              ...row,
              line_no: 3,
              order_line: null,
              matched_by: null,
              results: ["not_on_order"],
            },
          ],
        })}
      />,
      { locale: "de" },
    );

    expect(screen.getByText("Passt")).toBeDefined();
    expect(screen.getByText("Preisabweichung, Mengenabweichung")).toBeDefined();
    expect(screen.getByText("Nicht bestellt")).toBeDefined();
    expect(screen.getAllByText("60 / 50")).toHaveLength(3);
  });

  it("keeps the headers short and explains the pairs once", () => {
    renderWithIntl(
      <PoLineTable
        lines={poLines({ lines: [{ line_no: 1, item: "<b>Ordner</b>" }] })}
      />,
      { locale: "de" },
    );

    const table = screen.getByRole("table", {
      name: "Positionen gegen die Bestellung",
    });
    expect(
      screen.getAllByRole("columnheader").map((header) => header.textContent),
    ).toEqual(["Pos.", "Artikel", "Menge", "Einzelpreis", "Ergebnis"]);
    expect(screen.getAllByText(/berechnet \/ bestellt/)).toHaveLength(1);
    expect(screen.getByText("<b>Ordner</b>")).toBeDefined();
    // Nothing around the table may hide the result behind a sideways scroll.
    expect(table.closest(".overflow-x-auto")).toBeNull();
  });

  it("is absent without rows", () => {
    renderWithIntl(<PoLineTable lines={poLines({})} />);

    expect(screen.queryByRole("table")).toBeNull();
  });
});
