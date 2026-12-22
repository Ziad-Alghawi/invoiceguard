import { useTranslations } from "next-intl";
import { connection } from "next/server";
import { Suspense } from "react";

import { HealthStatus } from "@/components/health-status";
import { GITHUB_URL, VIDEO_URL } from "@/components/landing/links";
import { checkApiHealth, getApiUrl } from "@/lib/health";

async function ApiHealth() {
  await connection();
  const status = await checkApiHealth(getApiUrl());
  return <HealthStatus status={status} />;
}

export function SiteFooter() {
  const t = useTranslations("Home");
  return (
    <footer className="mx-auto w-full max-w-[1200px] px-6">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t py-6 text-sm text-muted-foreground">
        <p>{t("footer")}</p>
        <a href={GITHUB_URL} className="underline underline-offset-4">
          {t("nav.github")}
        </a>
        <a href={VIDEO_URL} className="underline underline-offset-4">
          {t("video")}
        </a>
        <div className="text-xs sm:ml-auto">
          <Suspense fallback={<p role="status">{t("checkingApi")}</p>}>
            <ApiHealth />
          </Suspense>
        </div>
      </div>
    </footer>
  );
}
