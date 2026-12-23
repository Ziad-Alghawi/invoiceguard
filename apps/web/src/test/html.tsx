import { NextIntlClientProvider } from "next-intl";
import type { ReactElement } from "react";
import { renderToReadableStream } from "react-dom/server.edge";

import { type Locale, TIME_ZONE } from "@/i18n/config";
import { MESSAGES } from "@/test/intl";

/** The page's HTML as the server sends it, with everything inside Suspense. */
export async function html(
  page: ReactElement,
  locale: Locale,
): Promise<string> {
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
