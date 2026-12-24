import { describe, expect, it } from "vitest";

import {
  ageInDays,
  formatAmount,
  formatDate,
  formatDay,
  type InvoiceStatus,
  isQueueSort,
  nextDueSort,
} from "@/lib/invoices";
import { greetingAt, groupForReview, queueNote } from "@/lib/queue";

describe("queue columns", () => {
  it("formats the gross amount in its currency and the UI language", () => {
    const nbsp = String.fromCharCode(0xa0);
    expect(formatAmount("5137.23", "EUR", "de")).toBe(`5.137,23${nbsp}€`);
    expect(formatAmount("5137.23", "EUR", "en")).toBe("€5,137.23");
    expect(formatAmount("12", null, "de")).toBe("12,00");
    expect(formatAmount("12", "XX1", "en")).toBe("12.00 XX1");
    expect(formatAmount("n/a", "EUR", "de")).toBe("n/a");
  });

  it("formats the due date without shifting the day", () => {
    expect(formatDate("2026-11-19", "de")).toBe("19.11.2026");
    expect(formatDate("2026-11-19", "en")).toBe("Nov 19, 2026");
    expect(formatDate("garbage", "de")).toBe("garbage");
    expect(formatDay("2026-11-19", "de", false)).toBe("19.11.");
    expect(formatDay("2026-11-19", "en", false)).toBe("19 Nov");
    expect(formatDay("garbage", "de")).toBe("garbage");
  });

  it("counts the age in whole days in Berlin time", () => {
    const now = new Date("2026-11-27T10:00:00Z");
    expect(ageInDays("2026-11-27T08:00:00Z", now)).toBe(0);
    // 23:30 UTC on the 26th is already the 27th in Berlin.
    expect(ageInDays("2026-11-26T23:30:00Z", now)).toBe(0);
    expect(ageInDays("2026-11-26T22:30:00Z", now)).toBe(1);
    expect(ageInDays("2026-11-17T12:00:00Z", now)).toBe(10);
  });

  it("sorts by due date, soonest first, then latest first", () => {
    expect(nextDueSort("received")).toBe("due_date");
    expect(nextDueSort("due_date")).toBe("-due_date");
    expect(nextDueSort("-due_date")).toBe("due_date");
    expect(isQueueSort("-due_date")).toBe(true);
    expect(isQueueSort("amount")).toBe(false);
  });
});

const invoice = (
  checks: string[],
  { bank = false, status = "blocked" as InvoiceStatus } = {},
) => ({ status, bank_change_open: bank, status_reason_checks: checks });

describe("queueNote", () => {
  it("puts an open bank change first and counts its IBAN check once", () => {
    expect(queueNote(invoice(["po_match", "iban"], { bank: true }))).toEqual({
      key: "iban",
      more: 1,
    });
    expect(queueNote(invoice(["iban"], { bank: true }))).toEqual({
      key: "iban",
      more: 0,
    });
  });

  it("takes the first failed check and counts the others", () => {
    expect(queueNote(invoice(["po_match", "iban", "kosit"]))).toEqual({
      key: "po_match",
      more: 2,
    });
  });

  it("does not call the account new without an open bank change", () => {
    expect(queueNote(invoice(["iban", "kosit"]))).toEqual({
      key: "ibanCheck",
      more: 1,
    });
  });

  it("names a check without a note of its own", () => {
    expect(queueNote(invoice(["brand_new"]))).toEqual({
      key: "other",
      check: "brand_new",
      more: 0,
    });
  });

  it("says that a requested exception waits, whatever failed", () => {
    expect(
      queueNote(invoice(["iban"], { status: "override_requested" })),
    ).toEqual({ key: "override", more: 0 });
  });

  it("has no note without a failed check", () => {
    expect(queueNote(invoice([]))).toBeNull();
  });
});

describe("groupForReview", () => {
  it("splits the page into the two cards and keeps the order", () => {
    const item = (id: number, status: InvoiceStatus) => ({ id, status });
    const { look, ready } = groupForReview([
      item(1, "ready"),
      item(2, "override_requested"),
      item(3, "blocked"),
      item(4, "ready"),
    ]);
    expect(look.map(({ id }) => id)).toEqual([2, 3]);
    expect(ready.map(({ id }) => id)).toEqual([1, 4]);
  });
});

describe("greetingAt", () => {
  // Berlin is UTC+1 in winter and UTC+2 in summer.
  it.each([
    ["2026-12-22T23:00:00Z", "morning"],
    ["2026-12-23T09:59:59Z", "morning"],
    ["2026-12-23T10:00:00Z", "day"],
    ["2026-12-23T16:59:59Z", "day"],
    ["2026-12-23T17:00:00Z", "evening"],
    ["2026-07-01T08:59:59Z", "morning"],
    ["2026-07-01T09:00:00Z", "day"],
    ["2026-07-01T16:00:00Z", "evening"],
  ])("%s is %s", (now, greeting) => {
    expect(greetingAt(new Date(now))).toBe(greeting);
  });
});
