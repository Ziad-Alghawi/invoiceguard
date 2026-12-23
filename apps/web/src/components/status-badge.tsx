import { useTranslations } from "next-intl";

import type { CheckStatus, InvoiceStatus } from "@/lib/invoices";
import { cn } from "@/lib/utils";

const GOOD = "border-ok/30 bg-ok-soft text-ok";
const BAD = "border-destructive/30 bg-destructive/10 text-destructive";
const WARN = "border-ask/40 bg-ask-soft text-ask";
const NEUTRAL = "border-border bg-muted text-muted-foreground";

type Tone = "ok" | "ask" | "error" | "neutral";

const INVOICE_TONES: Record<InvoiceStatus, Tone> = {
  ready: "ok",
  approved: "ok",
  blocked: "ask",
  override_requested: "ask",
  awaiting_extraction: "ask",
  failed: "error",
  rejected: "neutral",
  received: "neutral",
  processing: "neutral",
};

const TONE_BADGE: Record<Tone, string> = {
  ok: GOOD,
  ask: WARN,
  error: BAD,
  neutral: NEUTRAL,
};

const TONE_TEXT: Record<Tone, string> = {
  ok: "text-ok",
  ask: "text-ask",
  error: "text-destructive",
  neutral: "text-muted-foreground",
};

const TONE_DOT: Record<Tone, string> = {
  ok: "bg-ok",
  ask: "bg-ask",
  error: "bg-destructive",
  neutral: "bg-muted-foreground",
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
  return (
    <span className={cn(BADGE, TONE_BADGE[INVOICE_TONES[status]])}>
      {t(status)}
    </span>
  );
}

/** The status as plain small text, for the invoice list. */
export function StatusLabel({ status }: { status: InvoiceStatus }) {
  const t = useTranslations("Codes.invoiceStatus");
  return (
    <p className={cn("text-xs font-medium", TONE_TEXT[INVOICE_TONES[status]])}>
      {t(status)}
    </p>
  );
}

/** Decoration only: the row says the same in words. */
export function StatusDot({ status }: { status: InvoiceStatus }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "mt-2 size-2 shrink-0 rounded-full",
        TONE_DOT[INVOICE_TONES[status]],
      )}
    />
  );
}

export function CheckStatusBadge({ status }: { status: CheckStatus }) {
  const t = useTranslations("Codes.checkStatus");
  return <span className={cn(BADGE, CHECK_STYLES[status])}>{t(status)}</span>;
}
