"use client";

import { useActionState } from "react";

import type { ActionState } from "@/app/actions";

const INITIAL: ActionState = { error: null };

/** One button that runs a server action without form fields and shows its error. */
export function ActionButton({
  action,
  label,
  pendingLabel,
}: {
  action: () => Promise<ActionState>;
  label: string;
  pendingLabel: string;
}) {
  const [state, run, pending] = useActionState(action, INITIAL);
  return (
    <form action={run} className="flex flex-col items-start gap-1 text-sm">
      <button
        type="submit"
        disabled={pending}
        className="inline-flex h-8 items-center justify-center rounded-md border px-3 font-medium disabled:opacity-50"
      >
        {pending ? pendingLabel : label}
      </button>
      {state.error && (
        <p role="alert" className="text-destructive">
          {state.error}
        </p>
      )}
    </form>
  );
}
