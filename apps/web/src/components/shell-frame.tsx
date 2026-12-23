"use client";

import { Menu, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { type ReactNode, useId, useRef, useState } from "react";

import { cn } from "@/lib/utils";

/**
 * The frame of the logged-in pages: a fixed sidebar from `lg` up, below it a top bar whose button
 * opens the same menu. The ids are per instance, because the router keeps visited pages (hidden)
 * in the document. The sidebar is a `header`: `complementary` is the invoice page's own aside.
 */
export function ShellFrame({
  logo,
  menu,
  children,
}: {
  logo: ReactNode;
  menu: ReactNode;
  children: ReactNode;
}) {
  const t = useTranslations("Header");
  const contentId = useId();
  const menuId = useId();
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const Icon = open ? X : Menu;

  return (
    <div className="flex flex-1 flex-col lg:pl-60">
      <a
        href={`#${contentId}`}
        className="sr-only z-50 rounded-lg bg-card px-4 py-2 text-sm font-medium text-foreground shadow-lg outline-ring focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:px-4 focus:py-2 focus:outline-2"
      >
        {t("skip")}
      </a>
      <header
        className="on-petrol bg-sidebar text-sidebar-foreground lg:fixed lg:inset-y-0 lg:left-0 lg:z-40 lg:flex lg:w-60 lg:flex-col lg:overflow-y-auto"
        onClick={(event) => {
          if (event.target instanceof Element && event.target.closest("a")) {
            setOpen(false);
          }
        }}
        onKeyDown={(event) => {
          // Only the menu closes, not the invoice behind it (InvoiceShortcuts).
          if (event.key === "Escape" && open) {
            event.stopPropagation();
            setOpen(false);
            button.current?.focus();
          }
        }}
      >
        <div className="flex items-center justify-between gap-4 px-5 py-3 lg:pt-6 lg:pb-5">
          {logo}
          <button
            ref={button}
            type="button"
            aria-expanded={open}
            aria-controls={menuId}
            onClick={() => setOpen(!open)}
            className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-sidebar-accent px-3 text-sm font-medium text-sidebar-accent-foreground focus-visible:outline-2 focus-visible:outline-sidebar-ring lg:hidden"
          >
            <Icon aria-hidden="true" className="size-4" />
            {t("menu")}
          </button>
        </div>
        <div
          id={menuId}
          className={cn(
            "flex-1 flex-col gap-6 px-3 pb-5 lg:flex",
            open ? "flex" : "hidden",
          )}
        >
          {menu}
        </div>
      </header>
      <div
        id={contentId}
        tabIndex={-1}
        className="flex min-w-0 flex-1 flex-col outline-none"
      >
        {children}
      </div>
    </div>
  );
}
