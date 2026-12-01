"use client";

import { useTranslations } from "next-intl";
import { useActionState } from "react";

import type { ActionState } from "@/app/actions";
import type { Supplier } from "@/lib/suppliers";

const INITIAL: ActionState = { error: null };

const FIELDS = [
  { name: "name", required: true },
  { name: "street", required: true },
  { name: "postal_code", required: true },
  { name: "city", required: true },
  { name: "country_code", required: true },
  { name: "contact_email", required: false },
  { name: "phone", required: false },
  { name: "email_domains", required: false },
  { name: "cost_centre", required: false },
] as const;

function value(
  supplier: Supplier,
  name: (typeof FIELDS)[number]["name"],
): string {
  return name === "email_domains"
    ? supplier.email_domains.join(", ")
    : (supplier[name] ?? "");
}

/**
 * The supplier's master data: a form for approvers, a read-only list for reviewers. The API
 * enforces the same rule.
 */
export function SupplierForm({
  supplier,
  save,
}: {
  supplier: Supplier;
  /** Null for a user who may only read. */
  save:
    ((state: ActionState, formData: FormData) => Promise<ActionState>) | null;
}) {
  const t = useTranslations("Suppliers");
  const [state, run, pending] = useActionState(
    save ?? (async () => INITIAL),
    INITIAL,
  );

  if (save === null) {
    return (
      <>
        <p className="text-sm text-muted-foreground">{t("readOnly")}</p>
        <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
          {FIELDS.map((field) => (
            <div key={field.name} className="contents">
              <dt className="text-muted-foreground">{t(field.name)}</dt>
              <dd className="break-words">
                {value(supplier, field.name) || "–"}
              </dd>
            </div>
          ))}
        </dl>
      </>
    );
  }

  return (
    <form
      action={run}
      aria-label={t("masterData")}
      className="flex flex-col gap-3"
    >
      <div className="grid gap-3 sm:grid-cols-2">
        {FIELDS.map((field) => (
          <label key={field.name} className="flex flex-col gap-1 text-sm">
            {t(field.name)}
            <input
              name={field.name}
              required={field.required}
              maxLength={field.name === "country_code" ? 2 : undefined}
              defaultValue={value(supplier, field.name)}
              className="h-9 rounded-md border bg-background px-2 text-sm"
            />
          </label>
        ))}
      </div>
      <button
        type="submit"
        disabled={pending}
        className="inline-flex h-9 items-center justify-center self-start rounded-md border px-4 text-sm font-medium disabled:opacity-50"
      >
        {pending ? t("saving") : t("save")}
      </button>
      {state.error && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
    </form>
  );
}
