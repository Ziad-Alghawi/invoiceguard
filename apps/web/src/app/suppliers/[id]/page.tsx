import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { useTranslations } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";
import { Suspense } from "react";

import {
  acceptSupplierRule,
  deleteSupplierRule,
  saveSupplier,
  switchSupplierRule,
} from "@/app/actions";
import { StatusBadge } from "@/components/status-badge";
import { SupplierForm } from "@/components/supplier-form";
import { SupplierRules } from "@/components/supplier-rules";
import { apiGet, ApiError } from "@/lib/api";
import { isCheckType } from "@/lib/codes";
import {
  formatAmount,
  formatDate,
  isInvoiceId,
  type User,
} from "@/lib/invoices";
import type { SupplierRules as Rules } from "@/lib/supplier-rules";
import type { SupplierDetail } from "@/lib/suppliers";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("Metadata"))("suppliers") };
}

function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section aria-label={title} className="flex flex-col gap-2">
      <h2 className="text-base font-semibold">{title}</h2>
      {children}
    </section>
  );
}

async function load(id: string): Promise<[SupplierDetail, User, Rules]> {
  try {
    return await Promise.all([
      apiGet<SupplierDetail>(`/suppliers/${id}`),
      apiGet<User>("/auth/me"),
      apiGet<Rules>(`/suppliers/${id}/rules`),
    ]);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      notFound();
    }
    throw error;
  }
}

async function Detail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  // Supplier ids are UUIDs like invoice ids.
  if (!isInvoiceId(id)) {
    notFound();
  }
  const [supplier, user, rules] = await load(id);
  const t = await getTranslations("Suppliers");
  const checkTypes = await getTranslations("Codes.checkType");
  const checkStatuses = await getTranslations("Codes.checkStatus");
  const locale = await getLocale();

  return (
    <>
      <div className="flex flex-col gap-1">
        <h1 className="text-xl font-semibold">{supplier.name}</h1>
        <p className="text-sm text-muted-foreground">
          {t("vatIdLine", { vatId: supplier.vat_id })}
        </p>
      </div>
      <Section title={t("masterData")}>
        <SupplierForm
          supplier={supplier}
          save={
            user.role === "approver"
              ? saveSupplier.bind(null, supplier.id)
              : null
          }
        />
      </Section>
      <Section title={t("bankAccounts")}>
        <p className="text-sm text-muted-foreground">{t("bankAccountsHint")}</p>
        {supplier.bank_accounts.length === 0 ? (
          <p className="text-sm">{t("noBankAccounts")}</p>
        ) : (
          <ul className="flex flex-col gap-1 text-sm">
            {supplier.bank_accounts.map((account) => (
              <li key={account.iban}>
                <span className="font-medium tabular-nums">{account.iban}</span>{" "}
                <span className="text-muted-foreground">
                  {t(account.verified ? "verifiedSince" : "unverifiedSince", {
                    date: formatDate(account.since, locale),
                    by: account.verified_by ?? "–",
                  })}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title={t("rules")}>
        <SupplierRules
          rules={rules}
          actions={
            user.role === "approver"
              ? {
                  accept: (lineKey, account) =>
                    acceptSupplierRule.bind(
                      null,
                      supplier.id,
                      lineKey,
                      account,
                    ),
                  setActive: (ruleId, active) =>
                    switchSupplierRule.bind(null, supplier.id, ruleId, active),
                  remove: (ruleId) =>
                    deleteSupplierRule.bind(null, supplier.id, ruleId),
                }
              : null
          }
        />
      </Section>
      {supplier.bank_changes.length > 0 && (
        <Section title={t("openBankChanges")}>
          <ul className="flex flex-col gap-1 text-sm">
            {supplier.bank_changes.map((change) => (
              <li key={`${change.invoice_id}-${change.iban}`}>
                <Link
                  href={`/invoices/${change.invoice_id}`}
                  className="font-medium underline underline-offset-4"
                >
                  {change.invoice_number ?? change.invoice_id}
                </Link>{" "}
                <span className="tabular-nums">{change.iban}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title={t("findings")}>
        {supplier.findings.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("noFindings")}</p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {supplier.findings.map((finding) => (
              <li key={`${finding.invoice_id}-${finding.type}`}>
                <Link
                  href={`/invoices/${finding.invoice_id}`}
                  className="font-medium underline underline-offset-4"
                >
                  {finding.invoice_number ?? finding.invoice_id}
                </Link>{" "}
                {isCheckType(finding.type)
                  ? checkTypes(finding.type)
                  : finding.type}
                <span aria-hidden="true">·</span>{" "}
                {checkStatuses(finding.status)}
                <p className="text-muted-foreground">{finding.message}</p>
              </li>
            ))}
          </ul>
        )}
      </Section>
      <Section title={t("history", { count: supplier.invoice_count })}>
        {supplier.invoices.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("noInvoices")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-muted-foreground">
                  <th scope="col" className="py-2 pr-4 font-medium">
                    {t("invoiceNumber")}
                  </th>
                  <th scope="col" className="py-2 pr-4 font-medium">
                    {t("issueDate")}
                  </th>
                  <th scope="col" className="py-2 pr-4 text-right font-medium">
                    {t("gross")}
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    {t("status")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {supplier.invoices.map((invoice) => (
                  <tr key={invoice.id} className="border-t">
                    <td className="py-2 pr-4">
                      <Link
                        href={`/invoices/${invoice.id}`}
                        className="underline-offset-4 hover:underline"
                      >
                        {invoice.number ?? invoice.original_filename}
                      </Link>
                    </td>
                    <td className="py-2 pr-4 whitespace-nowrap">
                      {invoice.issue_date === null
                        ? "–"
                        : formatDate(invoice.issue_date, locale)}
                    </td>
                    <td className="py-2 pr-4 text-right whitespace-nowrap tabular-nums">
                      {invoice.gross_total === null
                        ? "–"
                        : formatAmount(
                            invoice.gross_total,
                            invoice.currency,
                            locale,
                          )}
                    </td>
                    <td className="py-2">
                      <StatusBadge status={invoice.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </>
  );
}

export default function SupplierPage({ params }: PageProps<"/suppliers/[id]">) {
  const common = useTranslations("Common");
  const t = useTranslations("Suppliers");
  return (
    <main className="flex flex-col gap-6">
      <Link href="/suppliers" className="text-sm underline underline-offset-4">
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
