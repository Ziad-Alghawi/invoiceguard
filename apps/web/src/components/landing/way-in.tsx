import Link from "next/link";
import { useTranslations } from "next-intl";
import { connection } from "next/server";
import { type ReactNode, Suspense } from "react";

import { loginAsDemo } from "@/app/actions";
import { DemoLogin } from "@/components/demo-login";
import { getDemoLogins } from "@/lib/demo";
import type { Role } from "@/lib/invoices";

type Props = { only?: Role; note?: string; children?: ReactNode };

function LoginLink({ note, children }: Props) {
  const t = useTranslations("Home");
  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <Link
          href="/login"
          className="inline-flex h-11 items-center rounded-lg bg-primary px-5 text-sm font-medium text-primary-foreground hover:bg-primary/90"
        >
          {t("login")}
        </Link>
        {children}
      </div>
      {note && <p className="mt-4 text-sm text-muted-foreground">{note}</p>}
    </div>
  );
}

async function DemoOrLogin({ only, ...props }: Props) {
  // Read at request time, not at build time: one image serves local runs and the demo.
  await connection();
  const roles = getDemoLogins()
    .map((account) => account.role)
    .filter((role) => !only || role === only);
  return roles.length > 0 ? (
    <DemoLogin roles={roles} login={loginAsDemo} {...props} />
  ) : (
    <LoginLink {...props} />
  );
}

/** The way in: the demo buttons where the demo logins are configured, else the normal login. */
export function WayIn(props: Props) {
  return (
    <div className="min-h-11">
      <Suspense fallback={null}>
        <DemoOrLogin {...props} />
      </Suspense>
    </div>
  );
}
