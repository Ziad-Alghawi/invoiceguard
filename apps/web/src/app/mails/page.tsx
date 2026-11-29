import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { sendSampleMail } from "@/app/actions";
import { MailsTable } from "@/components/mails-table";
import { SampleMailForm } from "@/components/sample-mail-form";
import { apiFetch, ApiError, errorMessage } from "@/lib/api";
import type { Mail, SampleMail } from "@/lib/mails";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("Metadata"))("mails") };
}

const LIMIT = 100;

/** "Send sample mail", where the API has it switched on (the demo). */
async function Samples() {
  const response = await apiFetch("/mails/samples");
  if (response.status === 404) {
    return null;
  }
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  const samples = (await response.json()) as SampleMail[];
  const t = await getTranslations("Mails");
  return (
    <section className="flex flex-col gap-2 rounded-md border p-3">
      <h2 className="text-base font-semibold">{t("samplesTitle")}</h2>
      <p className="text-sm text-muted-foreground">{t("samplesIntro")}</p>
      <SampleMailForm samples={samples} send={sendSampleMail} />
    </section>
  );
}

async function Mails() {
  const t = await getTranslations("Mails");
  const response = await apiFetch(`/mails?limit=${LIMIT}`);
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  const mails = (await response.json()) as Mail[];
  const total = Number(response.headers.get("X-Total-Count") ?? mails.length);
  return (
    <>
      <p className="text-sm text-muted-foreground">
        {total > mails.length
          ? t("introLatest", { shown: mails.length, total })
          : t("introAll")}
      </p>
      <MailsTable mails={mails} />
    </>
  );
}

export default function MailsPage() {
  const t = useTranslations("Mails");
  const common = useTranslations("Common");
  const loading = (
    <p className="text-sm text-muted-foreground">{common("loading")}</p>
  );
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-xl font-semibold">{t("title")}</h1>
      <Suspense fallback={null}>
        <Samples />
      </Suspense>
      <Suspense fallback={loading}>
        <Mails />
      </Suspense>
    </main>
  );
}
