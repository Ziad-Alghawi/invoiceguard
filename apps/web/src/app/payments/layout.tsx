import { AppShell } from "@/components/app-shell";

export default function PaymentsLayout({ children }: LayoutProps<"/payments">) {
  return <AppShell>{children}</AppShell>;
}
