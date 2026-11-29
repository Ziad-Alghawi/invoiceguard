import type { Metadata } from "next";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { retryJob } from "@/app/actions";
import { ActionButton } from "@/components/action-button";
import { apiFetch, ApiError, errorMessage } from "@/lib/api";
import { formatDateTime } from "@/lib/invoices";
import type { Job } from "@/lib/jobs";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("Metadata"))("jobs") };
}

const LIMIT = 100;

/** Failed jobs for approvers (ADR-030): every attempt failed; "Run again" queues it anew. */
async function FailedJobs() {
  const t = await getTranslations("Jobs");
  const kinds = await getTranslations("Codes.jobKind");
  const locale = await getLocale();
  const response = await apiFetch(`/jobs?status=failed&limit=${LIMIT}`);
  if (response.status === 403) {
    return <p className="text-sm text-muted-foreground">{t("forbidden")}</p>;
  }
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  const jobs = (await response.json()) as Job[];
  if (jobs.length === 0) {
    return <p className="text-sm text-muted-foreground">{t("empty")}</p>;
  }
  return (
    <table className="w-full text-sm">
      <thead>
        <tr className="text-left text-muted-foreground">
          <th scope="col" className="py-2 font-medium">
            {t("failedAt")}
          </th>
          <th scope="col" className="py-2 font-medium">
            {t("kind")}
          </th>
          <th scope="col" className="py-2 font-medium">
            {t("error")}
          </th>
          <th scope="col" className="py-2 font-medium">
            <span className="sr-only">{t("actions")}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {jobs.map((job) => (
          <tr key={job.id} className="border-t align-top">
            <td className="py-2 pr-3 whitespace-nowrap">
              {job.finished_at ? formatDateTime(job.finished_at, locale) : ""}
            </td>
            <td className="py-2 pr-3">
              {kinds(job.kind)}
              <span className="block text-xs text-muted-foreground">
                {t("attempts", {
                  attempts: job.attempts,
                  max: job.max_attempts,
                })}
              </span>
              {job.invoice_id && (
                <Link
                  href={`/invoices/${job.invoice_id}`}
                  className="text-xs underline underline-offset-4"
                >
                  {t("openInvoice")}
                </Link>
              )}
              {job.mail_id && (
                <Link
                  href={`/mails/${job.mail_id}`}
                  className="text-xs underline underline-offset-4"
                >
                  {t("openMail")}
                </Link>
              )}
            </td>
            <td className="py-2 pr-3 font-mono text-xs break-all">
              {job.last_error}
            </td>
            <td className="py-2">
              <ActionButton
                action={retryJob.bind(null, job.id)}
                label={t("retry")}
                pendingLabel={t("retrying")}
              />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function JobsPage() {
  const t = useTranslations("Jobs");
  const common = useTranslations("Common");
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-xl font-semibold">{t("title")}</h1>
      <p className="text-sm text-muted-foreground">{t("intro")}</p>
      <Suspense
        fallback={
          <p className="text-sm text-muted-foreground">{common("loading")}</p>
        }
      >
        <FailedJobs />
      </Suspense>
    </main>
  );
}
