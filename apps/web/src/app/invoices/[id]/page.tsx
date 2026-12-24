import Link from "next/link";
import { notFound } from "next/navigation";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import {
  approve,
  confirmBankChange,
  confirmOverride,
  declineOverride,
  reopen,
  investigate,
  reject,
  rejectBankChange,
  requestOverride,
  rerunInvoice,
  submitBankChange,
} from "@/app/actions";
import { ActionButton } from "@/components/action-button";
import { AppliedRules, appliedRules } from "@/components/applied-rules";
import { ApprovalRouting } from "@/components/approval-routing";
import { AuditHistory } from "@/components/audit-history";
import { BankChangeBanner } from "@/components/bank-change-banner";
import { DecisionPanel } from "@/components/decision-panel";
import { FieldsTable } from "@/components/fields-table";
import { InvoiceDocument } from "@/components/invoice-document";
import { InvoiceHeader } from "@/components/invoice-header";
import {
  FoldSection,
  KEEP_CLEAR,
  Section,
  StickySection,
} from "@/components/invoice-section";
import { InvoiceShortcuts } from "@/components/invoice-shortcuts";
import { MailSource } from "@/components/mail-source";
import { ReviewNotes } from "@/components/review-notes";
import { SelectionProvider } from "@/components/review-selection";
import { InvestigationPanel } from "@/components/investigation-panel";
import { apiGet, ApiError } from "@/lib/api";
import type { Routing } from "@/lib/approvals";
import { blocksPayment } from "@/lib/bank-changes";
import type { Bookings } from "@/lib/bookings";
import type { Investigation } from "@/lib/investigations";
import type { Locations } from "@/lib/locations";
import {
  type AuditEvent,
  invoiceReason,
  type InvoiceDetail,
  isInvoiceId,
  overrideBlocker,
  overrideRequester,
  type User,
} from "@/lib/invoices";

async function load(
  id: string,
): Promise<
  [
    InvoiceDetail,
    AuditEvent[],
    User,
    Investigation,
    Bookings,
    Locations,
    Routing,
  ]
> {
  try {
    return await Promise.all([
      apiGet<InvoiceDetail>(`/invoices/${id}`),
      apiGet<AuditEvent[]>(`/invoices/${id}/audit`),
      apiGet<User>("/auth/me"),
      apiGet<Investigation>(`/invoices/${id}/investigation`),
      apiGet<Bookings>(`/invoices/${id}/bookings`),
      apiGet<Locations>(`/invoices/${id}/locations`),
      apiGet<Routing>(`/invoices/${id}/routing`),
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
  if (!isInvoiceId(id)) {
    notFound();
  }
  const [invoice, history, user, investigation, bookings, locations, routing] =
    await load(id);
  const t = await getTranslations("Invoice");
  const requestedBy = overrideRequester(history);
  const failedChecks = invoice.checks
    .filter((check) => check.status === "failed")
    .map((check) => check.type);
  const rules = appliedRules(
    bookings,
    invoice.status !== "approved" && invoice.status !== "rejected",
  );
  const lowConfidence = invoice.fields.filter((field) => field.low_confidence);
  const showInvestigation =
    investigation.run !== null ||
    invoice.status === "blocked" ||
    invoice.status === "override_requested";

  return (
    <SelectionProvider>
      <InvoiceHeader invoice={invoice}>
        {user.role === "approver" && invoice.can_rerun && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <ActionButton
              action={rerunInvoice.bind(null, invoice.id)}
              label={t("rerun")}
              pendingLabel={t("rerunning")}
            />
            <p className="text-sm text-muted-foreground">{t("rerunHint")}</p>
          </div>
        )}
      </InvoiceHeader>
      <div className="grid gap-6 lg:grid-cols-2">
        {/* First in the document, so a phone shows the notes before the invoice itself. */}
        <aside className="flex min-w-0 flex-col gap-4 lg:order-2">
          <div className={KEEP_CLEAR}>
            <ReviewNotes
              status={invoice.status}
              checks={invoice.checks}
              fields={invoice.fields}
              reason={invoiceReason(invoice)}
              bankChanges={
                invoice.bank_changes.length > 0 && (
                  <div className="flex flex-col gap-2">
                    {invoice.bank_changes.map((change) => (
                      <BankChangeBanner
                        key={change.id}
                        change={change}
                        user={user}
                        submit={submitBankChange.bind(
                          null,
                          invoice.id,
                          change.id,
                        )}
                        confirm={confirmBankChange.bind(
                          null,
                          invoice.id,
                          change.id,
                        )}
                        reject={rejectBankChange.bind(
                          null,
                          invoice.id,
                          change.id,
                        )}
                      />
                    ))}
                  </div>
                )
              }
            />
          </div>
          {routing.steps.length > 0 &&
            (invoice.status === "ready" ||
              invoice.status === "blocked" ||
              invoice.status === "override_requested") && (
              <Section title={t("routing")}>
                <ApprovalRouting routing={routing} />
              </Section>
            )}
          <StickySection title={t("decision")}>
            <DecisionPanel
              status={invoice.status}
              failedChecks={failedChecks}
              paymentBlocked={blocksPayment(invoice.bank_changes)}
              override={{
                requestedBy,
                blocker: overrideBlocker(user, requestedBy),
              }}
              routing={routing}
              bookings={bookings}
              actions={{
                approve: approve.bind(null, invoice.id),
                reject: reject.bind(null, invoice.id),
                requestOverride: requestOverride.bind(null, invoice.id),
                confirmOverride: confirmOverride.bind(null, invoice.id),
                declineOverride: declineOverride.bind(null, invoice.id),
                reopen: reopen.bind(null, invoice.id),
              }}
            />
          </StickySection>
          {showInvestigation && (
            <FoldSection title={t("investigation")} open>
              <InvestigationPanel
                investigation={investigation}
                investigate={investigate.bind(null, invoice.id)}
              />
            </FoldSection>
          )}
          {invoice.mail && (
            <Section title={t("source")}>
              <MailSource mail={invoice.mail} />
            </Section>
          )}
          {rules.length > 0 && (
            <Section title={t("appliedRules")}>
              <AppliedRules rules={rules} />
            </Section>
          )}
          <FoldSection
            title={t("fields")}
            hint={
              lowConfidence.length > 0 &&
              t("lowConfidence", { count: lowConfidence.length })
            }
          >
            <FieldsTable fields={invoice.fields} locations={locations} />
          </FoldSection>
          <FoldSection title={t("history")}>
            <AuditHistory events={history} />
          </FoldSection>
        </aside>
        <section
          aria-label={t("document")}
          className="min-w-0 lg:sticky lg:top-4 lg:max-h-[calc(100vh-2rem)] lg:self-start lg:overflow-auto"
        >
          <InvoiceDocument
            invoice={invoice}
            fields={invoice.fields}
            locations={locations}
          />
        </section>
      </div>
    </SelectionProvider>
  );
}

export default function InvoicePage({ params }: PageProps<"/invoices/[id]">) {
  const common = useTranslations("Common");
  const t = useTranslations("Invoice");
  return (
    <main className="flex flex-col gap-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <Link href="/invoices" className="text-sm underline underline-offset-4">
          {common("backToQueue")}
        </Link>
        <p className="text-xs text-muted-foreground">{t("shortcutsHint")}</p>
      </div>
      <InvoiceShortcuts />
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
