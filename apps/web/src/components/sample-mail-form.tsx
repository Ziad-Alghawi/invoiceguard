"use client";

import { useTranslations } from "next-intl";
import { useActionState } from "react";

import type { ActionState } from "@/app/actions";
import type { SampleMail } from "@/lib/mails";

const INITIAL: ActionState = { error: null };

/**
 * "Send sample mail" (ADR-031): the demo has no mail server, so a packaged sample goes through
 * the same inbox code as an IMAP mail. Its invoice then appears in the queue.
 */
export function SampleMailForm({
  samples,
  send,
}: {
  samples: SampleMail[];
  send: (previous: ActionState, formData: FormData) => Promise<ActionState>;
}) {
  const t = useTranslations("Mails");
  const [state, action, pending] = useActionState(send, INITIAL);
  return (
    <form action={action} className="flex flex-wrap items-end gap-2 text-sm">
      <label className="flex flex-col gap-1">
        <span>{t("sample")}</span>
        <select
          name="sample"
          defaultValue={samples[0]?.name}
          className="h-9 rounded-md border bg-background px-2"
        >
          {samples.map((sample) => (
            <option key={sample.name} value={sample.name}>
              {sample.subject ?? sample.name}
            </option>
          ))}
        </select>
      </label>
      <button
        type="submit"
        disabled={pending}
        className="inline-flex h-9 items-center justify-center rounded-md bg-primary px-4 font-medium text-primary-foreground disabled:opacity-50"
      >
        {pending ? t("sending") : t("send")}
      </button>
      {state.error && (
        <p role="alert" className="w-full text-destructive">
          {state.error}
        </p>
      )}
    </form>
  );
}
