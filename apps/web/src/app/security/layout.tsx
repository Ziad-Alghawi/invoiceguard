import { AppShell } from "@/components/app-shell";

export default function SecurityLayout({ children }: LayoutProps<"/security">) {
  return <AppShell>{children}</AppShell>;
}
