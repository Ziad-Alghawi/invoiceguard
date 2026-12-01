import { useLocale, useTranslations } from "next-intl";

import type { PoLine } from "@/lib/po-lines";

/**
 * Each invoice line against the purchase order (ADR-039): matched, or what differs. The item
 * names come from the invoice or the order, so they are shown as text only.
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
  const pair = (invoiced: string | null, ordered: string | null) =>
    `${amount(invoiced)} / ${amount(ordered)}`;
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full text-xs" aria-label={t("title")}>
        <thead>
          <tr className="text-left text-muted-foreground">
            {(["line", "item", "quantity", "price", "result"] as const).map(
              (column) => (
                <th key={column} scope="col" className="py-1 pr-2 font-medium">
                  {t(column)}
                </th>
              ),
            )}
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr
              key={`${line.lineNo}-${line.orderLine}`}
              className="border-t align-top"
            >
              <td className="py-1 pr-2 tabular-nums">{line.lineNo ?? "–"}</td>
              <td className="py-1 pr-2 break-words">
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
              <td className="py-1 pr-2 whitespace-nowrap tabular-nums">
                {pair(line.invoicedQuantity, line.orderedQuantity)}
              </td>
              <td className="py-1 pr-2 whitespace-nowrap tabular-nums">
                {pair(line.invoicedPrice, line.orderedPrice)}
              </td>
              <td
                className={
                  line.failed
                    ? "py-1 font-medium text-destructive"
                    : "py-1 font-medium"
                }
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
