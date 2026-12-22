import { CircleCheck, CircleX } from "lucide-react";
import { useTranslations } from "next-intl";

import type { ApiHealth } from "@/lib/health";
import { cn } from "@/lib/utils";

export function HealthStatus({ status }: { status: ApiHealth }) {
  const t = useTranslations("Home");
  const ok = status === "ok";
  const Icon = ok ? CircleCheck : CircleX;
  return (
    <p
      role="status"
      className={cn(
        "inline-flex items-center gap-1.5",
        ok ? "text-emerald-700 dark:text-emerald-400" : "text-destructive",
      )}
    >
      <Icon aria-hidden="true" className="size-3.5" />
      {t(ok ? "apiOk" : "apiUnreachable")}
    </p>
  );
}
