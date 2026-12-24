import { useLocale, useTranslations } from "next-intl";
import { Fragment, type ReactNode } from "react";

import { CreditNoteBadge } from "@/components/credit-note-badge";
import { StatusLabel } from "@/components/status-badge";
import {
  formatAmount,
  formatDateTime,
  formatDay,
  type InvoiceDetail,
} from "@/lib/invoices";
import { documentValue, invoiceFormat } from "@/lib/review-notes";

const LINK =
  "rounded underline underline-offset-4 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** Who sent the invoice, how much and until when; everything else about the file in small text. */
export function InvoiceHeader({
  invoice,
  children,
}: {
  invoice: InvoiceDetail;
  /** The approver's rerun, when there is one. */
  children?: ReactNode;
}) {
  const t = useTranslations("Invoice");
  const queue = useTranslations("Queue");
  const locale = useLocale();
  const value = (code: string) => documentValue(invoice.fields, code);
  const supplier = value("BT-27");
  const number = value("BT-1");
  const gross = value("BT-112");
  const due = value("BT-9");
  const items: { key: string; node: ReactNode }[] = [
    { key: "number", node: number },
    { key: "format", node: invoiceFormat(invoice) },
    {
      key: "received",
      node: t("received", { date: formatDateTime(invoice.created_at, locale) }),
    },
    {
      key: "file",
      node: supplier && (
        <span className="text-xs break-all">{invoice.original_filename}</span>
      ),
    },
    {
      key: "download",
      node: (
        <a href={`/invoices/${invoice.id}/file`} className={LINK}>
          {t("download")}
        </a>
      ),
    },
    {
      key: "archive",
      node: (
        <a href={`/invoices/${invoice.id}/archive`} className={LINK}>
          {t("archive")}
        </a>
      ),
    },
    {
      key: "cost",
      node:
        invoice.llm_calls > 0 &&
        t("llmCalls", {
          count: invoice.llm_calls,
          cost: invoice.llm_cost_usd,
        }),
    },
  ].filter(({ node }) => Boolean(node));

  return (
    <header className="flex flex-col gap-3">
      <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-2">
        <h1 className="min-w-0 font-heading text-2xl font-semibold tracking-tight break-words sm:text-3xl">
          {supplier ?? invoice.original_filename}
        </h1>
        <div className="flex flex-col gap-0.5 sm:items-end">
          {gross && (
            <p className="text-2xl font-semibold tabular-nums sm:text-3xl">
              {formatAmount(gross, value("BT-5"), locale)}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {due && (
              <p className="text-sm text-muted-foreground">
                {queue("due", { date: formatDay(due, locale, false) })}
              </p>
            )}
            <StatusLabel status={invoice.status} />
            <CreditNoteBadge typeCode={value("BT-3")} />
          </div>
        </div>
      </div>
      <p className="flex flex-wrap items-baseline gap-x-1.5 gap-y-1 text-sm text-muted-foreground">
        {items.map(({ key, node }, index) => (
          <Fragment key={key}>
            {index > 0 && <span aria-hidden="true">·</span>}
            <span className="min-w-0 break-words">{node}</span>
          </Fragment>
        ))}
      </p>
      {children}
    </header>
  );
}
