"use client";

import { useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";

import {
  type InvoiceNote,
  InvoiceNotesCard,
  type NoteAction,
} from "@/components/invoice-notes-card";
import { DRAFTS, type SampleId, SAMPLES } from "@/lib/landing-samples";
import { cn } from "@/lib/utils";

const IDS = Object.keys(SAMPLES) as SampleId[];

/** Three demo invoices with their notes, one at a time. The buttons save nothing. */
export function InvoiceSamples() {
  const t = useTranslations("Home.samples");
  const [current, setCurrent] = useState<SampleId>("office");

  const note = (
    area: InvoiceNote["area"],
    title: ReactNode,
    ask?: { detail: string },
  ): InvoiceNote => ({
    area,
    title,
    tone: ask ? "ask" : "ok",
    detail: ask?.detail,
  });
  const orderTitle = (id: SampleId) =>
    t.rich("order", {
      order: SAMPLES[id].order,
      nowrap: (chunks) => <span className="whitespace-nowrap">{chunks}</span>,
    });
  const content: Record<
    SampleId,
    { notes: InvoiceNote[]; actions: NoteAction[] }
  > = {
    office: {
      notes: [
        note("order", orderTitle("office")),
        note("lines", t("office.lines")),
        note("totals", t("vat")),
        note("bank", t("bankKnown")),
      ],
      actions: [{ label: t("office.approve"), result: t("office.approved") }],
    },
    laptops: {
      notes: [
        note("order", orderTitle("laptops")),
        note("lines", t("laptops.lines")),
        note("totals", t("vat")),
        note("bank", t("laptops.bank"), { detail: t("laptops.bankDetail") }),
      ],
      actions: [
        {
          label: t("laptops.draft"),
          result: t("draftIntro"),
          draft: DRAFTS.laptops,
        },
        { label: t("laptops.hold"), result: t("laptops.held") },
      ],
    },
    courier: {
      notes: [
        note("order", orderTitle("courier")),
        note("lines", t("courier.lines"), {
          detail: t("courier.linesDetail"),
        }),
        note("totals", t("vat")),
        note("bank", t("bankKnown")),
      ],
      actions: [
        {
          label: t("courier.draft"),
          result: t("draftIntro"),
          draft: DRAFTS.courier,
        },
        { label: t("courier.accept"), result: t("courier.accepted") },
      ],
    },
  };

  return (
    <div className="rounded-[28px] bg-accent p-3 sm:p-6">
      <div role="group" aria-label={t("tabs")} className="mb-4 flex gap-1">
        {IDS.map((id) => (
          <button
            key={id}
            type="button"
            aria-pressed={id === current}
            onClick={() => setCurrent(id)}
            className={cn(
              "min-h-9 rounded-lg px-4 text-sm font-medium transition-colors",
              id === current
                ? "bg-card text-card-foreground shadow-sm"
                : "text-accent-foreground hover:bg-card/50",
            )}
          >
            {t(`${id}.tab`)}
          </button>
        ))}
      </div>
      <InvoiceNotesCard
        key={current}
        invoice={SAMPLES[current]}
        summary={t(`${current}.summary`)}
        {...content[current]}
      />
    </div>
  );
}
