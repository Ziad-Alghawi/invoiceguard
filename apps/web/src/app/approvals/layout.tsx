import { AppShell } from "@/components/app-shell";

export default function ApprovalsLayout({
  children,
}: LayoutProps<"/approvals">) {
  return <AppShell>{children}</AppShell>;
}
