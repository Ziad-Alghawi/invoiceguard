import { useTranslations } from "next-intl";

import { InvoiceSamples } from "@/components/landing/invoice-samples";
import { WayIn } from "@/components/landing/way-in";

export function Hero() {
  const t = useTranslations("Home");
  return (
    <section className="mx-auto grid w-full max-w-[1200px] items-center gap-12 px-6 pt-10 pb-20 lg:grid-cols-[minmax(0,5fr)_minmax(0,8fr)] lg:pt-16">
      <div>
        <h1 className="font-heading text-[2.75rem] leading-[1.08] font-semibold tracking-[-0.025em] text-balance sm:text-[3.5rem]">
          {t.rich("headline", {
            mark: (chunks) => (
              <mark className="bg-transparent bg-[linear-gradient(transparent_60%,var(--mark)_60%,var(--mark)_92%,transparent_92%)] box-decoration-clone text-inherit">
                {chunks}
              </mark>
            ),
          })}
        </h1>
        <p className="mt-6 mb-8 max-w-[34rem] text-lg text-pretty text-muted-foreground">
          {t("subline")}
        </p>
        <WayIn note={t("micro")}>
          <a
            href="#so-gehts"
            className="text-sm font-medium underline-offset-4 hover:underline"
          >
            {t("howLink")}
          </a>
        </WayIn>
      </div>
      <InvoiceSamples />
    </section>
  );
}
