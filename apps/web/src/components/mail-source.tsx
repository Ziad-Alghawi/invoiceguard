import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { formatDateTime, type InvoiceMail } from "@/lib/invoices";
import { sender } from "@/lib/mails";

const VERDICTS = ["spf", "dkim", "dmarc"] as const;

function verdictClass(result: string | null): string {
  if (result === "pass") {
    return "border-emerald-600 text-emerald-800 dark:text-emerald-300";
  }
  if (result === null || result === "none" || result === "neutral") {
    return "text-muted-foreground";
  }
  return "border-amber-600 text-amber-800 dark:text-amber-300";
}

/**
 * Where an invoice came from (ADR-031): the mail's sender, subject and receipt, and the
 * receiving server's SPF, DKIM and DMARC verdicts. The sender's fields are untrusted text.
 * The checks list shows the sender checks with their evidence.
 */
export function MailSource({ mail }: { mail: InvoiceMail }) {
  const t = useTranslations("MailSource");
  const types = useTranslations("Codes.mailType");
  const locale = useLocale();
  const from = sender(mail) ?? t("unknownSender");
  return (
    <div className="flex flex-col gap-2 rounded-md border p-3 text-sm">
      <p>
        {t("receivedBy", {
          from,
          date: formatDateTime(mail.received_at, locale),
        })}
      </p>
      {mail.subject && (
        <p className="break-words text-muted-foreground">
          {t("subject", { subject: mail.subject })}
        </p>
      )}
      <ul aria-label={t("authentication")} className="flex flex-wrap gap-2">
        {VERDICTS.map((method) => {
          const result = mail.authentication?.[method] ?? null;
          return (
            <li
              key={method}
              className={`rounded border px-2 py-0.5 text-xs ${verdictClass(result)}`}
            >
              {t("verdict", {
                method: method.toUpperCase(),
                result: result ?? t("notReported"),
              })}
            </li>
          );
        })}
      </ul>
      <p className="flex flex-wrap gap-x-2">
        {mail.mail_type && (
          <span>{t("type", { type: types(mail.mail_type) })}</span>
        )}
        <Link
          href={`/mails/${mail.id}`}
          className="underline underline-offset-4"
        >
          {t("openMail")}
        </Link>
      </p>
    </div>
  );
}
