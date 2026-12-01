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
  /** Not approved yet, with an open discount. */
  waiting: DueInvoice[];
};

/** Why an open invoice is not on a payment list (payment_list.py). */
export type SkipReason =
  "unknown_supplier" | "no_payee_iban" | "iban_not_verified" | "nothing_to_pay";

/** `POST /payments/lists` as the API returns it. */
export type PaymentListCreated = {
  id: string | null;
  invoice_count: number;
  skipped: {
    invoice_id: string;
    supplier: string;
    invoice_number: string;
    reason: SkipReason;
  }[];
};

export type PaymentListState = {
  error: string | null;
  list: {
    /** Null when every open invoice was left out: there is no file then. */
    id: string | null;
    invoiceCount: number;
    skipped: {
      invoiceId: string;
      number: string;
      supplier: string;
      reason: SkipReason;
    }[];
  } | null;
};

/** Where the browser downloads a list (through the web server, never the API). */
export function paymentListHref(id: string): string {
  return `/payments/lists/${id}/file`;
}
