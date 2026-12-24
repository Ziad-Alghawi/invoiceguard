import { useTranslations } from "next-intl";

import { PdfXmlFindings } from "@/components/pdf-xml-findings";
import { PoLineTable } from "@/components/po-line-table";
import { TaxFindings } from "@/components/tax-findings";
import type { InvoiceCheck } from "@/lib/invoices";
import { PDF_XML_CHECK_TYPE, pdfXmlEvidence } from "@/lib/pdf-xml";
import { PO_MATCH_CHECK_TYPE, poLines } from "@/lib/po-lines";
import { TAX_CHECK_TYPE, taxEvidence } from "@/lib/tax";

/**
 * What a check found: its evidence view, the API's message, which stays English (ADR-027), and
 * the raw evidence last.
 */
export function CheckDetails({ check }: { check: InvoiceCheck }) {
  const t = useTranslations("Checks");
  return (
    <div className="text-sm">
      {check.type === TAX_CHECK_TYPE && (
        <TaxFindings evidence={taxEvidence(check.evidence)} />
      )}
      {check.type === PDF_XML_CHECK_TYPE && (
        <PdfXmlFindings evidence={pdfXmlEvidence(check.evidence)} />
      )}
      {check.type === PO_MATCH_CHECK_TYPE && (
        <PoLineTable lines={poLines(check.evidence)} />
      )}
      <p
        className="mt-2 text-xs leading-relaxed break-words text-muted-foreground"
        lang="en"
      >
        {check.message}
      </p>
      {Object.keys(check.evidence).length > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer text-xs text-muted-foreground">
            {t("evidence")}
          </summary>
          <pre className="mt-1 overflow-x-auto rounded bg-muted p-2 text-xs">
            {JSON.stringify(check.evidence, null, 2)}
          </pre>
        </details>
      )}
    </div>
  );
}
