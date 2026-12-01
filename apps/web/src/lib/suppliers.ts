/** The supplier screen (P3c), as `/suppliers` returns it. Bank accounts are read-only. */

import type { CheckStatus, InvoiceStatus } from "@/lib/invoices";

export type Supplier = {
  id: string;
  name: string;
  vat_id: string;
  street: string;
  postal_code: string;
  city: string;
  country_code: string;
  contact_email: string | null;
  phone: string | null;
  email_domains: string[];
  cost_centre: string | null;
};

export type SupplierListItem = Supplier & { invoice_count: number };

export type SupplierDetail = Supplier & {
  bank_accounts: {
    iban: string;
    verified: boolean;
    since: string;
    verified_by: string | null;
  }[];
  invoice_count: number;
  invoices: {
    id: string;
    status: InvoiceStatus;
    original_filename: string;
    created_at: string;
    number: string | null;
    issue_date: string | null;
    gross_total: string | null;
    currency: string | null;
  }[];
  findings: {
    invoice_id: string;
    invoice_number: string | null;
    type: string;
    status: CheckStatus;
    message: string;
  }[];
  /** Open bank change requests (ADR-035). */
  bank_changes: {
    invoice_id: string;
    invoice_number: string | null;
    iban: string;
    created_at: string;
  }[];
};

/** The master data an approver edits, as `PUT /suppliers/{id}` takes it. */
export function supplierFromForm(formData: FormData) {
  const text = (name: string) => {
    const value = formData.get(name);
    return typeof value === "string" ? value.trim() : "";
  };
  return {
    name: text("name"),
    street: text("street"),
    postal_code: text("postal_code"),
    city: text("city"),
    country_code: text("country_code"),
    contact_email: text("contact_email") || null,
    phone: text("phone") || null,
    email_domains: text("email_domains")
      .split(/[\s,;]+/)
      .filter(Boolean),
    cost_centre: text("cost_centre") || null,
  };
}
