/** Approval routing and deputies (ADR-037), as the API returns them. */

export type Person = { id: string; name: string };

export type ApprovalRule = {
  id: string;
  /** Null: every cost centre. */
  cost_centre: string | null;
  above_amount: string;
  approver: Person;
  second_approver: Person | null;
};

export type ApprovalRules = {
  rules: ApprovalRule[];
  approvers: Person[];
  cost_centres: string[];
};

export type DeputySetting = {
  approver: Person;
  deputy: Person;
  starts_on: string;
  ends_on: string;
  active: boolean;
};

export type RoutingRefusal = "already_approved" | "not_routed" | "own_invoice";

export type Routing = {
  cost_centre: string | null;
  /** Empty: no rule applies. */
  steps: {
    approver: Person;
    deputy: Person | null;
    approved_by: Person | null;
  }[];
  can_approve: boolean;
  refusal: RoutingRefusal | null;
  /** Whether this user's approval approves the invoice, or is the first of two. */
  final: boolean;
};

function field(formData: FormData, name: string): string {
  const value = formData.get(name);
  return typeof value === "string" ? value.trim() : "";
}

/** A rule as `POST /approval-rules` takes it; a decimal comma is accepted. */
export function ruleFromForm(formData: FormData) {
  return {
    cost_centre: field(formData, "cost_centre") || null,
    above_amount: field(formData, "above_amount").replace(",", "."),
    approver_id: field(formData, "approver_id"),
    second_approver_id: field(formData, "second_approver_id") || null,
  };
}

/** The deputy setting as `PUT /deputy` takes it. */
export function deputyFromForm(formData: FormData) {
  return {
    deputy_id: field(formData, "deputy_id"),
    starts_on: field(formData, "starts_on"),
    ends_on: field(formData, "ends_on"),
  };
}
