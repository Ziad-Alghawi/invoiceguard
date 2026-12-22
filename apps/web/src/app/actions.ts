"use server";

import { refresh } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { isLocale, LOCALE_COOKIE, LOCALE_COOKIE_MAX_AGE } from "@/i18n/config";
import { apiFetch, apiPostAnonymous, errorMessage } from "@/lib/api";
import { deputyFromForm, ruleFromForm } from "@/lib/approvals";
import { type BookingChoice, bookingsFromForm } from "@/lib/bookings";
import { getDemoLogins, isDemoRole } from "@/lib/demo";
import type { ExportState } from "@/lib/exports";
import {
  type Invoice,
  invoiceReason,
  type InvoiceStatus,
  isInvoiceId,
  type Reason,
} from "@/lib/invoices";
import { isSampleName } from "@/lib/mails";
import type { PaymentListCreated, PaymentListState } from "@/lib/payments";
import { parseSessionCookie, SESSION_COOKIE } from "@/lib/session";
import { supplierFromForm } from "@/lib/suppliers";

export type ActionState = { error: string | null };

/** A form field as text; files and missing fields are "". */
function raw(formData: FormData, name: string): string {
  const value = formData.get(name);
  return typeof value === "string" ? value : "";
}

function text(formData: FormData, name: string): string {
  return raw(formData, name).trim();
}

/** Logs in at the API, hands its session cookie to the browser and opens the queue. */
async function startSession(
  email: string,
  password: string,
): Promise<ActionState> {
  const response = await apiPostAnonymous("/auth/login", { email, password });
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  const session = parseSessionCookie(response.headers.getSetCookie());
  if (session === null) {
    return { error: (await getTranslations("Errors"))("noSession") };
  }
  (await cookies()).set(SESSION_COOKIE, session.token, {
    httpOnly: true,
    secure: session.secure,
    sameSite: "lax",
    path: "/",
    maxAge: session.maxAge,
  });
  redirect("/invoices");
}

export async function login(
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const email = text(formData, "email");
  // Not trimmed: spaces can be part of a password.
  const password = raw(formData, "password");
  if (!email || !password) {
    return { error: (await getTranslations("Errors"))("loginMissing") };
  }
  return startSession(email, password);
}

/**
 * One-click demo login (ADR-042). The browser sends only the role; the credentials are read here
 * and never reach it.
 */
export async function loginAsDemo(
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const role = raw(formData, "role");
  const account = isDemoRole(role)
    ? getDemoLogins().find((demo) => demo.role === role)
    : undefined;
  if (account === undefined) {
    return { error: (await getTranslations("Errors"))("demoLogin") };
  }
  return startSession(account.email, account.password);
}

export async function logout(): Promise<void> {
  const cookieStore = await cookies();
  if (cookieStore.has(SESSION_COOKIE)) {
    await apiFetch("/auth/logout", { method: "POST" });
    cookieStore.delete(SESSION_COOKIE);
  }
  redirect("/login");
}

/** The language switch (ADR-027): keeps the choice in a cookie and renders the page again. */
export async function setLocale(formData: FormData): Promise<void> {
  const locale = formData.get("locale");
  if (!isLocale(locale)) {
    return;
  }
  (await cookies()).set(LOCALE_COOKIE, locale, {
    sameSite: "lax",
    path: "/",
    maxAge: LOCALE_COOKIE_MAX_AGE,
  });
  refresh();
}

type DecisionPath =
  | "approve"
  | "reject"
  | "override"
  | "override/confirm"
  | "override/decline"
  | "reopen";

