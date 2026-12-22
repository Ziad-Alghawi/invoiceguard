import { useTranslations } from "next-intl";

import { setLocale } from "@/app/actions";
import { GITHUB_URL } from "@/components/landing/links";
import { WayIn } from "@/components/landing/way-in";
import { LocaleSwitch } from "@/components/locale-switch";
import { Logo } from "@/components/logo";
import { ThemeSwitch } from "@/components/theme-switch";

const LINK = "underline-offset-4 hover:underline";

export function SiteHeader() {
  const t = useTranslations("Home.nav");
  return (
    <header className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center gap-x-8 gap-y-3 px-6 py-5">
      <Logo />
      <nav
        aria-label={t("label")}
        className="hidden gap-6 text-sm min-[720px]:flex"
      >
        <a href="#so-gehts" className={LINK}>
          {t("steps")}
        </a>
        <a href="#anbindung" className={LINK}>
          {t("connections")}
        </a>
        <a href="#grundsaetze" className={LINK}>
          {t("principles")}
        </a>
        <a href={GITHUB_URL} className={LINK}>
          {t("github")}
        </a>
      </nav>
      <div className="flex w-full items-center gap-4 sm:ml-auto sm:w-auto">
        <LocaleSwitch setLocale={setLocale} />
        <ThemeSwitch />
        <div className="ml-auto">
          <WayIn only="reviewer" />
        </div>
      </div>
    </header>
  );
}
