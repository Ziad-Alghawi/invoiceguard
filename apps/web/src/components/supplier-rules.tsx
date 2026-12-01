import { useLocale, useTranslations } from "next-intl";

import type { ActionState } from "@/app/actions";
import { ActionButton } from "@/components/action-button";
import { formatDate } from "@/lib/invoices";
import type { SupplierRules as Rules } from "@/lib/supplier-rules";

type Action = () => Promise<ActionState>;

export type RuleActions = {
  accept: (lineKey: string, account: string) => Action;
  setActive: (ruleId: string, active: boolean) => Action;
  remove: (ruleId: string) => Action;
};

/**
 * A supplier's booking rules and the suggestions from people's corrections (ADR-039). `actions`
 * is null for a reviewer: only an approver accepts, switches or deletes. Item names come from
 * invoices and are shown as text only.
 */
export function SupplierRules({
  rules: { rules, suggestions },
  actions,
}: {
  rules: Rules;
  actions: RuleActions | null;
}) {
  const t = useTranslations("SupplierRules");
  const locale = useLocale();
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="text-muted-foreground">{t("hint")}</p>
      {actions === null && (
        <p className="text-muted-foreground">{t("readOnly")}</p>
      )}
      {suggestions.length > 0 && (
        <ul className="flex flex-col gap-2" aria-label={t("suggestions")}>
          {suggestions.map((found) => (
            <li
              key={`${found.line_key}-${found.account}`}
              className="flex flex-col gap-2 rounded-md border p-3"
            >
              <p>
                {t("suggestion", {
                  item: found.example_text,
                  account: found.account,
                  name: found.account_name,
                  invoices: found.invoices,
                  corrections: found.corrections,
                })}
              </p>
              {actions && (
                <ActionButton
                  action={actions.accept(found.line_key, found.account)}
                  label={t("accept")}
                  pendingLabel={t("saving")}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {rules.length === 0 ? (
        <p className="text-muted-foreground">{t("none")}</p>
      ) : (
        <ul className="flex flex-col gap-2" aria-label={t("rules")}>
          {rules.map((rule) => (
            <li key={rule.id} className="flex flex-col gap-2 border-t pt-2">
              <p className="font-medium">
                {t("rule", {
                  item: rule.example_text,
                  account: rule.account,
                  name: rule.account_name,
                })}
              </p>
              <p className="text-muted-foreground">
                {t(rule.active ? "activeLine" : "offLine", {
                  version: rule.version,
                  by: rule.accepted_by,
                  date: formatDate(rule.accepted_at.slice(0, 10), locale),
                })}
              </p>
              {actions && (
                <div className="flex gap-2">
                  <ActionButton
                    action={actions.setActive(rule.id, !rule.active)}
                    label={t(rule.active ? "switchOff" : "switchOn")}
                    pendingLabel={t("saving")}
                  />
                  <ActionButton
                    action={actions.remove(rule.id)}
                    label={t("delete")}
                    pendingLabel={t("saving")}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
