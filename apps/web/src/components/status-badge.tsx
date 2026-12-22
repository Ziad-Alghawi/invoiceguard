import { useTranslations } from "next-intl";

import type { CheckStatus, InvoiceStatus } from "@/lib/invoices";
import { cn } from "@/lib/utils";

const GOOD = "border-ok/30 bg-ok-soft text-ok";
const BAD = "border-destructive/30 bg-destructive/10 text-destructive";
const WARN = "border-ask/40 bg-ask-soft text-ask";
const NEUTRAL = "border-border bg-muted text-muted-foreground";

const INVOICE_STYLES: Record<InvoiceStatus, string> = {
  ready: GOOD,
  approved: GOOD,
  blocked: BAD,
  failed: BAD,
  rejected: NEUTRAL,
  awaiting_extraction: WARN,
  override_requested: WARN,
  received: NEUTRAL,
  processing: NEUTRAL,
};

const CHECK_STYLES: Record<CheckStatus, string> = {
  passed: GOOD,
  failed: BAD,
  warning: WARN,
  skipped: NEUTRAL,
};

const BADGE =
  "inline-flex w-fit items-center rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap";

export function StatusBadge({ status }: { status: InvoiceStatus }) {
  const t = useTranslations("Codes.invoiceStatus");
  return <span className={cn(BADGE, INVOICE_STYLES[status])}>{t(status)}</span>;
}

export function CheckStatusBadge({ status }: { status: CheckStatus }) {
  const t = useTranslations("Codes.checkStatus");
  return <span className={cn(BADGE, CHECK_STYLES[status])}>{t(status)}</span>;
}
