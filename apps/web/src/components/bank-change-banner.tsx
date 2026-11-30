"use client";

import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { useActionState, useRef } from "react";

import type { ActionState } from "@/app/actions";
import { ActionButton } from "@/components/action-button";
import { type BankChange, bankChangeControls } from "@/lib/bank-changes";
import { formatDateTime, type User } from "@/lib/invoices";

type Action = (state: ActionState, formData: FormData) => Promise<ActionState>;

const INITIAL: ActionState = { error: null };
const BUTTON =
  "inline-flex h-9 items-center justify-center rounded-md px-4 text-sm font-medium disabled:opacity-50";
const OUTLINE = `${BUTTON} border bg-background`;
const FIELD = "w-full rounded-md border bg-background p-2 text-sm";

/** A button that opens a dialog with a form; the dialog closes when the request leaves "open". */
function DialogForm({
  label,
  title,
  action,
  children,
}: {
  label: string;
  title: string;
  action: Action;
  children: React.ReactNode;
}) {
  const t = useTranslations("BankChange");
  const dialog = useRef<HTMLDialogElement>(null);
  const [state, run, pending] = useActionState(action, INITIAL);
  return (
    <>
      <button
        type="button"
        onClick={() => dialog.current?.showModal()}
        className={OUTLINE}
      >
        {label}
      </button>
      <dialog
        ref={dialog}
        aria-label={title}
        className="m-auto w-full max-w-md rounded-md border bg-background p-4 text-foreground shadow-lg backdrop:bg-black/40"
      >
        <form action={run} className="flex flex-col gap-3 text-sm">
          <p className="font-medium">{title}</p>
          {children}
          {state.error && (
            <p role="alert" className="text-destructive">
              {state.error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => dialog.current?.close()}
              className={OUTLINE}
            >
              {t("cancel")}
            </button>
            <button
              type="submit"
              disabled={pending}
              className={`${BUTTON} bg-primary text-primary-foreground`}
            >
              {label}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}

/**
 * One bank change request on the invoice page (ADR-035). The number to call is the one from the
 * supplier master data, never one printed on the invoice. The API enforces the same rules.
 */
export function BankChangeBanner({
  change,
  user,
  submit,
  confirm,
  reject,
}: {
  change: BankChange;
  user: User;
  submit: () => Promise<ActionState>;
  confirm: Action;
  reject: Action;
}) {
  const t = useTranslations("BankChange");
  const locale = useLocale();
  const controls = bankChangeControls(change, user);
  const decided = {
    by: change.decided_by ?? "–",
    date: change.decided_at ? formatDateTime(change.decided_at, locale) : "–",
  };

  if (change.status === "confirmed") {
    return (
      <p className="rounded-md border p-3 text-sm text-muted-foreground">
        {t("confirmed", {
          ...decided,
          iban: change.iban,
          contact: change.contact_name ?? "–",
          phone: change.called_phone ?? "–",
        })}
      </p>
    );
  }

  return (
    <section
      aria-label={t("title")}
      className="flex flex-col gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm"
    >
      <h2 className="font-semibold text-destructive">
        {t(change.status === "open" ? "title" : "rejectedTitle")}
      </h2>
      <p>
        {t("account", { iban: change.iban })}{" "}
        <Link
          href={`/suppliers/${change.supplier_id}`}
          className="underline underline-offset-4"
        >
          {change.supplier_name}
        </Link>
      </p>
      {change.status === "rejected" ? (
        <p>{t("rejected", { ...decided, note: change.note ?? "–" })}</p>
      ) : (
        <>
          <p>
            {change.phone ? t("call", { phone: change.phone }) : t("noPhone")}
          </p>
          <p>
            {change.requested_by
              ? t("requestedBy", { requester: change.requested_by })
              : t("notRequested")}
          </p>
          {controls.hint && (
            <p className="text-muted-foreground">{t(controls.hint)}</p>
          )}
          <div className="flex flex-wrap items-start gap-2">
            {controls.submit && (
              <ActionButton
                action={submit}
                label={t("submit")}
                pendingLabel={t("submitting")}
              />
            )}
            {controls.confirm && (
              <DialogForm
                label={t("confirm")}
                title={t("confirmTitle")}
                action={confirm}
              >
                <p>{t("call", { phone: change.phone ?? "" })}</p>
                <label className="flex flex-col gap-1">
                  {t("contactName")}
                  <input
                    name="contact_name"
                    required
                    maxLength={255}
                    className={FIELD}
                  />
                </label>
                <label className="flex flex-col gap-1">
                  {t("note")}
                  <textarea
                    name="note"
                    required
                    maxLength={2000}
                    rows={3}
                    className={FIELD}
                  />
                </label>
              </DialogForm>
            )}
            {controls.reject && (
              <DialogForm
                label={t("reject")}
                title={t("rejectTitle")}
                action={reject}
              >
                <label className="flex flex-col gap-1">
                  {t("rejectReason")}
                  <textarea
                    name="reason"
                    required
                    maxLength={2000}
                    rows={3}
                    className={FIELD}
                  />
                </label>
              </DialogForm>
            )}
          </div>
        </>
      )}
    </section>
  );
}
