/** The Skonto and due view (ADR-036), as `GET /payments/due` returns it. */

export const DUE_SORTS = ["skonto", "due"] as const;

export type DueSort = (typeof DUE_SORTS)[number];

export function isDueSort(value: unknown): value is DueSort {
  return DUE_SORTS.some((sort) => sort === value);
}

export type DueInvoice = {
  id: string;
  supplier: string;
  invoice_number: string;
  currency: string;
  amount_due: string;
  due_date: string | null;
  /** The discount that can still be taken; all three null when there is none. */
  skonto_date: string | null;
  skonto_percent: string | null;
  skonto_amount: string | null;
};

export type DueList = {
  today: string;
  /** Open discounts on euro invoices: lost if they are paid late. */
  at_stake_eur: string;
  invoices: DueInvoice[];
};
