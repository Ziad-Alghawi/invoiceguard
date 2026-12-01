"use client";

import { useLocale, useTranslations } from "next-intl";
import { useActionState } from "react";

import type { ActionState } from "@/app/actions";
import { ActionButton } from "@/components/action-button";
import type { ApprovalRules, Person } from "@/lib/approvals";
import { formatAmount } from "@/lib/invoices";

const INITIAL: ActionState = { error: null };
const INPUT = "h-9 rounded-md border bg-background px-2 text-sm";

function PersonSelect({
  name,
  label,
  people,
  none,
}: {
  name: string;
  label: string;
  people: Person[];
  /** The text of the empty choice; without it a person is required. */
  none?: string;
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      {label}
      <select name={name} required={none === undefined} className={INPUT}>
        {none !== undefined && <option value="">{none}</option>}
        {people.map((person) => (
          <option key={person.id} value={person.id}>
            {person.name}
          </option>
        ))}
      </select>
    </label>
  );
}

/**
 * The approval rules (ADR-037): a table for everyone, adding and deleting for approvers. The API
 * enforces the same.
 */
export function ApprovalRulesView({
  data,
  add,
  remove,
}: {
  data: ApprovalRules;
  /** Null for a user who may only read. */
  add:
    ((state: ActionState, formData: FormData) => Promise<ActionState>) | null;
  remove: (ruleId: string) => Promise<ActionState>;
}) {
  const t = useTranslations("Approvals");
  const locale = useLocale();
  const [state, run, pending] = useActionState(
    add ?? (async () => INITIAL),
    INITIAL,
  );
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-base font-semibold">{t("rules")}</h2>
      {data.rules.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("noRules")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b">
                <th className="py-1 pr-3">{t("costCentre")}</th>
                <th className="py-1 pr-3">{t("above")}</th>
                <th className="py-1 pr-3">{t("approver")}</th>
                <th className="py-1 pr-3">{t("secondApprover")}</th>
                {add && (
                  <th className="py-1">
                    <span className="sr-only">{t("delete")}</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {data.rules.map((rule) => (
                <tr key={rule.id} className="border-b">
                  <td className="py-1 pr-3">
                    {rule.cost_centre ?? t("allCostCentres")}
                  </td>
                  <td className="py-1 pr-3">
                    {formatAmount(rule.above_amount, "EUR", locale)}
                  </td>
                  <td className="py-1 pr-3">{rule.approver.name}</td>
                  <td className="py-1 pr-3">
                    {rule.second_approver?.name ?? "–"}
                  </td>
                  {add && (
                    <td className="py-1">
                      <ActionButton
                        action={remove.bind(null, rule.id)}
                        label={t("delete")}
                        pendingLabel={t("deleting")}
                      />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {add === null ? (
        <p className="text-sm text-muted-foreground">{t("readOnly")}</p>
      ) : (
        <form
          action={run}
          aria-label={t("addRule")}
          className="flex flex-col gap-3"
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-sm">
              {t("costCentreOptional")}
              <input
                name="cost_centre"
                list="cost-centres"
                maxLength={20}
                className={INPUT}
              />
              <datalist id="cost-centres">
                {data.cost_centres.map((code) => (
                  <option key={code} value={code} />
                ))}
              </datalist>
            </label>
            <label className="flex flex-col gap-1 text-sm">
              {t("above")}
              <input
                name="above_amount"
                inputMode="decimal"
                pattern="[0-9]+([.,][0-9]{1,2})?"
                required
                className={INPUT}
              />
            </label>
            <PersonSelect
              name="approver_id"
              label={t("approver")}
              people={data.approvers}
            />
            <PersonSelect
              name="second_approver_id"
              label={t("secondApprover")}
              people={data.approvers}
              none={t("noSecond")}
            />
          </div>
          <button
            type="submit"
            disabled={pending}
            className="inline-flex h-9 items-center justify-center self-start rounded-md border px-4 text-sm font-medium disabled:opacity-50"
          >
            {t("addRule")}
          </button>
          {state.error && (
            <p role="alert" className="text-sm text-destructive">
              {state.error}
            </p>
          )}
        </form>
      )}
    </section>
  );
}
