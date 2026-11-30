"use client";

import { useTranslations } from "next-intl";
import { useActionState, useEffect } from "react";

import { paymentListHref, type PaymentListState } from "@/lib/payments";

const INITIAL: PaymentListState = { error: null, list: null };

function download(href: string) {
  window.location.assign(href);
}

/**
 * Puts the open approved invoices on a payment proposal list (CSV) and starts its download. An
 * invoice is never put on a second list; what is left out is named with the reason.
 */
export function PaymentListButton({
  createList,
  startDownload = download,
}: {
  createList: () => Promise<PaymentListState>;
  startDownload?: (href: string) => void;
}) {
  const t = useTranslations("PaymentList");
  const [state, action, pending] = useActionState(createList, INITIAL);
  const listId = state.list?.id;

  useEffect(() => {
    if (listId) {
      startDownload(paymentListHref(listId));
    }
  }, [listId, startDownload]);

  return (
    <form action={action} className="flex flex-col items-start gap-2 text-sm">
      <button
        type="submit"
        disabled={pending}
        className="inline-flex h-9 items-center justify-center rounded-md bg-primary px-4 font-medium text-primary-foreground disabled:opacity-50"
      >
        {pending ? t("creating") : t("button")}
      </button>
      {state.list && (
        <div role="status">
          <p>{t("listed", { count: state.list.invoiceCount })}</p>
          {state.list.id && (
            <a
              href={paymentListHref(state.list.id)}
              className="underline underline-offset-4"
            >
              {t("downloadAgain")}
            </a>
          )}
          {state.list.skipped.length > 0 && (
            <>
              <p className="mt-2">{t("leftOut")}</p>
              <ul className="list-disc pl-5">
                {state.list.skipped.map((skipped) => (
                  <li key={skipped.invoiceId}>
                    {t("leftOutInvoice", {
                      number: skipped.number,
                      supplier: skipped.supplier,
                      reason: t(`reason.${skipped.reason}`),
                    })}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
      {state.error && (
        <p role="alert" className="text-destructive">
          {state.error}
        </p>
      )}
    </form>
  );
}
