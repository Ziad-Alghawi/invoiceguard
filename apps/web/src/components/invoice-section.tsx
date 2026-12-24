import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

const CARD = "rounded-2xl border bg-card text-card-foreground";
const HEADING = "font-heading text-base font-semibold";

/** A card with a heading in the invoice page's right column. */
export function Section({
  title,
  className,
  children,
}: {
  title: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={cn(CARD, "flex flex-col gap-3 p-4", className)}>
      <h2 className={HEADING}>{title}</h2>
      {children}
    </section>
  );
}

/**
 * The decision: from `lg` up it stays at the bottom of the viewport while longer notes scroll
 * behind it. At most half the viewport high, which the notes' `KEEP_CLEAR` margin counts on.
 */
export function StickySection(props: { title: string; children: ReactNode }) {
  return (
    <Section
      {...props}
      className="lg:[@media(min-height:44rem)]:sticky lg:[@media(min-height:44rem)]:bottom-4 lg:[@media(min-height:44rem)]:z-10 lg:[@media(min-height:44rem)]:max-h-[50vh] lg:[@media(min-height:44rem)]:overflow-y-auto lg:[@media(min-height:44rem)]:shadow-lg [&_*]:scroll-mb-4"
    />
  );
}

/** What a focused element above the sticky decision needs, so the browser scrolls it clear. */
export const KEEP_CLEAR =
  "lg:[@media(min-height:44rem)]:[&_*]:scroll-mb-[calc(50vh+2rem)]";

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
