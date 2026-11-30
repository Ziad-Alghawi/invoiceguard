import { useTranslations } from "next-intl";

import { cn } from "@/lib/utils";
import { type ErrorClass, isTaxItem, type TaxEvidence } from "@/lib/tax";

const CLASS_STYLES: Record<ErrorClass, string> = {
  content: "border-destructive/30 bg-destructive/10 text-destructive",
  format: "border-amber-500/40 bg-amber-500/10 text-amber-800",
  business_rule: "border-border bg-muted text-muted-foreground",
};

/**
 * The tax-rule findings (ADR-033): which required detail is missing, the law, the error class
 * and what it means for input VAT, in the UI language. The finding's own message is the API's
 * text (English, ADR-027) and may quote KoSIT, so it is shown as text only.
 */
export function TaxFindings({ evidence }: { evidence: TaxEvidence }) {
  const t = useTranslations("TaxFindings");
  const { findings, notReadable, smallAmount, profile } = evidence;
  return (
    <div className="mt-2 flex flex-col gap-2" data-testid="tax-findings">
      {profile && (
        <p className="text-xs text-muted-foreground">
          {t("profile", { name: t(`profileName.${profile}`) })}
        </p>
      )}
      {smallAmount && (
        <p className="text-xs text-muted-foreground">{t("smallAmount")}</p>
      )}
      {findings.length > 0 && (
        <ul className="flex flex-col gap-2">
          {findings.map((finding, index) => (
            <li
              key={`${finding.item}-${index}`}
              className="rounded border bg-background p-2"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={cn(
                    "inline-flex w-fit items-center rounded-md border px-2 py-0.5 text-xs font-medium",
                    CLASS_STYLES[finding.errorClass],
                  )}
                >
                  {t(`class.${finding.errorClass}`)}
                </span>
                <span className="font-medium">
                  {isTaxItem(finding.item)
                    ? t(`item.${finding.item}`)
                    : finding.item}
                </span>
                <span className="text-xs text-muted-foreground">
                  {[finding.rule, ...finding.codes].join(" · ")}
                </span>
              </div>
              <p className="mt-1 text-xs">
                {t(`effect.${finding.errorClass}`)}
              </p>
              <p className="mt-1 text-xs text-muted-foreground" lang="en">
                {finding.message}
              </p>
            </li>
          ))}
        </ul>
      )}
      {notReadable.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {t("notReadable", {
            items: notReadable
              .map((item) => (isTaxItem(item) ? t(`item.${item}`) : item))
              .join(", "),
          })}
        </p>
      )}
    </div>
  );
}
