import { describe, expect, it } from "vitest";

import {
  type BankChange,
  bankChangeControls,
  blocksPayment,
} from "@/lib/bank-changes";
import type { User } from "@/lib/invoices";

const change: BankChange = {
  id: "1",
  status: "open",
  iban: "XX00",
  supplier_id: "2",
  supplier_name: "Demo",
  phone: "+49 30 23125 103",
  requested_by: "anna@example.com",
  decided_by: null,
  decided_at: null,
  contact_name: null,
  called_phone: null,
  note: null,
  created_at: "2026-11-30T10:00:00Z",
};
const approver = { email: "paul@example.com", role: "approver" } as User;
const reviewer = { email: "anna@example.com", role: "reviewer" } as User;

describe("bankChangeControls", () => {
  it("lets another approver confirm or reject", () => {
    expect(bankChangeControls(change, approver)).toEqual({
      submit: false,
      confirm: true,
      reject: true,
      hint: null,
    });
  });

  it("never lets the requester confirm", () => {
    const own = { ...change, requested_by: approver.email };

    expect(bankChangeControls(own, approver)).toMatchObject({
      confirm: false,
      hint: "fourEyes",
    });
  });

  it("gives a reviewer no decision, only to take on an unrequested one", () => {
    expect(
      bankChangeControls({ ...change, requested_by: null }, reviewer),
    ).toEqual({
      submit: true,
      confirm: false,
      reject: false,
      hint: "needsApprover",
    });
  });

  it("offers no confirmation without a master-data number", () => {
    expect(
      bankChangeControls({ ...change, phone: null }, approver).confirm,
    ).toBe(false);
  });
});

describe("blocksPayment", () => {
  it("blocks while a request is open or rejected", () => {
    expect(blocksPayment([{ ...change, status: "rejected" }])).toBe(true);
    expect(blocksPayment([change])).toBe(true);
    expect(blocksPayment([{ ...change, status: "confirmed" }])).toBe(false);
    expect(blocksPayment([])).toBe(false);
  });
});
