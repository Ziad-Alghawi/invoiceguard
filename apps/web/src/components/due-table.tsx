import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { formatAmount, formatDate } from "@/lib/invoices";
import type { DueInvoice, DueList, DueSort } from "@/lib/payments";

/** One row per invoice: number and supplier, amount, discount and dates. */
function Rows({ invoices }: { invoices: DueInvoice[] }) {
  const t = useTranslations("Payments");
  const locale = useLocale();
  const date = (value: string | null) =>
    value === null ? "–" : formatDate(value, locale);
  return (
    <tbody>
      {invoices.map((invoice) => (
        <tr key={invoice.id} className="border-t align-top">
          <td className="py-2 pr-4">
            <Link
              href={`/invoices/${invoice.id}`}
              className="font-medium underline-offset-4 hover:underline"
            >
              {invoice.invoice_number}
            </Link>
            <span className="block text-xs text-muted-foreground">
              {invoice.supplier}
            </span>
          </td>
          <td className="py-2 pr-4 text-right whitespace-nowrap tabular-nums">
            {formatAmount(invoice.amount_due, invoice.currency, locale)}
          </td>
          <td className="py-2 pr-4 whitespace-nowrap">
            {date(invoice.skonto_date)}
          </td>
          <td className="py-2 pr-4 text-right whitespace-nowrap tabular-nums">
            {invoice.skonto_amount === null
              ? "–"
              : t("discount", {
                  amount: formatAmount(
                    invoice.skonto_amount,
                    invoice.currency,
                    locale,
                  ),
                  percent: Number(invoice.skonto_percent),
                })}
          </td>
          <td className="py-2 whitespace-nowrap">{date(invoice.due_date)}</td>
        </tr>
      ))}
    </tbody>
  );
}

/**
 * The open approved invoices with their discount and due dates, the euros at stake, and the
 * invoices whose discount runs while they wait for approval.
 */
export function DueTable({ list, sort }: { list: DueList; sort: DueSort }) {
  const t = useTranslations("Payments");
  const locale = useLocale();

  function sortHeader(column: DueSort, label: "skontoDate" | "dueDate") {
    return (
      <th
        scope="col"
        aria-sort={sort === column ? "ascending" : undefined}
        className="py-2 pr-4 font-medium last:pr-0"
      >
        <Link
          href={`/payments?sort=${column}`}
          className="underline underline-offset-4"
        >
          {t(label)}
        </Link>
      </th>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <dl className="w-fit rounded-md border px-4 py-3">
        <dt className="text-sm text-muted-foreground">{t("atStake")}</dt>
        <dd className="text-2xl font-semibold tabular-nums">
          {formatAmount(list.at_stake_eur, "EUR", locale)}
        </dd>
      </dl>
      {list.invoices.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("empty")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-muted-foreground">
                <th scope="col" className="py-2 pr-4 font-medium">
                  {t("invoice")}
                </th>
                <th scope="col" className="py-2 pr-4 text-right font-medium">
                  {t("amountDue")}
                </th>
                {sortHeader("skonto", "skontoDate")}
                <th scope="col" className="py-2 pr-4 text-right font-medium">
                  {t("skontoAmount")}
                </th>
                {sortHeader("due", "dueDate")}
              </tr>
            </thead>
            <Rows invoices={list.invoices} />
          </table>
        </div>
      )}
      {list.waiting.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-base font-semibold">{t("waiting")}</h2>
          <p className="text-sm text-muted-foreground">{t("waitingIntro")}</p>
          <div className="overflow-x-auto">
            <table aria-label={t("waiting")} className="w-full text-sm">
              <thead>
                <tr className="text-left text-muted-foreground">
                  <th scope="col" className="py-2 pr-4 font-medium">
                    {t("invoice")}
                  </th>
                  <th scope="col" className="py-2 pr-4 text-right font-medium">
                    {t("amountDue")}
                  </th>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    {t("skontoDate")}
                  </th>
                  <th scope="col" className="py-2 pr-4 text-right font-medium">
                    {t("skontoAmount")}
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    {t("dueDate")}
                  </th>
                </tr>
              </thead>
              <Rows invoices={list.waiting} />
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
