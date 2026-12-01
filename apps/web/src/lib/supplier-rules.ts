/** Learned supplier rules (ADR-039): `GET /suppliers/{id}/rules`. */

export type SupplierRule = {
  id: string;
  line_key: string;
  example_text: string;
  account: string;
  account_name: string;
  version: number;
  active: boolean;
  accepted_by: string;
  accepted_at: string;
};

export type RuleSuggestion = {
  line_key: string;
  example_text: string;
  account: string;
  account_name: string;
  invoices: number;
  corrections: number;
};

export type SupplierRules = {
  rules: SupplierRule[];
  suggestions: RuleSuggestion[];
};
