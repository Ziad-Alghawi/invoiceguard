import { useLocale, useTranslations } from "next-intl";

import type { PoLine } from "@/lib/po-lines";
import { cn } from "@/lib/utils";

/** The narrow layout: line number and article first, below them quantity, price and result. */
const ROW = "@max-sm:grid @max-sm:grid-cols-[2rem_3fr_4fr_6fr]";
const CELL = {
  line: "py-1 pr-2",
  item: "py-1 pr-2 wrap-anywhere @max-sm:col-span-3 @max-sm:pr-0",
  quantity: "py-1 pr-2 @max-sm:col-start-2",
  price: "py-1 pr-2",
  result: "py-1",
} as const;

/**
 * Each invoice line against the purchase order (ADR-039): matched, or what differs. The item
 * names come from the invoice or the order, so they are shown as text only. In a
 * narrow column (phones, or beside the document at 1024 px) the article gets a line of its own
 * above the numbers and the result, so nothing scrolls sideways.
 */
export function PoLineTable({ lines }: { lines: PoLine[] }) {
  const t = useTranslations("PoLines");
  const locale = useLocale();
  if (lines.length === 0) {
    return null;
  }
  const amount = (value: string | null) => {
    if (value === null) {
      return "–";
    }
    return new Intl.NumberFormat(locale, { maximumFractionDigits: 4 }).format(
      Number(value),
    );
  };
  // Wraps after the slash only.
  const pair = (invoiced: string | null, ordered: string | null) =>
    `${amount(invoiced)}\u00a0/ ${amount(ordered)}`;
  return (
    <div className="@container mt-2">
      <table
        role="table"
        className="w-full text-xs @max-sm:block"
        aria-label={t("title")}
      >
        <caption className="caption-top @max-sm:block pb-1 text-left text-muted-foreground">
          {t("pairs")}
        </caption>
        <thead role="rowgroup" className="@max-sm:block">
          <tr role="row" className={cn("text-left text-muted-foreground", ROW)}>
            {(["line", "item", "quantity", "price", "result"] as const).map(
              (column) => (
                <th
                  key={column}
                  role="columnheader"
                  scope="col"
                  className={cn("font-medium", CELL[column])}
                >
                  {t(column)}
                </th>
              ),
            )}
          </tr>
        </thead>
        <tbody role="rowgroup" className="@max-sm:block">
          {lines.map((line) => (
            <tr
              key={`${line.lineNo}-${line.orderLine}`}
              role="row"
              className={cn("border-t align-top", ROW)}
            >
              <td role="cell" className={cn("tabular-nums", CELL.line)}>
                {line.lineNo ?? "–"}
              </td>
              <td role="cell" className={CELL.item}>
                {line.item}
                <span className="block text-muted-foreground">
                  {line.orderLine === null
                    ? null
                    : line.matchedBy === null
                      ? t("orderLine", { line: line.orderLine })
                      : t("orderLineBy", {
                          line: line.orderLine,
                          by: t(`by.${line.matchedBy}`),
                        })}
                </span>
              </td>
              <td role="cell" className={cn("tabular-nums", CELL.quantity)}>
                {pair(line.invoicedQuantity, line.orderedQuantity)}
              </td>
              <td role="cell" className={cn("tabular-nums", CELL.price)}>
                {pair(line.invoicedPrice, line.orderedPrice)}
              </td>
              <td
                role="cell"
                className={cn(
                  "font-medium",
                  CELL.result,
                  line.failed && "text-destructive",
                )}
              >
                {line.results.length === 0
                  ? t("matched")
                  : line.results.map((name) => t(`results.${name}`)).join(", ")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
