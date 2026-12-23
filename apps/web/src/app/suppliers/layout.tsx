import { AppShell } from "@/components/app-shell";

export default function SuppliersLayout({
  children,
}: LayoutProps<"/suppliers">) {
  return <AppShell>{children}</AppShell>;
}
