import { Lightbulb } from "lucide-react";
import { useTranslations } from "next-intl";

/** How much of the waiting work is ready to approve, and the keyboard tip beside it. */
export function ReviewSummary({
  ready,
  needs,
}: {
  ready: number;
  needs: number;
}) {
  const t = useTranslations("Queue");
  return (
    <div className="grid gap-4 md:grid-cols-[3fr_2fr]">
      <div className="flex flex-col gap-3 rounded-2xl border bg-card px-5 py-4">
        <p className="font-medium">
          {t("summary", { ready, total: ready + needs })}
        </p>
        <div
          role="img"
          aria-label={t("summaryBar", { ready, needs })}
          className="flex h-2 gap-0.5 overflow-hidden rounded-full"
        >
          {ready > 0 && <div className="bg-ok" style={{ flexGrow: ready }} />}
          {needs > 0 && <div className="bg-ask" style={{ flexGrow: needs }} />}
        </div>
        <p className="flex flex-wrap items-center gap-x-2 text-sm text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <span aria-hidden="true" className="size-2 rounded-full bg-ok" />
            {t("legendReady", { ready })}
          </span>
          <span aria-hidden="true">·</span>
          <span className="flex items-center gap-1.5">
            <span aria-hidden="true" className="size-2 rounded-full bg-ask" />
            {t("legendNeeds", { needs })}
          </span>
        </p>
      </div>
      <p className="flex items-center gap-3 rounded-2xl bg-accent px-5 py-4 text-sm text-accent-foreground">
        <Lightbulb aria-hidden="true" className="size-5 shrink-0" />
        {t("tip")}
      </p>
    </div>
  );
}
