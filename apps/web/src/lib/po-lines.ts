/** The order match per line (ADR-039): `lines` in the `po_match` check's evidence. */

export const PO_MATCH_CHECK_TYPE = "po_match";

const RESULTS = [
  "price",
  "quantity",
  "unit",
  "price_unreadable",
  "not_on_order",
  "not_invoiced",
] as const;
const MATCHED_BY = ["order_line", "article", "description", "price"] as const;

export type PoResult = (typeof RESULTS)[number];

export type PoLine = {
  /** Null for an ordered line the invoice leaves out. */
  lineNo: number | null;
  item: string;
  orderLine: number | null;
  matchedBy: (typeof MATCHED_BY)[number] | null;
  /** Empty: the line matches. */
  results: PoResult[];
  failed: boolean;
  orderedQuantity: string | null;
  invoicedQuantity: string | null;
  orderedPrice: string | null;
  invoicedPrice: string | null;
};

const text = (value: unknown) => (typeof value === "string" ? value : null);
const number = (value: unknown) => (typeof value === "number" ? value : null);

/** The rows of the evidence; empty for a check without them (older results, no order). */
export function poLines(evidence: Record<string, unknown>): PoLine[] {
  const rows = Array.isArray(evidence.lines) ? evidence.lines : [];
  return rows
    .filter(
      (row): row is Record<string, unknown> =>
        typeof row === "object" && row !== null,
    )
    .map((row) => ({
      lineNo: number(row.line_no),
      item: text(row.item) ?? "",
      orderLine: number(row.order_line),
      matchedBy: MATCHED_BY.find((name) => name === row.matched_by) ?? null,
      results: RESULTS.filter(
        (result) => Array.isArray(row.results) && row.results.includes(result),
      ),
      failed: row.severity === "failed",
      orderedQuantity: text(row.ordered_quantity),
      invoicedQuantity: text(row.invoiced_quantity),
      orderedPrice: text(row.ordered_price),
      invoicedPrice: text(row.invoiced_price),
    }));
}
