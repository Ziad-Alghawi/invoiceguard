import { ArrowRight, Check } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { RESULTS_URL } from "@/components/landing/links";
import { WayIn } from "@/components/landing/way-in";
import { formatAmount } from "@/lib/invoices";
import { SAMPLES } from "@/lib/landing-samples";
import { cn } from "@/lib/utils";

const CONTENT = "mx-auto w-full max-w-[1200px] px-6";

function Heading({ id, children }: { id: string; children: ReactNode }) {
  return (
    <h2
      id={id}
      className="max-w-2xl font-heading text-3xl leading-tight font-semibold tracking-[-0.025em] text-balance sm:text-4xl"
    >
      {children}
    </h2>
  );
}

export function Formats() {
  const t = useTranslations("Home.formats");
  return (
    <section aria-label={t("label")} className={CONTENT}>
      <ul className="flex flex-col justify-between gap-x-8 gap-y-3 border-y sm:flex-row sm:flex-wrap py-5 text-sm font-medium">
        <li>{t("read")}</li>
        <li>{t("validator")}</li>
        <li>{t("export")}</li>
        <li>{t("openSource")}</li>
      </ul>
    </section>
  );
}

function Step({
  title,
  text,
  children,
}: {
  title: string;
  text: string;
  children: ReactNode;
}) {
  return (
    <li>
      <div className="flex h-[200px] flex-col justify-center rounded-[20px] bg-secondary p-5 text-xs">
        {children}
      </div>
      <h3 className="mt-5 font-heading text-lg font-semibold">{title}</h3>
      <p className="mt-1 text-pretty text-muted-foreground">{text}</p>
    </li>
  );
}

function MailRow({
  from,
  text,
  muted = false,
}: {
  from: string;
  text: string;
  muted?: boolean;
}) {
  return (
    <li
      className={cn(
        "px-3 py-2",
        muted && "bg-muted text-muted-foreground italic",
      )}
    >
      <p className={cn("truncate", !muted && "font-semibold")}>{from}</p>
      <p className="truncate text-muted-foreground">{text}</p>
    </li>
  );
}

export function Steps() {
  const t = useTranslations("Home.steps");
  const locale = useLocale();
  const { office, courier } = SAMPLES;
  const notes = [
    t("noteOrder", { order: office.order }),
    t("notePrices"),
    t("noteVat"),
    t("noteBank"),
  ];
  return (
    <section
      id="so-gehts"
      aria-labelledby="steps-title"
      className={cn(CONTENT, "scroll-mt-6 py-24")}
    >
      <Heading id="steps-title">{t("title")}</Heading>
      <ol className="mt-12 grid gap-10 md:grid-cols-3 md:gap-8">
        <Step title={t("arriveTitle")} text={t("arriveText")}>
          <ul className="divide-y overflow-hidden rounded-xl border bg-card">
            {[office, courier].map(({ supplier, number }) => (
              <MailRow
                key={number}
                from={supplier}
                text={t("mailInvoice", { file: `${number}.xml` })}
              />
            ))}
            <MailRow from={t("newsletter")} text={t("newsletterText")} muted />
          </ul>
        </Step>
        <Step title={t("notesTitle")} text={t("notesText")}>
          <ol className="flex flex-col gap-2 rounded-xl border bg-card p-4">
            {notes.map((note, index) => (
              <li key={note} className="flex items-center gap-2.5">
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-ok text-[11px] font-semibold text-background">
                  {index + 1}
                </span>
                {note}
              </li>
            ))}
          </ol>
        </Step>
        <Step title={t("approveTitle")} text={t("approveText")}>
          <div className="rounded-xl border bg-card p-4">
            <p className="flex justify-between gap-3 text-sm font-semibold">
              <span>{office.supplier}</span>
              <span className="shrink-0 tabular-nums">
                {formatAmount(office.gross, office.currency, locale)}
              </span>
            </p>
            <p className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 font-medium text-primary-foreground">
              <Check aria-hidden="true" className="size-3.5" />
              {t("approved")}
            </p>
            <p className="mt-2 text-muted-foreground">{t("approvedText")}</p>
          </div>
        </Step>
      </ol>
    </section>
  );
}

/**
 * On wide screens the parts are grid items: the titles share the first row (`className` sets their
 * column), the boxes the second, where they fill the height so the arrows point at their middle.
 */
