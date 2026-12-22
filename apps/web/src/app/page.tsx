import {
  Code,
  FileCheck,
  Mail,
  Play,
  ShieldCheck,
  UserCheck,
} from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { connection } from "next/server";
import { Suspense } from "react";

import { loginAsDemo, setLocale } from "@/app/actions";
import { DemoLogin } from "@/components/demo-login";
import { HealthStatus } from "@/components/health-status";
import { LocaleSwitch } from "@/components/locale-switch";
import { ThemeSwitch } from "@/components/theme-switch";
import { getDemoLogins } from "@/lib/demo";
import { checkApiHealth, getApiUrl } from "@/lib/health";

const GITHUB_URL = "https://github.com/Ziad-Alghawi/invoiceguard";
const RESULTS_URL = `${GITHUB_URL}/blob/main/docs/results.md`;
const VIDEO_URL = "https://youtu.be/79y-CDCUNfQ";

// The values are in the messages; they come from docs/results.md.
const NUMBERS = [
  ["attacksValue", "attacksLabel"],
  ["fraudValue", "fraudLabel"],
  ["costValue", "costLabel"],
] as const;

const STEPS = [
  [Mail, "arriveTitle", "arriveText"],
  [FileCheck, "checkTitle", "checkText"],
  [UserCheck, "decideTitle", "decideText"],
] as const;

async function ApiHealth() {
  await connection();
  const status = await checkApiHealth(getApiUrl());
  return <HealthStatus status={status} />;
}

function LoginLink() {
  const t = useTranslations("Home");
  return (
    <Link
      href="/login"
      className="inline-flex h-11 w-fit items-center rounded-lg bg-primary px-6 text-sm font-medium text-primary-foreground hover:bg-primary/85"
    >
      {t("login")}
    </Link>
  );
}

/** The way in: the demo buttons where the demo logins are configured, else the normal login. */
async function WayIn() {
  // Read at request time, not at build time: one image serves local runs and the demo.
  await connection();
  const roles = getDemoLogins().map((account) => account.role);
  return roles.length > 0 ? (
    <DemoLogin roles={roles} login={loginAsDemo} />
  ) : (
    <LoginLink />
  );
}

function SiteHeader() {
  const t = useTranslations("Home");
  return (
    <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 py-5">
      <span className="flex items-center gap-2 font-heading text-lg font-semibold">
        <ShieldCheck aria-hidden="true" className="size-6 text-emerald-600" />
        InvoiceGuard
      </span>
      <div className="flex items-center gap-4">
        <Link href="/login" className="text-sm underline underline-offset-4">
          {t("login")}
        </Link>
        <LocaleSwitch setLocale={setLocale} />
        <ThemeSwitch />
      </div>
    </header>
  );
}

function Hero() {
  const t = useTranslations("Home");
  const locale = useLocale();
  return (
    <section className="grid items-center gap-10 py-10 lg:grid-cols-2 lg:py-16">
      <div className="flex flex-col gap-6">
        <p className="w-fit rounded-full border px-3 py-1 text-xs font-medium text-muted-foreground">
          {t("tagline")}
        </p>
        <h1 className="font-heading text-4xl font-semibold tracking-tight text-balance sm:text-5xl">
          {t("headline")}
        </h1>
        <p className="max-w-prose text-lg text-pretty text-muted-foreground">
          {t("subline")}
        </p>
        <div className="min-h-24 max-w-md">
          <Suspense fallback={null}>
            <WayIn />
          </Suspense>
        </div>
      </div>
      <Image
        src={`/blocked-invoice-${locale}.webp`}
        alt={t("screenshotAlt")}
        width={1260}
        height={1120}
        priority
        unoptimized
        className="h-auto w-full rounded-xl border shadow-2xl shadow-black/15"
      />
    </section>
  );
}

function Numbers() {
  const t = useTranslations("Home");
  return (
    <section aria-labelledby="numbers" className="border-t py-12">
      <h2 id="numbers" className="font-heading text-2xl font-semibold">
        {t("numbersTitle")}
      </h2>
      <ul className="mt-6 grid gap-4 sm:grid-cols-3">
        {NUMBERS.map(([value, label]) => (
          <li key={value} className="rounded-xl border bg-card p-6">
            <p className="font-heading text-3xl font-semibold tracking-tight">
              {t(value)}
            </p>
            <p className="mt-2 text-sm text-muted-foreground">{t(label)}</p>
          </li>
        ))}
      </ul>
      <a
        href={RESULTS_URL}
        className="mt-4 inline-block text-sm underline underline-offset-4"
      >
        {t("numbersSource")}
      </a>
    </section>
  );
}

function Steps() {
  const t = useTranslations("Home");
  return (
    <section aria-labelledby="steps" className="border-t py-12">
      <h2 id="steps" className="font-heading text-2xl font-semibold">
        {t("stepsTitle")}
      </h2>
      <ol className="mt-6 grid gap-8 sm:grid-cols-3">
        {STEPS.map(([Icon, title, text], index) => (
          <li key={title}>
            <span className="flex items-center gap-3">
              <span className="flex size-10 items-center justify-center rounded-lg bg-muted">
                <Icon aria-hidden="true" className="size-5" />
              </span>
              <span className="font-mono text-sm text-muted-foreground">
                {index + 1}
              </span>
            </span>
            <h3 className="mt-4 font-medium">{t(title)}</h3>
            <p className="mt-1 text-sm text-pretty text-muted-foreground">
              {t(text)}
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** Plain links with a local picture: nothing on this page loads from another site (ADR-042). */
function More() {
  const t = useTranslations("Home");
  return (
    <section aria-labelledby="more" className="border-t py-12">
      <h2 id="more" className="font-heading text-2xl font-semibold">
        {t("moreTitle")}
      </h2>
      <div className="mt-6 grid gap-4 sm:grid-cols-2">
        <a
          href={VIDEO_URL}
          className="overflow-hidden rounded-xl border bg-card transition-colors hover:bg-muted"
        >
          <Image
            src="/video.webp"
            alt={t("videoAlt")}
            width={1280}
            height={720}
            unoptimized
            className="h-auto w-full"
          />
          <span className="block p-6">
            <span className="flex items-center gap-2 font-medium">
              <Play aria-hidden="true" className="size-4" />
              {t("videoTitle")}
            </span>
            <span className="mt-1 block text-sm text-muted-foreground">
              {t("videoText")}
            </span>
          </span>
        </a>
        <a
          href={GITHUB_URL}
          className="h-fit rounded-xl border bg-card p-6 transition-colors hover:bg-muted"
        >
          <span className="flex items-center gap-2 font-medium">
            <Code aria-hidden="true" className="size-4" />
            {t("codeTitle")}
          </span>
          <span className="mt-1 block text-sm text-muted-foreground">
            {t("codeText")}
          </span>
        </a>
      </div>
    </section>
  );
}

export default function Home() {
  const t = useTranslations("Home");
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-6">
      <SiteHeader />
      <main className="flex-1">
        <Hero />
        <Numbers />
        <Steps />
        <More />
      </main>
      <footer className="border-t py-6 text-xs text-muted-foreground">
        <Suspense fallback={<p role="status">{t("checkingApi")}</p>}>
          <ApiHealth />
        </Suspense>
      </footer>
    </div>
  );
}
