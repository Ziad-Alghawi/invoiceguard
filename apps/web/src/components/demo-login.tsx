"use client";

import { ArrowRight } from "lucide-react";
import { useTranslations } from "next-intl";
import { useActionState } from "react";

import type { ActionState } from "@/app/actions";
import type { Role } from "@/lib/invoices";
import { cn } from "@/lib/utils";

type Action = (state: ActionState, formData: FormData) => Promise<ActionState>;

/**
 * One button per demo account (ADR-042). It gets the roles only: whatever a client component
 * receives is in the page's HTML, so the credentials stay with the server action.
 */
export function DemoLogin({ roles, login }: { roles: Role[]; login: Action }) {
  const t = useTranslations("DemoLogin");
  const [state, action, pending] = useActionState(login, { error: null });
  return (
    <form
      action={action}
      aria-label={t("label")}
      className="flex flex-col gap-3"
    >
      <div className="flex flex-wrap gap-3">
        {roles.map((role, index) => (
          <button
            key={role}
            type="submit"
            name="role"
            value={role}
            disabled={pending}
            className={cn(
              "inline-flex h-11 grow items-center justify-center gap-2 rounded-lg px-4 text-sm font-medium whitespace-nowrap transition-colors disabled:opacity-50",
              index === 0
                ? "bg-primary text-primary-foreground hover:bg-primary/85"
                : "border bg-background hover:bg-muted",
            )}
          >
            {t(role)}
            <ArrowRight aria-hidden="true" className="size-4" />
          </button>
        ))}
      </div>
      <p role="status" className="text-xs text-muted-foreground">
        {pending ? t("pending") : t("note")}
      </p>
      {state.error && (
        <p role="alert" className="text-sm text-destructive">
          {state.error}
        </p>
      )}
    </form>
  );
}
