import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";

import { formatDateTime } from "@/lib/invoices";
import { linkedInvoices, type Mail, sender } from "@/lib/mails";

/** Received mails, newest first, with their sorted type and the invoices they brought. */
export function MailsTable({ mails }: { mails: Mail[] }) {
  const t = useTranslations("Mails");
  const types = useTranslations("Codes.mailType");
  const locale = useLocale();
  if (mails.length === 0) {
    return <p className="text-sm text-muted-foreground">{t("empty")}</p>;
  }
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-muted-foreground">
          <th scope="col" className="py-2 font-medium">
            {t("received")}
          </th>
          <th scope="col" className="py-2 font-medium">
            {t("type")}
          </th>
          <th scope="col" className="py-2 font-medium">
            {t("mail")}
          </th>
          <th scope="col" className="py-2 font-medium">
            {t("invoices")}
          </th>
        </tr>
      </thead>
      <tbody>
        {mails.map((mail) => {
          const invoices = linkedInvoices(mail);
          return (
            <tr key={mail.id} className="border-t align-top">
              <td className="py-2 pr-3 whitespace-nowrap">
                {formatDateTime(mail.received_at, locale)}
              </td>
              <td className="py-2 pr-3">
                {mail.mail_type ? types(mail.mail_type) : t("unsorted")}
                {mail.type_source && (
                  <span className="block text-xs text-muted-foreground">
                    {t(`by.${mail.type_source}`)}
                  </span>
                )}
              </td>
              <td className="py-2 pr-3 break-words">
                <Link
                  href={`/mails/${mail.id}`}
                  className="underline underline-offset-4"
                >
                  {mail.subject ?? t("noSubject")}
                </Link>
                <span className="block text-xs text-muted-foreground">
                  {sender(mail) ?? t("unknownSender")}
                </span>
              </td>
              <td className="py-2">
                {invoices.length === 0 ? (
                  <span className="text-muted-foreground">{t("none")}</span>
                ) : (
                  <ul className="flex flex-col gap-1">
                    {invoices.map((id, index) => (
                      <li key={id}>
                        <Link
                          href={`/invoices/${id}`}
                          className="underline underline-offset-4"
                        >
                          {t("invoiceLink", { number: index + 1 })}
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
