import Link from "next/link";
import { notFound } from "next/navigation";
import { useTranslations } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { ApiError, apiGet } from "@/lib/api";
import { formatDateTime } from "@/lib/invoices";
import { isMailId, type MailDetail, sender } from "@/lib/mails";

async function load(id: string): Promise<MailDetail> {
  try {
    return await apiGet<MailDetail>(`/mails/${id}`);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      notFound();
    }
    throw error;
  }
}

/**
 * One mail (ADR-031). Everything shown is untrusted text from the sender: rendered as text,
 * links never made clickable, no HTML.
 */
async function Detail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!isMailId(id)) {
    notFound();
  }
  const mail = await load(id);
  const t = await getTranslations("Mails");
  const types = await getTranslations("Codes.mailType");
  const outcomes = await getTranslations("Codes.attachmentOutcome");
  const locale = await getLocale();
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-xl font-semibold break-words">
          {mail.subject ?? t("noSubject")}
        </h1>
        <p className="text-sm text-muted-foreground break-words">
          {t("fromAt", {
            from: sender(mail) ?? t("unknownSender"),
            date: formatDateTime(mail.received_at, locale),
          })}
        </p>
        <p className="text-sm">
          {t("typeIs", {
            type: mail.mail_type ? types(mail.mail_type) : t("unsorted"),
          })}
          {mail.type_source && ` (${t(`by.${mail.type_source}`)})`}
        </p>
        {mail.status !== "received" && (
          <p className="text-sm text-amber-800">{t(`status.${mail.status}`)}</p>
        )}
      </div>
      {mail.injection_findings.length > 0 && (
        <p role="alert" className="text-sm text-destructive">
          {t("injection", {
            rules: mail.injection_findings
              .map((finding) => finding.rule)
              .join(", "),
          })}
        </p>
      )}
      <section className="flex flex-col gap-2">
        <h2 className="text-base font-semibold">{t("attachments")}</h2>
        {mail.attachments.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("none")}</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {mail.attachments.map((attachment) => (
              <li key={attachment.position} className="break-words">
                {attachment.filename} · {outcomes(attachment.outcome)}
                {attachment.invoice_id && (
                  <>
                    {" · "}
                    <Link
                      href={`/invoices/${attachment.invoice_id}`}
                      className="underline underline-offset-4"
                    >
                      {t("openInvoice")}
                    </Link>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="flex flex-col gap-2">
        <h2 className="text-base font-semibold">{t("text")}</h2>
        <pre className="max-h-[60vh] overflow-auto rounded-md border bg-muted p-3 text-sm whitespace-pre-wrap break-words">
          {mail.body_text ?? t("noText")}
        </pre>
      </section>
    </div>
  );
}

export default function MailPage({ params }: PageProps<"/mails/[id]">) {
  const t = useTranslations("Mails");
  const common = useTranslations("Common");
  return (
    <main className="flex flex-col gap-4">
      <Link href="/mails" className="text-sm underline underline-offset-4">
        {t("back")}
      </Link>
      <Suspense
        fallback={
          <p className="text-sm text-muted-foreground">{common("loading")}</p>
        }
      >
        <Detail params={params} />
      </Suspense>
    </main>
  );
}
