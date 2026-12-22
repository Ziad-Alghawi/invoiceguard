import type { Metadata } from "next";
import { Geist_Mono, Inter, Inter_Tight } from "next/font/google";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { HtmlLang } from "@/components/html-lang";
import { DEFAULT_LOCALE, HTML_LANG_SCRIPT } from "@/i18n/config";
import { THEME_SCRIPT } from "@/lib/theme";
import "./globals.css";

const inter = Inter({
  variable: "--font-sans",
  subsets: ["latin"],
});

const interTight = Inter_Tight({
  variable: "--font-heading",
  subsets: ["latin"],
  weight: ["500", "600"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("Metadata");
  const home = await getTranslations("Home");
  // The headline without its marker tag.
  const headline = home.markup("headline", { mark: (chunks) => chunks });
  const title = `InvoiceGuard: ${headline}`;
  const description = home("subline");
  // Read at request time like the demo logins: a link preview needs absolute URLs (ADR-042).
  const webUrl = process.env.WEB_URL || "http://localhost:3000";
  return {
    metadataBase: new URL(webUrl),
    title: "InvoiceGuard",
    description: t("description"),
    openGraph: {
      type: "website",
      siteName: "InvoiceGuard",
      url: "/",
      title,
      description,
      images: [
        {
          url: "/og.png",
          width: 1200,
          height: 630,
          alt: home("previewAlt"),
        },
      ],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
      images: ["/og.png"],
    },
  };
}

/** Messages and the locale from the cookie, for server and client components below. */
async function IntlProvider({ children }: { children: React.ReactNode }) {
  const locale = await getLocale();
  return (
    <NextIntlClientProvider>
      <HtmlLang locale={locale} />
      {children}
    </NextIntlClientProvider>
  );
}

/**
 * The language comes from a cookie (ADR-027). Reading it here would make the static shell
 * request-bound (cacheComponents), so <html lang> starts as the default, the inline script sets
 * it before the first paint, and everything with text renders inside the Suspense boundary. The
 * theme (light or dark) is set the same way, from its own cookie (lib/theme.ts).
 */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang={DEFAULT_LOCALE}
      suppressHydrationWarning
      className={`${inter.variable} ${interTight.variable} ${geistMono.variable} h-full antialiased`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: HTML_LANG_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="flex min-h-full flex-col">
        <Suspense fallback={null}>
          <IntlProvider>{children}</IntlProvider>
        </Suspense>
      </body>
    </html>
  );
}
