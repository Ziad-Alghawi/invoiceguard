import { AppShell } from "@/components/app-shell";

export default function MailsLayout({ children }: LayoutProps<"/mails">) {
  return <AppShell>{children}</AppShell>;
}
