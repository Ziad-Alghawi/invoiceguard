import Link from "next/link";
import { useTranslations } from "next-intl";
import { connection } from "next/server";
import { cache, type ReactNode, Suspense } from "react";

import { logout, setLocale } from "@/app/actions";
import { NavItem } from "@/components/app-nav";
import { LocaleSwitch } from "@/components/locale-switch";
import { Logo } from "@/components/logo";
import { ShellFrame } from "@/components/shell-frame";
import { ThemeSwitch } from "@/components/theme-switch";
import { apiGet } from "@/lib/api";
import { getDemoLogins } from "@/lib/demo";
import type { User } from "@/lib/invoices";
import { cn } from "@/lib/utils";

/** One request per page, for the approver's links and the user block. */
const currentUser = cache(() => apiGet<User>("/auth/me"));

async function ApproverItems() {
  const user = await currentUser();
  return user.role === "approver" ? (
    <>
      <NavItem item="jobs" />
      <NavItem item="security" />
    </>
  ) : null;
}

/** "Demo Reviewer" → "DR": the first letters of the first and the last word. */
export function initials(name: string): string {
  const letters = name
    .split(/\s+/)
    .map((word) => word.match(/\p{L}/u)?.[0] ?? "")
    .filter(Boolean);
  return [letters[0], letters.length > 1 ? letters.at(-1) : ""]
    .join("")
    .toUpperCase();
}

function UserBlock({ user }: { user: User }) {
  const t = useTranslations("Header");
  const roles = useTranslations("Codes.role");
  return (
    <div className="flex items-center gap-3">
      <span
        aria-hidden="true"
        className="flex size-9 shrink-0 items-center justify-center rounded-full bg-mark text-xs font-semibold text-sidebar-primary-foreground dark:text-sidebar-accent-foreground"
      >
        {initials(user.display_name)}
      </span>
      <div className="min-w-0 flex-1 text-sm">
        <p className="truncate font-medium text-sidebar-accent-foreground">
          {user.display_name}
        </p>
        <div className="flex items-baseline justify-between gap-3 text-xs">
          <p>{roles(user.role)}</p>
          <form action={logout}>
            <button
              type="submit"
              className="rounded underline underline-offset-4 hover:text-sidebar-accent-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sidebar-ring"
            >
              {t("logout")}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

async function CurrentUser() {
  return <UserBlock user={await currentUser()} />;
}

function DemoLine() {
  const t = useTranslations("Header");
  return <p className="text-xs leading-relaxed">{t("demoData")}</p>;
}

async function DemoNote() {
  // Read at request time, not at build time: one image serves local runs and the demo.
  await connection();
  return getDemoLogins().length > 0 ? <DemoLine /> : null;
}

function MainMenu() {
  const t = useTranslations("Header");
  return (
    <>
      <nav aria-label={t("navLabel")}>
        <ul className="flex flex-col gap-1">
          <NavItem item="invoices" />
          <NavItem item="upload" />
          <NavItem item="mails" />
          <NavItem item="payments" />
          <NavItem item="suppliers" />
          <NavItem item="approvals" />
          <Suspense fallback={null}>
            <ApproverItems />
          </Suspense>
        </ul>
      </nav>
      <div className="mt-auto flex flex-col gap-4 px-2">
        <Suspense fallback={null}>
          <DemoNote />
        </Suspense>
        <div className="flex items-center justify-between gap-4">
          <LocaleSwitch setLocale={setLocale} />
          <ThemeSwitch />
        </div>
        <div className="min-h-13 border-t border-sidebar-border pt-4">
          <Suspense fallback={null}>
            <CurrentUser />
          </Suspense>
        </div>
      </div>
    </>
  );
}

/** The logged-in pages: the petrol navigation (ADR-043) and the page in the main area. */
export function AppShell({
  wide = false,
  children,
}: {
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <ShellFrame
      logo={
        <Link
          href="/invoices"
          className="rounded-lg text-sidebar-accent-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sidebar-ring"
        >
          <Logo onPetrol />
        </Link>
      }
      menu={<MainMenu />}
    >
      <div
        className={cn(
          "mx-auto flex w-full flex-1 flex-col gap-6 p-4 sm:p-6",
          wide ? "max-w-7xl" : "max-w-5xl",
        )}
      >
        {children}
      </div>
    </ShellFrame>
  );
}
