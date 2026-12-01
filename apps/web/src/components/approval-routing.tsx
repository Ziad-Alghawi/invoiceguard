import { useTranslations } from "next-intl";

import type { Routing } from "@/lib/approvals";

/**
 * Who has to approve the invoice under the approval rules, who already did, and who is next
 * (ADR-037). Shown only when a rule applies.
 */
export function ApprovalRouting({ routing }: { routing: Routing }) {
  const t = useTranslations("Routing");
  const open = routing.steps.filter((step) => step.approved_by === null);
  const next = open.map((step) => step.deputy?.name ?? step.approver.name);
  return (
    <div className="flex flex-col gap-2 text-sm">
      {routing.cost_centre && (
        <p className="text-muted-foreground">
          {t("costCentre", { code: routing.cost_centre })}
        </p>
      )}
      {next.length > 0 && (
        <p className="font-medium">{t("next", { names: next.join(", ") })}</p>
      )}
      <ul className="list-disc pl-5">
        {routing.steps.map((step) => (
          <li key={step.approver.id}>
            {step.approved_by
              ? t("done", {
                  name: step.approver.name,
                  by: step.approved_by.name,
                })
              : step.deputy
                ? t("openDeputy", {
                    name: step.approver.name,
                    deputy: step.deputy.name,
                  })
                : t("open", { name: step.approver.name })}
          </li>
        ))}
      </ul>
      {routing.refusal && (
        <p className="text-muted-foreground">
          {t(`refusal.${routing.refusal}`)}
        </p>
      )}
      {routing.can_approve && !routing.final && <p>{t("firstOfTwo")}</p>}
    </div>
  );
}
