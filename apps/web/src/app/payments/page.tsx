import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { createPaymentList } from "@/app/actions";
import { DueTable } from "@/components/due-table";
import { PaymentListButton } from "@/components/payment-list-button";
import { apiGet } from "@/lib/api";
import type { User } from "@/lib/invoices";
import { type DueList, isDueSort } from "@/lib/payments";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("Metadata"))("payments") };
}

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

async function Due({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const sort = isDueSort(params.sort) ? params.sort : "skonto";
  const [list, user] = await Promise.all([
    apiGet<DueList>(`/payments/due?sort=${sort}`),
    apiGet<User>("/auth/me"),
  ]);
  return (
    <>
      {user.role === "approver" && (
        <PaymentListButton createList={createPaymentList} />
      )}
      <DueTable list={list} sort={sort} />
    </>
  );
}

export default function PaymentsPage({
  searchParams,
}: {
  searchParams: SearchParams;
}) {
  const t = useTranslations("Payments");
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
        <Due searchParams={searchParams} />
      </Suspense>
    </main>
  );
}
