"use client";

import { type ReactNode, useEffect, useRef } from "react";

/**
 * The inbox's row of filters. It scrolls sideways without a scrollbar where it does not fit, and
 * starts with the active filter in view.
 */
export function FilterTabs({
  label,
  active,
  children,
}: {
  label: string;
  /** The active filter: a change scrolls to it. */
  active: string;
  children: ReactNode;
}) {
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    const row = nav.current;
    const tab = row?.querySelector('[aria-current="page"]');
    if (row && tab) {
      // Only the row moves; scrollIntoView could scroll the page too.
      const from = row.getBoundingClientRect();
      const to = tab.getBoundingClientRect();
      row.scrollLeft += to.left + to.width / 2 - (from.left + from.width / 2);
    }
  }, [active]);
  return (
    <nav
      ref={nav}
      aria-label={label}
      className="flex max-w-full [scrollbar-width:none] gap-1 overflow-x-auto rounded-xl bg-secondary p-1 [&::-webkit-scrollbar]:hidden"
    >
      {children}
    </nav>
  );
}
