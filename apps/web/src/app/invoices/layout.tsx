import { AppShell } from "@/components/app-shell";

export default function InvoicesLayout({ children }: LayoutProps<"/invoices">) {
  return <AppShell wide>{children}</AppShell>;
}
