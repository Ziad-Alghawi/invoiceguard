"use client";

import { Check, ChevronDown, Info } from "lucide-react";
import { useTranslations } from "next-intl";
import { type ReactNode, useState } from "react";

import { CheckDetails } from "@/components/check-details";
import { useCheckTypeLabel } from "@/components/check-type-label";
import { NoteBadge, type NoteTone } from "@/components/invoice-notes-card";
import { useSelection } from "@/components/review-selection";
import { StatusReason } from "@/components/status-reason";
import { isCheckType } from "@/lib/codes";
import type {
  InvoiceCheck,
  InvoiceField,
  InvoiceStatus,
  Reason,
} from "@/lib/invoices";
import {
  documentValue,
  invoiceSummary,
  type InvoiceSummary,
  noteField,
  noteGroups,
  openNote,
} from "@/lib/review-notes";
import { TAX_CHECK_TYPE, taxEvidence } from "@/lib/tax";
import { cn } from "@/lib/utils";

const SUMMARY: Record<InvoiceSummary["tone"], string> = {
  ok: "bg-ok-soft text-ok",
  ask: "bg-ask-soft text-ask",
  neutral: "bg-secondary text-secondary-foreground",
};

const ACTIVE: Record<NoteTone, string> = {
  ok: "data-active:bg-ok-soft",
  ask: "data-active:bg-ask-soft",
  info: "data-active:bg-info-soft",
};

/** From this width on, the document is beside the notes (Tailwind's `lg`). */
const SIDE_BY_SIDE = "(min-width: 64rem)";

/** A check as one short sentence in the UI language. */
function useNoteText(
  fields: InvoiceField[],
  bankChangeOpen: boolean,
): (check: InvoiceCheck) => string {
  const t = useTranslations("Invoice");
  const queue = useTranslations("Queue.notes");
  const label = useCheckTypeLabel();
  return (check) => {
    const { type, status } = check;
    if (status === "skipped") {
      return t("skipped", { label: label(type) });
    }
    if (status !== "passed") {
      const note = openNote(check, bankChangeOpen);
      switch (note.from) {
        case "invoice":
          return t(`open.${note.key}`);
        case "queue":
          return queue(note.key);
        case "other":
          return queue("other", { label: label(note.check) });
      }
    }
    if (!isCheckType(type)) {
      return t("passed.other", { label: type });
    }
    if (type === "po_match") {
      return t("passed.po_match", {
        order: documentValue(fields, "BT-13") ?? "none",
      });
    }
    if (
      type === TAX_CHECK_TYPE &&
      taxEvidence(check.evidence).notReadable.length > 0
    ) {
      return t("passed.taxPartly");
    }
    return t(`passed.${type}`);
  };
}

/**
 * One note: a click opens its details, and a click or the focus marks its field on the document.
 */
function Note({
  number,
  tone,
  text,
  field,
  check,
  children,
}: {
  number: number;
  tone: NoteTone;
  text: string;
  field: string | null;
  check: InvoiceCheck;
  children?: ReactNode;
}) {
  const { selected, select } = useSelection();
  const [open, setOpen] = useState(false);
  // On a phone the document is below the notes: mark the field, but stay at the note.
  const mark = () => select(field, window.matchMedia(SIDE_BY_SIDE).matches);
  return (
    <li>
      <button
        type="button"
        aria-expanded={open}
        data-active={(field !== null && selected === field) || undefined}
        onFocus={mark}
        onClick={() => {
          mark();
          setOpen(!open);
        }}
        className={cn(
          "flex w-full gap-2.5 rounded-lg p-2 text-left text-sm transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring",
          ACTIVE[tone],
        )}
      >
        <NoteBadge number={number} tone={tone} />
        <span className="min-w-0 flex-1 break-words">{text}</span>
        <ChevronDown
          aria-hidden="true"
          className={cn(
            "mt-0.5 size-4 shrink-0 text-muted-foreground transition-transform",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div className="pr-2 pb-3 pl-9.5">
          <CheckDetails check={check} />
        </div>
      )}
      {children}
    </li>
  );
}

