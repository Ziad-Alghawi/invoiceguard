import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { formatAmount, formatDate } from "@/lib/invoices";
import type { DueList, DueSort } from "@/lib/payments";

/** The open approved invoices with their discount and due dates, and the euros at stake. */
export function DueTable({ list, sort }: { list: DueList; sort: DueSort }) {
  const t = useTranslations("Payments");
  const locale = useLocale();
  const date = (value: string | null) =>
    value === null ? "–" : formatDate(value, locale);

  function sortHeader(column: DueSort, label: "skontoDate" | "dueDate") {
    return (
      <th
        scope="col"
        aria-sort={sort === column ? "ascending" : undefined}
        className="py-2 font-medium"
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
                <th scope="col" className="py-2 font-medium">
                  {t("invoice")}
                </th>
                <th scope="col" className="py-2 text-right font-medium">
                  {t("amountDue")}
                </th>
                {sortHeader("skonto", "skontoDate")}
                <th scope="col" className="py-2 text-right font-medium">
                  {t("skontoAmount")}
                </th>
                {sortHeader("due", "dueDate")}
              </tr>
            </thead>
            <tbody>
              {list.invoices.map((invoice) => (
                <tr key={invoice.id} className="border-t align-top">
                  <td className="py-2 pr-3">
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
                  <td className="py-2 pr-3 text-right whitespace-nowrap tabular-nums">
                    {formatAmount(invoice.amount_due, invoice.currency, locale)}
                  </td>
                  <td className="py-2 pr-3 whitespace-nowrap">
                    {date(invoice.skonto_date)}
                  </td>
                  <td className="py-2 pr-3 text-right whitespace-nowrap tabular-nums">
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
                  <td className="py-2 whitespace-nowrap">
                    {date(invoice.due_date)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
