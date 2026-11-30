import { useTranslations } from "next-intl";

import type { PdfXmlEvidence } from "@/lib/pdf-xml";

/**
 * What the printed PDF and the XML of a hybrid invoice say differently (ADR-034). The values
 * come from the invoice, so they are shown as text only.
 */
export function PdfXmlFindings({ evidence }: { evidence: PdfXmlEvidence }) {
  const t = useTranslations("PdfXml");
  const { checkable, compared, mismatches } = evidence;
  const terms = (list: PdfXmlEvidence["compared"]) =>
    list.map((term) => t(`term.${term}`)).join(", ");
  return (
    <div className="mt-2 flex flex-col gap-2" data-testid="pdf-xml-findings">
      {!checkable && <p className="text-xs">{t("notCheckable")}</p>}
      {checkable && mismatches.length === 0 && (
        <p className="text-xs">{t("match", { terms: terms(compared) })}</p>
      )}
      {mismatches.length > 0 && (
        <>
          <p className="text-xs font-medium text-destructive">
            {t("mismatch")}
          </p>
          <ul className="flex flex-col gap-2">
            {mismatches.map((entry) => (
              <li key={entry.term} className="rounded border bg-background p-2">
                <p className="font-medium">{t(`term.${entry.term}`)}</p>
                <p className="text-xs break-all">
                  {t("xml", { value: entry.xml })}
                </p>
                <p className="text-xs break-all">
                  {entry.pdf.length > 0
                    ? t("pdf", { value: entry.pdf.join(", ") })
                    : t("notPrinted")}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
