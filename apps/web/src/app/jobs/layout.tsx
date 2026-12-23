import { AppShell } from "@/components/app-shell";

export default function JobsLayout({ children }: LayoutProps<"/jobs">) {
  return <AppShell>{children}</AppShell>;
}