async function decide(
  invoiceId: string,
  path: DecisionPath,
  body: Record<string, string | BookingChoice[]>,
): Promise<ActionState> {
  if (!isInvoiceId(invoiceId)) {
    return { error: (await getTranslations("Errors"))("unknownInvoice") };
  }
  const response = await apiFetch(`/invoices/${invoiceId}/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (response.status === 422) {
    return { error: (await getTranslations("Errors"))("reasonAndAccounts") };
  }
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

/** Approves a ready invoice with the account chosen per line (ADR-020). */
export async function approve(
  invoiceId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return decide(invoiceId, "approve", { bookings: bookingsFromForm(formData) });
}

export async function reject(
  invoiceId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return decide(invoiceId, "reject", { reason: text(formData, "reason") });
}

/** Four eyes (ADR-016), step 1: ask to approve a blocked invoice, with a reason. */
export async function requestOverride(
  invoiceId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  if (formData.get("confirm") !== "on") {
    return { error: (await getTranslations("Errors"))("confirmChecked") };
  }
  return decide(invoiceId, "override", {
    reason: text(formData, "override_reason"),
  });
}

/** Four eyes, step 2 (approver, not the requester): confirm the override. */
export async function confirmOverride(
  invoiceId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return decide(invoiceId, "override/confirm", {
    reason: text(formData, "approver_reason"),
    bookings: bookingsFromForm(formData),
  });
}

/** Four eyes, step 2 (approver, not the requester): decline it; the invoice is blocked again. */
export async function declineOverride(
  invoiceId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return decide(invoiceId, "override/decline", {
    reason: text(formData, "approver_reason"),
  });
}

/** Reopens a rejected invoice with a reason (ADR-016): its checks run again, then it is in review. */
export async function reopen(
  invoiceId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return decide(invoiceId, "reopen", {
    reason: text(formData, "reopen_reason"),
  });
}

type ExportCreated = {
  id: string;
  invoice_count: number;
  without_tax_key: number;
  without_account_split: number;
  remaining: number;
};

/** Creates a DATEV export of the approved, not yet exported invoices (ADR-013). */
export async function exportDatev(): Promise<ExportState> {
  const response = await apiFetch("/exports/datev", { method: "POST" });
  if (!response.ok) {
    return { error: await errorMessage(response), export: null };
  }
  const created = (await response.json()) as ExportCreated;
  return {
    error: null,
    export: {
      id: created.id,
      invoiceCount: created.invoice_count,
      withoutTaxKey: created.without_tax_key,
      withoutAccountSplit: created.without_account_split,
      remaining: created.remaining,
    },
  };
}

/** Puts the open approved invoices on a payment proposal list (ADR-036); approvers only. */
export async function createPaymentList(): Promise<PaymentListState> {
  const response = await apiFetch("/payments/lists", { method: "POST" });
  if (!response.ok) {
    return { error: await errorMessage(response), list: null };
  }
  const created = (await response.json()) as PaymentListCreated;
  // The listed invoices leave the view.
  refresh();
  return {
    error: null,
    list: {
      id: created.id,
      invoiceCount: created.invoice_count,
      skipped: created.skipped.map((skipped) => ({
        invoiceId: skipped.invoice_id,
        number: skipped.invoice_number,
        supplier: skipped.supplier,
        reason: skipped.reason,
      })),
    },
  };
}

/**
 * Asks the exception agent to investigate a blocked invoice (ADR-018): a live run with a model
 * key, else the recorded run for the case. The agent only proposes; it changes nothing.
 */
export async function investigate(invoiceId: string): Promise<ActionState> {
  if (!isInvoiceId(invoiceId)) {
    return { error: (await getTranslations("Errors"))("unknownInvoice") };
  }
  const response = await apiFetch(`/invoices/${invoiceId}/investigate`, {
    method: "POST",
  });
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

export type StatusState =
  | { status: InvoiceStatus; reason: Reason | null; error: null }
  | { status: null; reason: null; error: string };

/** The invoice's current status, for the upload page while processing runs (ADR-007). */
export async function invoiceStatus(invoiceId: string): Promise<StatusState> {
  if (!isInvoiceId(invoiceId)) {
    return {
      status: null,
      reason: null,
      error: (await getTranslations("Errors"))("unknownInvoice"),
    };
  }
  const response = await apiFetch(`/invoices/${invoiceId}`);
  if (!response.ok) {
    return {
      status: null,
      reason: null,
      error: await errorMessage(response),
    };
  }
  const invoice = (await response.json()) as Invoice;
  return {
    status: invoice.status,
    reason: invoiceReason(invoice),
    error: null,
  };
}

/**
 * Approver only: runs an invoice again whose KoSIT check was skipped or that failed (ADR-030).
 * A worker reads and checks it again; the page shows `processing` until then.
 */
export async function rerunInvoice(invoiceId: string): Promise<ActionState> {
  if (!isInvoiceId(invoiceId)) {
    return { error: (await getTranslations("Errors"))("unknownInvoice") };
  }
  const response = await apiFetch(`/invoices/${invoiceId}/rerun`, {
    method: "POST",
  });
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

/** Approver only: queues a failed job again with fresh attempts (ADR-030). */
export async function retryJob(jobId: number): Promise<ActionState> {
  if (!Number.isSafeInteger(jobId) || jobId < 1) {
    return { error: (await getTranslations("Errors"))("notFound") };
  }
  const response = await apiFetch(`/jobs/${jobId}/retry`, { method: "POST" });
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

/**
 * "Send sample mail" (ADR-031): injects a packaged sample mail through the same inbox code as
 * an IMAP mail; the demo runs no mail server.
 */
export async function sendSampleMail(
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const name = text(formData, "sample");
  if (!isSampleName(name)) {
    return { error: (await getTranslations("Errors"))("notFound") };
  }
  const response = await apiFetch(`/mails/samples/${name}`, { method: "POST" });
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

/** Approver only: saves a supplier's master data; bank accounts are not part of it. */
export async function saveSupplier(
  supplierId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  if (!isInvoiceId(supplierId)) {
    return { error: (await getTranslations("Errors"))("notFound") };
  }
  const response = await apiFetch(`/suppliers/${supplierId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(supplierFromForm(formData)),
  });
  if (response.status === 422) {
    return { error: (await getTranslations("Errors"))("supplierFields") };
  }
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

/** Approver only: a change to a supplier's booking rules (ADR-039). */
async function ruleChange(
  supplierId: string,
  ruleId: string | null,
  method: "POST" | "PATCH" | "DELETE",
  body?: object,
): Promise<ActionState> {
  // Both IDs go into the path: the same UUID shape as an invoice ID.
  if (!isInvoiceId(supplierId) || (ruleId !== null && !isInvoiceId(ruleId))) {
    return { error: (await getTranslations("Errors"))("notFound") };
  }
  const rule = ruleId === null ? "" : `/${ruleId}`;
  const response = await apiFetch(`/suppliers/${supplierId}/rules${rule}`, {
    method,
    headers: body && { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

export async function acceptSupplierRule(
  supplierId: string,
  lineKey: string,
  account: string,
): Promise<ActionState> {
  return ruleChange(supplierId, null, "POST", { line_key: lineKey, account });
}

export async function switchSupplierRule(
  supplierId: string,
  ruleId: string,
  active: boolean,
): Promise<ActionState> {
  return ruleChange(supplierId, ruleId, "PATCH", { active });
}

export async function deleteSupplierRule(
  supplierId: string,
  ruleId: string,
): Promise<ActionState> {
  return ruleChange(supplierId, ruleId, "DELETE");
}

/**
 * Takes on, confirms or rejects a bank change request (ADR-035). The phone number is never
 * sent: the API takes it from the supplier master data.
 */
async function bankChange(
  invoiceId: string,
  requestId: string,
  path: "submit" | "confirm" | "reject",
  body?: Record<string, string>,
): Promise<ActionState> {
  if (!isInvoiceId(invoiceId) || !isInvoiceId(requestId)) {
    return { error: (await getTranslations("Errors"))("unknownInvoice") };
  }
  const response = await apiFetch(
    `/invoices/${invoiceId}/bank-changes/${requestId}/${path}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
    },
  );
  if (response.status === 422) {
    return { error: (await getTranslations("Errors"))("bankChangeFields") };
  }
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

export async function submitBankChange(
  invoiceId: string,
  requestId: string,
): Promise<ActionState> {
  return bankChange(invoiceId, requestId, "submit");
}

export async function confirmBankChange(
  invoiceId: string,
  requestId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return bankChange(invoiceId, requestId, "confirm", {
    contact_name: text(formData, "contact_name"),
    note: text(formData, "note"),
  });
}

export async function rejectBankChange(
  invoiceId: string,
  requestId: string,
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return bankChange(invoiceId, requestId, "reject", {
    reason: text(formData, "reason"),
  });
}

/** A change to the approval rules or the own deputy (ADR-037). */
async function routingChange(
  path: string,
  method: "POST" | "PUT" | "DELETE",
  body?: Record<string, unknown>,
): Promise<ActionState> {
  const response = await apiFetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  });
  if (response.status === 422) {
    return { error: (await getTranslations("Errors"))("routingFields") };
  }
  if (!response.ok) {
    return { error: await errorMessage(response) };
  }
  refresh();
  return { error: null };
}

export async function addApprovalRule(
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return routingChange("/approval-rules", "POST", ruleFromForm(formData));
}

export async function deleteApprovalRule(ruleId: string): Promise<ActionState> {
  // The ID goes into the path: the same UUID shape as an invoice ID.
  if (!isInvoiceId(ruleId)) {
    return { error: (await getTranslations("Errors"))("notFound") };
  }
  return routingChange(`/approval-rules/${ruleId}`, "DELETE");
}

export async function saveDeputy(
  _previous: ActionState,
  formData: FormData,
): Promise<ActionState> {
  return routingChange("/deputy", "PUT", deputyFromForm(formData));
}

export async function removeDeputy(): Promise<ActionState> {
  return routingChange("/deputy", "DELETE");
}
