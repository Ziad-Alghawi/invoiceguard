import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { ApprovalRouting } from "@/components/approval-routing";
import { ApprovalRulesView } from "@/components/approval-rules";
import { DeputySettings } from "@/components/deputy-settings";
import { deputyFromForm, type Routing, ruleFromForm } from "@/lib/approvals";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

const PAUL = { id: "p", name: "Paul Wagner" };
const ZOE = { id: "z", name: "Zoe Koch" };
const noop = async () => ({ error: null });

const ROUTING: Routing = {
  cost_centre: "IT",
  steps: [
    { approver: PAUL, deputy: null, approved_by: PAUL },
    { approver: ZOE, deputy: PAUL, approved_by: null },
  ],
  can_approve: false,
  refusal: "already_approved",
  final: false,
};

describe("ApprovalRouting", () => {
  it("names who is next, the deputy instead of the approver, and why not you", () => {
    renderWithIntl(<ApprovalRouting routing={ROUTING} />);

    expect(screen.getByText("Next to approve: Paul Wagner")).toBeTruthy();
    expect(
      screen.getByText("Paul Wagner: approved by Paul Wagner"),
    ).toBeTruthy();
    expect(screen.getByText("Zoe Koch: open, deputy Paul Wagner")).toBeTruthy();
    expect(screen.getByText(/You already approved/)).toBeTruthy();
  });
});

const RULES = {
  rules: [
    {
      id: "r1",
      cost_centre: null,
      above_amount: "5000.00",
      approver: PAUL,
      second_approver: ZOE,
    },
  ],
  approvers: [PAUL, ZOE],
  cost_centres: ["IT"],
};

describe("ApprovalRulesView", () => {
  it("lets approvers add and delete", () => {
    renderWithIntl(<ApprovalRulesView data={RULES} add={noop} remove={noop} />);

    expect(screen.getByRole("cell", { name: "€5,000.00" })).toBeTruthy();
    expect(screen.getByRole("form", { name: "Add rule" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Delete" })).toBeTruthy();
  });

  it("only shows the rules to others", () => {
    renderWithIntl(
      <ApprovalRulesView data={RULES} add={null} remove={noop} />,
      { locale: "de" },
    );

    expect(screen.queryByRole("button")).toBeNull();
    expect(
      screen.getByText("Nur Freigeber können die Regeln ändern."),
    ).toBeTruthy();
  });
});

describe("DeputySettings", () => {
  it("offers the other approvers as deputy and shows who acts", () => {
    renderWithIntl(
      <DeputySettings
        deputies={[
          {
            approver: PAUL,
            deputy: ZOE,
            starts_on: "2026-12-01",
            ends_on: "2026-12-05",
            active: true,
          },
        ]}
        userId={PAUL.id}
        approvers={[PAUL, ZOE]}
        actions={{ save: noop, remove: noop }}
      />,
    );

    expect(
      screen.getByText(/Zoe Koch acts for Paul Wagner from Dec 1, 2026/),
    ).toBeTruthy();
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Zoe Koch",
    ]);
    expect(
      screen.getByRole("button", { name: "Remove my deputy" }),
    ).toBeTruthy();
  });
});

describe("routing forms", () => {
  it("sends a decimal comma as a point and empty choices as null", () => {
    const form = new FormData();
    form.set("cost_centre", " ");
    form.set("above_amount", "1000,50");
    form.set("approver_id", "p");
    form.set("second_approver_id", "");

    expect(ruleFromForm(form)).toEqual({
      cost_centre: null,
      above_amount: "1000.50",
      approver_id: "p",
      second_approver_id: null,
    });
    expect(deputyFromForm(new FormData())).toEqual({
      deputy_id: "",
      starts_on: "",
      ends_on: "",
    });
  });
});