/**
 * The invoice's checks as short numbered notes under one sentence on what to do (ADR-043). What
 * needs a look is listed first; passed and skipped checks are folded behind one line.
 */
export function ReviewNotes({
  status,
  checks,
  fields,
  reason,
  bankChangeOpen,
  bankChanges,
}: {
  status: InvoiceStatus;
  checks: InvoiceCheck[];
  fields: InvoiceField[];
  /** Today's status reason, as the API sent it. */
  reason: Reason | null;
  /** A request waits for its confirmation; the IBAN note then asks for it. */
  bankChangeOpen: boolean;
  /** The bank change requests, shown under the IBAN note; null without one. */
  bankChanges: ReactNode;
}) {
  const t = useTranslations("Invoice");
  const counts = useTranslations("InvoiceNotes");
  const queue = useTranslations("Queue.notes");
  const noteText = useNoteText(fields, bankChangeOpen);
  const summary = invoiceSummary({ status, checks });
  const { open, passed, skipped } = noteGroups(checks);
  const undecided =
    status === "ready" ||
    status === "blocked" ||
    status === "override_requested";
  const SummaryIcon = summary.tone === "ok" ? Check : Info;
  const ibanNote = open.find((check) => check.type === "iban");

  const sentence = () => {
    switch (summary.key) {
      case "question":
        return t("summary.question", { note: noteText(summary.check) });
      case "points":
        return t("summary.points", { count: summary.count });
      case "override":
        return queue("override");
      default:
        return t(`summary.${summary.key}`);
    }
  };
  const count = () => {
    if (undecided && open.length > 0) {
      return counts("notesOpen", { count: checks.length, open: open.length });
    }
    return undecided && skipped.length === 0
      ? counts("notesFine", { count: checks.length })
      : t("notesCount", { count: checks.length });
  };
  const note = (
    check: InvoiceCheck,
    number: number,
    tone: NoteTone,
    children?: ReactNode,
  ) => (
    <Note
      key={check.type}
      number={number}
      tone={tone}
      text={noteText(check)}
      field={noteField(check.type, fields)}
      check={check}
    >
      {children}
    </Note>
  );

  return (
    <section
      aria-label={t("notes")}
      className="flex flex-col gap-3 rounded-2xl border bg-card p-4 text-card-foreground"
    >
      <div
        className={cn(
          "flex gap-2 rounded-lg p-3 text-sm",
          SUMMARY[summary.tone],
        )}
      >
        <SummaryIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <div className="min-w-0 break-words">
          <p className="font-medium">{sentence()}</p>
          {/* The notes already say which checks failed. */}
          {reason && !(open.length > 0 && reason.code === "failed_checks") && (
            <p className="mt-1">
              <StatusReason reason={reason} />
            </p>
          )}
        </div>
      </div>
      {checks.length > 0 && (
        <p className="text-xs text-muted-foreground">{count()}</p>
      )}
      {open.length > 0 && (
        <ol className="-mx-2 flex flex-col">
          {open.map((check, index) =>
            note(
              check,
              index + 1,
              "ask",
              check === ibanNote && bankChanges && (
                <div className="px-2 py-2">{bankChanges}</div>
              ),
            ),
          )}
        </ol>
      )}
      {ibanNote === undefined && bankChanges}
      {passed.length + skipped.length > 0 && (
        <details className="group border-t pt-3">
          <summary className="flex cursor-pointer list-none items-center gap-2.5 rounded-lg text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
            <Check aria-hidden="true" className="size-5 p-0.5 text-ok" />
            <span className="flex-1">
              {t("folded", {
                passed: passed.length,
                skipped: skipped.length,
              })}
            </span>
            <ChevronDown
              aria-hidden="true"
              className="size-4 text-muted-foreground transition-transform group-open:rotate-180"
            />
          </summary>
          <ol start={open.length + 1} className="-mx-2 mt-2 flex flex-col">
            {passed.map((check, index) =>
              note(check, open.length + index + 1, "ok"),
            )}
            {skipped.map((check, index) =>
              note(check, open.length + passed.length + index + 1, "info"),
            )}
          </ol>
        </details>
      )}
    </section>
  );
}
