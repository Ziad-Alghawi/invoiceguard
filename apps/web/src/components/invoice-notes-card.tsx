"use client";

import { Check, Info } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";

import { formatAmount } from "@/lib/invoices";
import { cn } from "@/lib/utils";

/** The places on the invoice a note can point at. */
export type InvoiceArea = "order" | "lines" | "totals" | "bank";

export type NoteTone = "ok" | "ask" | "info";

/** Amounts as decimal strings and ISO dates, as the API sends them. */
export type InvoiceData = {
  supplier: string;
  number: string;
  format: string;
  issueDate: string;
  dueDate: string;
  order: string;
  currency: string;
  lines: {
    description: string;
    quantity: number;
    unitPrice: string;
    net: string;
  }[];
  net: string;
  vatRate: number;
  vat: string;
  gross: string;
  iban: string;
};

export type InvoiceNote = {
  area: InvoiceArea;
  tone: NoteTone;
  title: ReactNode;
  detail?: string;
};

/** A button that only shows what would happen: the result line and, for a message, its draft. */
export type NoteAction = { label: string; result: string; draft?: string };

const BADGE: Record<NoteTone, string> = {
  ok: "bg-ok",
  ask: "bg-ask",
  info: "bg-info",
};

const AREA: Record<NoteTone, string> = {
  ok: "bg-ok-soft data-active:bg-ok/20 data-active:ring-ok",
  ask: "bg-ask-soft data-active:bg-ask/20 data-active:ring-ask",
  info: "bg-info-soft data-active:bg-info/20 data-active:ring-info",
};

const NOTE: Record<NoteTone, string> = {
  ok: "data-active:bg-ok-soft",
  ask: "data-active:bg-ask-soft",
  info: "data-active:bg-info-soft",
};

/** German in both languages, as on the real invoice. */
const PAPER = {
  title: "Rechnung",
  number: "Rechnungsnr.",
  date: "Datum",
  order: "Ihre Bestellung",
  item: "Leistung",
  amount: "Betrag €",
  net: "Netto",
  vat: "USt",
  total: "Gesamt",
  due: "Zahlbar bis",
  iban: "IBAN",
} as const;

/** "19.11.2026" or "19 Nov 2026"; without the year "19.11." or "19 Nov". */
function formatDay(isoDate: string, locale: string, withYear = true): string {
  const german = locale === "de";
  return new Intl.DateTimeFormat(german ? "de-DE" : "en-GB", {
    day: german ? "2-digit" : "numeric",
    month: german ? "2-digit" : "short",
    year: withYear ? "numeric" : undefined,
    timeZone: "UTC",
  }).format(new Date(isoDate));
}

function Badge({ number, tone }: { number: number; tone: NoteTone }) {
  return (
    <span
      className={cn(
        "flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold text-background tabular-nums",
        BADGE[tone],
      )}
    >
      {number}
    </span>
  );
}

/** The invoice as a sheet of paper, with German labels as on the real one. */
function Paper({
  invoice,
  notes,
  active,
}: {
  invoice: InvoiceData;
  notes: InvoiceNote[];
  active: InvoiceArea | null;
}) {
  const locale = useLocale();
  const amount = (value: string) =>
    formatAmount(value, invoice.currency, locale);

  const area = (name: InvoiceArea, children: ReactNode) => {
    const index = notes.findIndex((note) => note.area === name);
    const note = notes[index];
    return (
      <div
        data-area={name}
        data-active={(note && active === name) || undefined}
        className={cn(
          "relative rounded-md p-2 pr-8 ring-[1.5px] ring-transparent transition-colors",
          note && AREA[note.tone],
        )}
      >
        {children}
        {note && (
          <span className="absolute top-1.5 right-1.5">
            <Badge number={index + 1} tone={note.tone} />
          </span>
        )}
      </div>
    );
  };

  const row = (label: string, value: string, strong = false) => (
    <div
      className={cn("flex justify-between gap-3", strong && "font-semibold")}
    >
      <dt>{label}</dt>
      <dd className="text-right tabular-nums">{value}</dd>
    </div>
  );

  return (
    <div className="bg-secondary p-4">
      <div
        lang="de"
        className="paper flex flex-col gap-2 rounded-sm bg-card p-3 text-xs leading-relaxed text-foreground shadow-sm"
      >
        <div className="px-2 pt-1">
          <p className="font-semibold">{invoice.supplier}</p>
          <p className="mt-2 font-heading text-base font-semibold">
            {PAPER.title}
          </p>
          <dl>
            {row(PAPER.number, invoice.number)}
            {row(PAPER.date, formatDay(invoice.issueDate, locale))}
          </dl>
        </div>
        {area("order", <dl>{row(PAPER.order, invoice.order)}</dl>)}
        {area(
          "lines",
          <>
            <p className="flex justify-between gap-3 text-muted-foreground">
              <span>{PAPER.item}</span>
              <span>{PAPER.amount}</span>
            </p>
            <ul className="flex flex-col gap-1">
              {invoice.lines.map((line) => (
                <li
                  key={line.description}
                  className="flex justify-between gap-3"
                >
                  <span>
                    {line.description}
                    <span className="block text-muted-foreground">
                      {[line.quantity, amount(line.unitPrice)].join(" × ")}
                    </span>
                  </span>
                  <span className="tabular-nums">
                    {formatAmount(line.net, null, locale)}
                  </span>
                </li>
              ))}
            </ul>
          </>,
        )}
        {area(
          "totals",
          <dl>
            {row(PAPER.net, amount(invoice.net))}
            {row(`${PAPER.vat} ${invoice.vatRate} %`, amount(invoice.vat))}
            {row(PAPER.total, amount(invoice.gross), true)}
          </dl>,
        )}
        {area(
          "bank",
          <dl>
            {row(PAPER.due, formatDay(invoice.dueDate, locale))}
            <dt>{PAPER.iban}</dt>
            <dd className="font-mono text-[11px]">
              {invoice.iban.replace(/(.{4})(?=.)/g, "$1 ")}
            </dd>
          </dl>,
        )}
      </div>
    </div>
  );
}

