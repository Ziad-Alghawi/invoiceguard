"use client";

import {
  Briefcase,
  Building2,
  Inbox,
  ListChecks,
  Mail,
  ShieldCheck,
  Upload,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTranslations } from "next-intl";

const ITEMS = {
  invoices: { href: "/invoices", icon: Inbox },
  upload: { href: "/upload", icon: Upload },
  mails: { href: "/mails", icon: Mail },
  payments: { href: "/payments", icon: Wallet },
  suppliers: { href: "/suppliers", icon: Building2 },
  approvals: { href: "/approvals", icon: ListChecks },
  jobs: { href: "/jobs", icon: Briefcase },
  security: { href: "/security", icon: ShieldCheck },
} as const;

/** One entry of the app's navigation; a sub-page such as an invoice belongs to its list. */
export function NavItem({ item }: { item: keyof typeof ITEMS }) {
  const t = useTranslations("Header");
  const pathname = usePathname();
  const { href, icon: Icon } = ITEMS[item];
  const current = pathname === href || pathname.startsWith(`${href}/`);
  return (
    <li>
      <Link
        href={href}
        aria-current={current ? "page" : undefined}
        className="flex min-h-10 items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:outline-2 focus-visible:outline-sidebar-ring aria-[current=page]:bg-sidebar-accent aria-[current=page]:text-sidebar-accent-foreground"
      >
        <Icon aria-hidden="true" className="size-4 shrink-0" />
        {t(item)}
      </Link>
    </li>
  );
}
