/**
 * The tax-rule check's evidence (ADR-033, `checks/tax.py`): its findings with item, law, error
 * class and the EN 16931 rules behind them. Read defensively: evidence is JSON from the API.
 */

export const TAX_CHECK_TYPE = "tax_rules";

/** The `ErrorClass` values of the API. */
export const ERROR_CLASSES = ["format", "business_rule", "content"] as const;
export type ErrorClass = (typeof ERROR_CLASSES)[number];

/** The items of `checks/tax.py`, plus the two kinds of KoSIT finding. */
export const TAX_ITEMS = [
  "parties",
  "tax_id",
  "invoice_number",
  "goods_or_services",
  "delivery_date",
  "net_by_rate",
  "rate_and_tax",
  "exemption_note",
  "reverse_charge_note",
  "reverse_charge_vat",
  "schema",
  "business_rule",
  "profile",
] as const;
export type TaxItem = (typeof TAX_ITEMS)[number];

/** The `Profile` values of the API (`parsing/profile.py`). */
export const PROFILES = [
  "minimum",
  "basic_wl",
  "basic",
  "en16931",
  "extended",
  "xrechnung",
] as const;
export type Profile = (typeof PROFILES)[number];

export type TaxFinding = {
  item: string;
  rule: string;
  message: string;
  codes: string[];
  errorClass: ErrorClass;
};

export type TaxEvidence = {
  smallAmount: boolean;
  /** The guideline ID's profile (ADR-034); null when unknown or not from XML. */
  profile: Profile | null;
  findings: TaxFinding[];
  notReadable: string[];
};

function isErrorClass(value: unknown): value is ErrorClass {
  return (ERROR_CLASSES as readonly unknown[]).includes(value);
}

export function isTaxItem(value: string): value is TaxItem {
  return (TAX_ITEMS as readonly string[]).includes(value);
}

function profile(value: unknown): Profile | null {
  return PROFILES.find((known) => known === value) ?? null;
}

function strings(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((entry): entry is string => typeof entry === "string")
    : [];
}

function finding(value: unknown): TaxFinding | null {
  if (typeof value !== "object" || value === null) return null;
  const entry = value as Record<string, unknown>;
  if (
    typeof entry.item !== "string" ||
    typeof entry.rule !== "string" ||
    typeof entry.message !== "string" ||
    !isErrorClass(entry.error_class)
  ) {
    return null;
  }
  return {
    item: entry.item,
    rule: entry.rule,
    message: entry.message,
    codes: strings(entry.codes),
    errorClass: entry.error_class,
  };
}

export function taxEvidence(evidence: Record<string, unknown>): TaxEvidence {
  const findings = Array.isArray(evidence.findings)
    ? evidence.findings
        .map(finding)
        .filter((entry): entry is TaxFinding => entry !== null)
    : [];
  return {
    smallAmount: evidence.regime === "small_amount",
    profile: profile(evidence.profile),
    findings,
    notReadable: strings(evidence.not_readable),
  };
}
