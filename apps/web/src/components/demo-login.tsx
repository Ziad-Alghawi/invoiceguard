"use client";

import { useTranslations } from "next-intl";
import { type ReactNode, useActionState } from "react";

import type { ActionState } from "@/app/actions";
import type { Role } from "@/lib/invoices";
import { cn } from "@/lib/utils";

type Action = (state: ActionState, formData: FormData) => Promise<ActionState>;

/**
 * One button per demo account (ADR-042). It gets the roles only: whatever a client component
 * receives is in the page's HTML, so the credentials stay with the server action. `children`
 * follow the buttons in their row; without a `note` the pending text is for screen readers only.
 */
export function DemoLogin({
  roles,
  login,
  note,
  children,
}: {
  roles: Role[];
  login: Action;
  note?: string;
  children?: ReactNode;
}) {
  const t = useTranslations("DemoLogin");
  const [state, action, pending] = useActionState(login, { error: null });
  return (
    <form action={action} aria-label={t("label")}>
      <div className="flex flex-wrap items-center gap-3">
        {roles.map((role, index) => (
          <button
            key={role}
            type="submit"
            name="role"
            value={role}
            disabled={pending}
            className={cn(
              "inline-flex h-11 items-center justify-center rounded-lg px-5 text-sm font-medium whitespace-nowrap transition-colors disabled:cursor-wait disabled:opacity-50",
              index === 0
                ? "bg-primary text-primary-foreground hover:bg-primary/90"
                : "border border-input hover:bg-secondary",
            )}
          >
            {t(role)}
          </button>
        ))}
        {children}
      </div>
      <p
        role="status"
        className={note ? "mt-4 text-sm text-muted-foreground" : "sr-only"}
      >
        {pending ? t("pending") : note}
      </p>
      {state.error && (
        <p role="alert" className="mt-2 max-w-xs text-sm text-destructive">
          {state.error}
        </p>
      )}
    </form>
  );
}
