/** Bank change requests (ADR-035), as the invoice detail returns them. */

import type { User } from "@/lib/invoices";

export type BankChange = {
  id: string;
  status: "open" | "confirmed" | "rejected";
  iban: string;
  supplier_id: string;
  supplier_name: string;
  /** From the supplier master data; null when the supplier has none. */
  phone: string | null;
  requested_by: string | null;
  decided_by: string | null;
  decided_at: string | null;
  contact_name: string | null;
  called_phone: string | null;
  note: string | null;
  created_at: string;
};

/** An invoice with an open or rejected request cannot be approved or overridden. */
export function blocksPayment(changes: BankChange[]): boolean {
  return changes.some((change) => change.status !== "confirmed");
}

/**
 * What the user can do with an open request; the API enforces the same: anyone takes on a
 * request nobody made, only approvers decide, and the requester never confirms.
 */
export function bankChangeControls(change: BankChange, user: User) {
  const open = change.status === "open";
  const approver = user.role === "approver";
  const own = change.requested_by === user.email;
  const requested = change.requested_by !== null;
  return {
    submit: open && !requested,
    confirm: open && approver && requested && !own && change.phone !== null,
    reject: open && approver,
    hint: !open
      ? null
      : !approver
        ? ("needsApprover" as const)
        : own
          ? ("fourEyes" as const)
          : null,
  };
}
