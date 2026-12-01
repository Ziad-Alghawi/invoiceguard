"use client";

import { useLocale, useTranslations } from "next-intl";
import { useActionState } from "react";

import type { ActionState } from "@/app/actions";
import { ActionButton } from "@/components/action-button";
import type { DeputySetting, Person } from "@/lib/approvals";
import { formatDate } from "@/lib/invoices";

const INITIAL: ActionState = { error: null };
const INPUT = "h-9 rounded-md border bg-background px-2 text-sm";

export type OwnDeputyActions = {
  save: (state: ActionState, formData: FormData) => Promise<ActionState>;
  remove: () => Promise<ActionState>;
};

/**
 * The deputies (ADR-037): everyone sees who acts for whom; an approver sets their own for a
 * date range.
 */
export function DeputySettings({
  deputies,
  userId,
  approvers,
  actions,
}: {
  deputies: DeputySetting[];
  userId: string;
  approvers: Person[];
  /** Null for a user without the approver role. */
  actions: OwnDeputyActions | null;
}) {
  const t = useTranslations("Deputy");
  const locale = useLocale();
  const [state, run, pending] = useActionState(
    actions?.save ?? (async () => INITIAL),
    INITIAL,
  );
  const own = deputies.find((setting) => setting.approver.id === userId);
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-base font-semibold">{t("title")}</h2>
      {deputies.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("none")}</p>
      ) : (
        <ul className="list-disc pl-5 text-sm">
          {deputies.map((setting) => (
            <li key={setting.approver.id}>
              {t("entry", {
                approver: setting.approver.name,
                deputy: setting.deputy.name,
                from: formatDate(setting.starts_on, locale),
                to: formatDate(setting.ends_on, locale),
              })}
              {setting.active && ` (${t("active")})`}
            </li>
          ))}
        </ul>
      )}
      {actions && (
        <>
          <form
            key={own ? `${own.deputy.id}${own.starts_on}` : "new"}
            action={run}
            aria-label={t("form")}
            className="flex flex-col gap-3"
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="flex flex-col gap-1 text-sm">
                {t("deputy")}
                <select
                  name="deputy_id"
                  required
                  defaultValue={own?.deputy.id}
                  className={INPUT}
                >
                  {approvers
                    .filter((person) => person.id !== userId)
                    .map((person) => (
                      <option key={person.id} value={person.id}>
                        {person.name}
                      </option>
                    ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-sm">
                {t("from")}
                <input
                  type="date"
                  name="starts_on"
                  required
                  defaultValue={own?.starts_on}
                  className={INPUT}
                />
              </label>
              <label className="flex flex-col gap-1 text-sm">
                {t("to")}
                <input
                  type="date"
                  name="ends_on"
                  required
                  defaultValue={own?.ends_on}
                  className={INPUT}
                />
              </label>
            </div>
            <button
              type="submit"
              disabled={pending}
              className="inline-flex h-9 items-center justify-center self-start rounded-md border px-4 text-sm font-medium disabled:opacity-50"
            >
              {t("save")}
            </button>
            {state.error && (
              <p role="alert" className="text-sm text-destructive">
                {state.error}
              </p>
            )}
          </form>
          {own && (
            <ActionButton
              action={actions.remove}
              label={t("remove")}
              pendingLabel={t("removing")}
            />
          )}
        </>
      )}
    </section>
  );
}