function Flow({
  title,
  items,
  className,
}: {
  title: string;
  items: string[];
  className: string;
}) {
  return (
    <div className="md:contents">
      <h3
        className={cn(
          "mb-3 text-sm font-medium text-sidebar-foreground md:row-start-1 md:mb-0",
          className,
        )}
      >
        {title}
      </h3>
      <ul className="flex flex-col gap-3 md:row-start-2 md:self-stretch">
        {items.map((item) => (
          <li
            key={item}
            className="flex flex-1 items-center rounded-xl border border-white/14 bg-white/6 px-4 py-3 text-sm"
          >
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

function FlowArrow() {
  return (
    <ArrowRight
      aria-hidden="true"
      className="hidden size-6 text-sidebar-foreground md:row-start-2 md:block"
    />
  );
}

/** The petrol band uses the sidebar colours: petrol with light text in both themes. */
export function Connections() {
  const t = useTranslations("Home.connections");
  return (
    <section
      id="anbindung"
      aria-labelledby="connections-title"
      className="bg-sidebar py-24 text-sidebar-accent-foreground"
    >
      <div className={CONTENT}>
        <Heading id="connections-title">{t("title")}</Heading>
        <p className="mt-4 text-lg text-sidebar-foreground">{t("subline")}</p>
        <div className="mt-12 grid items-center gap-8 md:grid-cols-[1fr_auto_1.3fr_auto_1fr] md:gap-x-6 md:gap-y-3">
          <Flow
            title={t("in")}
            items={[t("mailbox"), t("upload")]}
            className="md:col-start-1"
          />
          <FlowArrow />
          <div className="rounded-[20px] bg-accent p-6 text-accent-foreground md:row-start-2">
            <h3 className="font-heading text-xl font-semibold">InvoiceGuard</h3>
            <p className="mt-2">{t("middle")}</p>
            <p className="mt-4 border-t border-accent-foreground/20 pt-4 text-sm">
              {t.rich("lookup", {
                strong: (chunks) => <strong>{chunks}</strong>,
              })}
            </p>
          </div>
          <FlowArrow />
          <Flow
            title={t("out")}
            items={[t("booking"), t("payments"), t("replies")]}
            className="md:col-start-5"
          />
        </div>
        <p className="mt-12 max-w-2xl text-sm text-pretty text-sidebar-foreground">
          {t("limits")}
        </p>
      </div>
    </section>
  );
}

export function Principles() {
  const t = useTranslations("Home.principles");
  const items = ["prepare", "decide", "rules", "log"] as const;
  return (
    <section
      id="grundsaetze"
      aria-labelledby="principles-title"
      className={cn(CONTENT, "scroll-mt-6 py-24")}
    >
      <Heading id="principles-title">{t("title")}</Heading>
      <ul className="mt-12 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
        {items.map((item) => (
          <li key={item} className="border-t-2 border-primary pt-4">
            <h3 className="font-semibold">{t(`${item}Title`)}</h3>
            <p className="mt-1 text-pretty text-muted-foreground">
              {t(`${item}Text`)}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The values are in the messages; they come from docs/results.md. */
export function Tests() {
  const t = useTranslations("Home.tests");
  const rows = ["fraud", "clean", "attacks", "fields"] as const;
  return (
    <section
      aria-labelledby="tests-title"
      className={cn(
        CONTENT,
        "grid items-start gap-10 pb-24 lg:grid-cols-[2fr_3fr]",
      )}
    >
      <div>
        <Heading id="tests-title">{t("title")}</Heading>
        <p className="mt-4 text-lg text-muted-foreground">{t("text")}</p>
        <a
          href={RESULTS_URL}
          className="mt-4 inline-block font-medium text-primary underline underline-offset-4"
        >
          {t("link")}
        </a>
      </div>
      <div className="overflow-hidden rounded-2xl border bg-card">
        <table aria-labelledby="tests-title" className="w-full text-left">
          <thead className="text-sm text-muted-foreground">
            <tr>
              <th scope="col" className="px-5 py-3 font-medium">
                {t("test")}
              </th>
              <th scope="col" className="px-5 py-3 text-right font-medium">
                {t("result")}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row} className="border-t">
                <th scope="row" className="px-5 py-4 font-normal">
                  {t(row)}
                </th>
                <td className="px-5 py-4 text-right font-semibold whitespace-nowrap tabular-nums">
                  {t(`${row}Value`)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function CallToAction() {
  const t = useTranslations("Home.cta");
  return (
    <section aria-labelledby="cta-title" className={cn(CONTENT, "pb-24")}>
      <div className="flex flex-wrap items-center justify-between gap-8 rounded-[28px] bg-accent p-8 text-accent-foreground sm:p-12">
        <div>
          <Heading id="cta-title">{t("title")}</Heading>
          <p className="mt-3 text-lg">{t("text")}</p>
        </div>
        <WayIn only="reviewer" />
      </div>
    </section>
  );
}
