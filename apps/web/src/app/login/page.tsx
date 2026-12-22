import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";
import { connection } from "next/server";
import { Suspense } from "react";

import { login, loginAsDemo, setLocale } from "@/app/actions";
import { DemoLogin } from "@/components/demo-login";
import { LocaleSwitch } from "@/components/locale-switch";
import { LoginForm } from "@/components/login-form";
import { getDemoLogins } from "@/lib/demo";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("Metadata"))("login") };
}

async function Demo({ note }: { note: string }) {
  // Read at request time, not at build time: one image serves local runs and the demo.
  await connection();
  const roles = getDemoLogins().map((account) => account.role);
  return (
    roles.length > 0 && (
      <DemoLogin roles={roles} login={loginAsDemo} note={note} />
    )
  );
}

export default function LoginPage() {
  const t = useTranslations("Login");
  const demo = useTranslations("DemoLogin");
  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-4 p-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="font-heading text-2xl font-semibold">InvoiceGuard</h1>
        <LocaleSwitch setLocale={setLocale} />
      </div>
      <p className="text-sm text-muted-foreground">{t("intro")}</p>
      <Suspense fallback={null}>
        <Demo note={demo("note")} />
      </Suspense>
      <LoginForm login={login} />
    </main>
  );
}
