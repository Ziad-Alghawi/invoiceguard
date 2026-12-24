import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

const CARD = "rounded-2xl border bg-card text-card-foreground";
const HEADING = "font-heading text-base font-semibold";

/** A card with a heading in the invoice page's right column. */
export function Section({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <section className={cn(CARD, "flex flex-col gap-3 p-4")}>
      <h2 className={HEADING}>{title}</h2>
      {children}
    </section>
  );
}

/** A card that opens from its heading; the hint stays visible when it is closed. */
export function FoldSection({
  title,
  hint,
  open = false,
  children,
}: {
  title: string;
  hint?: ReactNode;
  open?: boolean;
  children: ReactNode;
}) {
  return (
    <details open={open} className={cn(CARD, "group/fold")}>
      <summary className="flex cursor-pointer list-none items-start gap-3 rounded-2xl p-4 focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
        <div className="min-w-0 flex-1">
          <h2 className={HEADING}>{title}</h2>
          {hint && <p className="mt-1 text-sm text-ask">{hint}</p>}
        </div>
        <ChevronDown
          aria-hidden="true"
          className="mt-1 size-4 shrink-0 text-muted-foreground transition-transform group-open/fold:rotate-180"
        />
      </summary>
      <div className="flex flex-col gap-3 px-4 pb-4">{children}</div>
    </details>
  );
}
