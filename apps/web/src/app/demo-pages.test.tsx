import { NextIntlClientProvider } from "next-intl";
import type { ReactElement } from "react";
import { renderToReadableStream } from "react-dom/server.edge";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import LoginPage from "@/app/login/page";
import Home from "@/app/page";
import { type Locale, TIME_ZONE } from "@/i18n/config";
import { MESSAGES } from "@/test/intl";

vi.mock("next/server", () => ({ connection: async () => undefined }));
vi.mock("next-intl/server", () => ({ getTranslations: vi.fn() }));
vi.mock("@/app/actions", () => ({
  login: vi.fn(),
  loginAsDemo: vi.fn(),
  setLocale: vi.fn(),
}));

// Made up for the tests.
const DEMO = {
  DEMO_LOGIN_EMAIL: "demo@example.com",
  DEMO_LOGIN_PASSWORD: "shared-demo-pass", // pragma: allowlist secret
  DEMO_APPROVER_EMAIL: "approver@example.com",
  DEMO_APPROVER_PASSWORD: "shared-approver-pass", // pragma: allowlist secret
};

const PAGES: [string, () => ReactElement][] = [
  ["landing page", () => <Home />],
  ["login page", () => <LoginPage />],
];

/** The page's HTML as the server sends it, with everything inside Suspense. */
async function html(page: ReactElement, locale: Locale): Promise<string> {
  const stream = await renderToReadableStream(
    <NextIntlClientProvider
      locale={locale}
      messages={MESSAGES[locale]}
      timeZone={TIME_ZONE}
    >
      {page}
    </NextIntlClientProvider>,
  );
  await stream.allReady;
  return new Response(stream).text();
}

beforeEach(() => {
  vi.stubEnv("API_URL", "");
  for (const name of Object.keys(DEMO)) {
    vi.stubEnv(name, "");
  }
});

afterEach(() => {
  vi.unstubAllEnvs();
});

describe.each(PAGES)("%s", (_name, page) => {
  it.each(["de", "en"] as const)(
    "offers both demo logins in %s and never sends their credentials",
    async (locale) => {
      for (const [name, value] of Object.entries(DEMO)) {
        vi.stubEnv(name, value);
      }
      const content = await html(page(), locale);
      expect(content).toContain(MESSAGES[locale].DemoLogin.reviewer);
      expect(content).toContain(MESSAGES[locale].DemoLogin.approver);
      for (const secret of Object.values(DEMO)) {
        expect(content).not.toContain(secret);
      }
    },
  );

  it("offers only the normal login without demo logins", async () => {
    const content = await html(page(), "en");
    expect(content).toContain(MESSAGES.en.Login.submit);
    expect(content).not.toContain(MESSAGES.en.DemoLogin.reviewer);
    expect(content).not.toContain(MESSAGES.en.DemoLogin.approver);
  });
});

describe("landing page", () => {
  it("loads nothing from another site", async () => {
    const content = await html(<Home />, "de");
    const sources = [
      ...content.matchAll(/\ssrc(?:set)?="([^"]*)"/gi),
      ...content.matchAll(/url\(([^)]*)\)/gi),
    ].map(([, source]) => source);
    expect(sources.filter((source) => !/^\/(?!\/)/.test(source))).toEqual([]);
    expect(content).not.toContain("<iframe");
  });
});
