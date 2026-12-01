import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { DueTable } from "@/components/due-table";
import { type DueList, isDueSort } from "@/lib/payments";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

const LIST: DueList = {
  today: "2026-11-30",
  at_stake_eur: "23.80",
  invoices: [
    {
      id: "a1",
      supplier: "Muster Bürobedarf GmbH",
      invoice_number: "MB-1",
      currency: "EUR",
      amount_due: "1190.00",
      due_date: "2026-12-30",
      skonto_date: "2026-12-10",
      skonto_percent: "2.00",
      skonto_amount: "23.80",
    },
    {
      id: "a2",
      supplier: "Beispiel IT GmbH",
      invoice_number: "IT-2",
      currency: "EUR",
      amount_due: "500.00",
      due_date: null,
      skonto_date: null,
      skonto_percent: null,
      skonto_amount: null,
    },
  ],
  waiting: [],
};

describe("DueTable", () => {
  it("shows the euros at stake and each invoice's discount", () => {
    renderWithIntl(<DueTable list={LIST} sort="skonto" />);

    expect(screen.getByRole("definition").textContent).toBe("€23.80");
    const [, first, second] = screen.getAllByRole("row");
    expect(first.textContent).toContain("€23.80 (2 %)");
    expect(first.textContent).toContain("Dec 10, 2026");
    expect(within(second).getAllByText("–")).toHaveLength(3);
    expect(
      within(first).getByRole("link", { name: "MB-1" }).getAttribute("href"),
    ).toBe("/invoices/a1");
  });

  it("marks the sorted column and links to the other order", () => {
    renderWithIntl(<DueTable list={LIST} sort="due" />);

    const due = screen.getByRole("columnheader", { name: "Due date" });
    expect(due.getAttribute("aria-sort")).toBe("ascending");
    expect(
      screen.getByRole("link", { name: "Discount until" }).getAttribute("href"),
    ).toBe("/payments?sort=skonto");
  });

  it("says when nothing is open", () => {
    renderWithIntl(
      <DueTable
        list={{ ...LIST, at_stake_eur: "0.00", invoices: [] }}
        sort="skonto"
      />,
    );

    expect(
      screen.getByText("No approved invoice is waiting to be paid."),
    ).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("accepts only known sort orders", () => {
    expect([isDueSort("due"), isDueSort("amount")]).toEqual([true, false]);
  });
});

describe("DueTable waiting list", () => {
  it("lists the discounts that run while the invoice waits for approval", () => {
    const waiting = [{ ...LIST.invoices[0], id: "w1", invoice_number: "W-9" }];
    renderWithIntl(<DueTable list={{ ...LIST, waiting }} sort="skonto" />);

    const table = screen.getByRole("table", { name: "Waiting for approval" });
    expect(within(table).getByRole("link", { name: "W-9" })).toBeTruthy();
  });
});
