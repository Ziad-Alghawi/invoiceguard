import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { useCheckTypeLabel } from "@/components/check-type-label";
import { CreditNoteBadge } from "@/components/credit-note-badge";
import { StatusDot, StatusLabel } from "@/components/status-badge";
import { StatusReason } from "@/components/status-reason";
import {
  ageInDays,
  formatAmount,
  formatDay,
  invoiceReason,
  type QueueItem,
} from "@/lib/invoices";
import { needsLook, queueNote } from "@/lib/queue";

/** Why the invoice needs a look, in a few words. */
export function InvoiceNote({ invoice }: { invoice: QueueItem }) {
  const t = useTranslations("Queue.notes");
  const checkType = useCheckTypeLabel();
  const note = queueNote(invoice);
  if (note === null) {
    return <StatusReason reason={invoiceReason(invoice)} />;
  }
  return (
    <>
      {note.key === "other"
        ? t("other", { label: checkType(note.check) })
        : t(note.key)}
      {note.more > 0 && ` · ${t("more", { count: note.more })}`}
    </>
  );
}

function DueLine({ invoice }: { invoice: QueueItem }) {
  const t = useTranslations("Queue");
  const locale = useLocale();
  return invoice.due_date === null
    ? t("noDueDate")
    : t("due", { date: formatDay(invoice.due_date, locale, false) });
}

/** The line below the supplier: the note, the reason of a past decision, or the due date. */
function SecondLine({ invoice }: { invoice: QueueItem }) {
  if (needsLook(invoice)) {
    return (
      <p className="text-sm text-ask">
        <InvoiceNote invoice={invoice} />
      </p>
    );
  }
  return (
    <p className="text-sm text-muted-foreground">
      {invoice.status !== "ready" && invoice.status_reason ? (
        <StatusReason reason={invoiceReason(invoice)} />
      ) : (
        <DueLine invoice={invoice} />
      )}
    </p>
  );
}

/** One card of invoices. The file link covers its whole row (`after:inset-0`). */
export function InvoiceCard({
  title,
  titleHidden = false,
  invoices,
  now,
  showStatus = false,
}: {
  title: ReactNode;
  titleHidden?: boolean;
  invoices: QueueItem[];
  now: Date;
  showStatus?: boolean;
}) {
  const t = useTranslations("Queue");
  const locale = useLocale();
  return (
    <div className="overflow-hidden rounded-2xl border bg-card text-card-foreground">
      <table className="w-full text-left">
        <caption
          className={
            titleHidden
              ? "sr-only"
              : "border-b px-4 py-3 text-left font-heading font-semibold sm:px-5"
          }
        >
          <h2>{title}</h2>
        </caption>
        <thead className="sr-only">
          <tr>
            <th scope="col">{t("supplier")}</th>
            <th scope="col">{t("gross")}</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {invoices.map((invoice) => (
            <tr
              key={invoice.id}
              className="relative align-top transition-colors hover:bg-muted"
            >
              <td className="py-3.5 pr-3 pl-4 sm:pl-5">
                <div className="flex gap-3">
                  <StatusDot status={invoice.status} />
                  <div className="flex min-w-0 flex-col items-start gap-0.5">
                    <p className="font-medium wrap-anywhere">
                      {invoice.supplier ?? t("noSupplier")}{" "}
                      <CreditNoteBadge typeCode={invoice.type_code} />
                    </p>
                    <SecondLine invoice={invoice} />
                    <Link
                      href={`/invoices/${invoice.id}`}
                      data-queue-link
                      className="text-xs wrap-anywhere text-muted-foreground outline-none after:absolute after:inset-0 after:rounded-2xl focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring"
                    >
                      {invoice.original_filename}
                    </Link>
                  </div>
                </div>
              </td>
              <td className="py-3.5 pr-4 text-right whitespace-nowrap tabular-nums sm:pr-5">
                <p className="font-medium">
                  {invoice.gross_total === null
                    ? "–"
                    : formatAmount(
                        invoice.gross_total,
                        invoice.currency,
                        locale,
                      )}
                </p>
                <p className="text-xs text-muted-foreground">
                  {t("ageDays", { days: ageInDays(invoice.created_at, now) })}
                </p>
                {showStatus && <StatusLabel status={invoice.status} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