/** The buttons, or after a click what would have happened, with a way back. */
function Actions({ actions }: { actions: NoteAction[] }) {
  const t = useTranslations("InvoiceNotes");
  const [chosen, setChosen] = useState<NoteAction | null>(null);
  // Undo puts the keyboard focus back on the buttons; the first render must not take it.
  const [undone, setUndone] = useState(false);
  return (
    <div className="mt-auto pt-2">
      <div role="status" className="text-sm">
        {chosen && (
          <>
            <p className="font-medium">{chosen.result}</p>
            {chosen.draft && (
              <p
                lang="de"
                className="mt-2 rounded-lg border bg-background p-3 text-xs leading-relaxed whitespace-pre-line"
              >
                {chosen.draft}
              </p>
            )}
          </>
        )}
      </div>
      {chosen ? (
        <button
          type="button"
          autoFocus
          onClick={() => {
            setChosen(null);
            setUndone(true);
          }}
          className="mt-2 rounded text-sm underline underline-offset-4"
        >
          {t("undo")}
        </button>
      ) : (
        <div className="flex flex-wrap gap-2">
          {actions.map((action, index) => (
            <button
              key={action.label}
              type="button"
              autoFocus={undone && index === 0}
              onClick={() => setChosen(action)}
              className={cn(
                "min-h-10 rounded-lg px-4 py-2 text-sm font-medium transition-colors",
                index === 0
                  ? "bg-primary text-primary-foreground hover:bg-primary/90"
                  : "border bg-card hover:bg-muted",
              )}
            >
              {action.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/**
 * An invoice with short numbered notes that point at the place on it (ADR-043). Hovering or
 * focusing a note highlights its area. Give it a `key` per invoice, so its state starts fresh.
 */
export function InvoiceNotesCard({
  invoice,
  summary,
  notes,
  actions,
}: {
  invoice: InvoiceData;
  summary: string;
  notes: InvoiceNote[];
  actions: NoteAction[];
}) {
  const t = useTranslations("InvoiceNotes");
  const locale = useLocale();
  const [active, setActive] = useState<InvoiceArea | null>(null);
  const open = notes.filter((note) => note.tone === "ask").length;
  const SummaryIcon = open > 0 ? Info : Check;

  return (
    <article className="@container overflow-hidden rounded-2xl border bg-card text-card-foreground shadow-sm">
      <header className="flex items-start justify-between gap-4 border-b px-5 py-4">
        <div>
          <h3 className="font-heading font-semibold">{invoice.supplier}</h3>
          <p className="text-xs text-muted-foreground">
            {invoice.number} · {invoice.format}
          </p>
        </div>
        <div className="shrink-0 text-right">
          <p className="font-semibold tabular-nums">
            {formatAmount(invoice.gross, invoice.currency, locale)}
          </p>
          <p className="text-xs text-muted-foreground">
            {t("due", { date: formatDay(invoice.dueDate, locale, false) })}
          </p>
        </div>
      </header>
      <div className="grid @xl:grid-cols-2">
        <Paper invoice={invoice} notes={notes} active={active} />
        <div className="flex flex-col gap-3 p-4">
          <p
            className={cn(
              "flex gap-2 rounded-lg p-3 text-sm font-medium",
              open > 0
                ? "bg-ask-soft text-ask"
                : "bg-accent text-accent-foreground",
            )}
          >
            <SummaryIcon
              aria-hidden="true"
              className="mt-0.5 size-4 shrink-0"
            />
            {summary}
          </p>
          <p className="text-xs text-muted-foreground">
            {open > 0
              ? t("notesOpen", { count: notes.length, open })
              : t("notesFine", { count: notes.length })}
          </p>
          <ol className="-mx-2 flex flex-col">
            {notes.map((note, index) => (
              <li
                key={note.area}
                className="animate-in duration-450 fill-mode-both fade-in motion-reduce:animate-none"
                style={{ animationDelay: `${index * 0.12}s` }}
              >
                <button
                  type="button"
                  data-active={active === note.area || undefined}
                  onMouseEnter={() => setActive(note.area)}
                  onMouseLeave={() => setActive(null)}
                  onFocus={() => setActive(note.area)}
                  onBlur={() => setActive(null)}
                  onClick={() => setActive(note.area)}
                  className={cn(
                    "flex w-full cursor-default gap-2.5 rounded-lg p-2 text-left text-sm transition-colors",
                    NOTE[note.tone],
                  )}
                >
                  <Badge number={index + 1} tone={note.tone} />
                  <span>
                    {note.title}
                    {note.detail && (
                      <span className="mt-1 block text-xs leading-relaxed text-muted-foreground">
                        {note.detail}
                      </span>
                    )}
                  </span>
                </button>
              </li>
            ))}
          </ol>
          <Actions actions={actions} />
        </div>
      </div>
    </article>
  );
}
