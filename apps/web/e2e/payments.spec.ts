import { type APIRequestContext, expect, test } from "@playwright/test";

import { apiAs, approverLogin, invoiceXml, logIn, upload } from "./helpers";

/**
 * The Skonto view (ADR-036): an XRechnung with a 2 % discount for ten days is approved and shows
 * with its discount and the euros at stake.
 */

const login = approverLogin();

const run = Date.now().toString();
const invoice = { number: `E2E-${run}-SKONTO`, file: `e2e-${run}-skonto.xml` };

function isoDay(offset: number): string {
  const day = new Date(Date.now() + offset * 24 * 60 * 60 * 1000);
  return day.toLocaleDateString("sv-SE", { timeZone: "Europe/Berlin" });
}

/** The clean fixture, issued today, with the discount in its payment terms (BT-20). */
async function skontoXml(): Promise<Buffer> {
  const xml = (
    await invoiceXml("ubl_xrechnung.xml", "2026-IT-0815", invoice.number)
  ).toString("utf-8");
  const changed = xml
    .replace(/<cbc:IssueDate>[^<]+/, `<cbc:IssueDate>${isoDay(0)}`)
    .replace(/<cbc:DueDate>[^<]+/, `<cbc:DueDate>${isoDay(30)}`)
    .replace("ohne Abzug.", "ohne Abzug.\n#SKONTO#TAGE=10#PROZENT=2.00#\n");
  expect(changed).toContain("#SKONTO#");
  return Buffer.from(changed, "utf-8");
}

async function approve(api: APIRequestContext) {
  const queue = await api.get("/invoices?status=ready&limit=200");
  const found = (
    (await queue.json()) as { id: string; original_filename: string }[]
  ).find((item) => item.original_filename === invoice.file);
  expect(found).toBeDefined();
  const response = await api.post(`/invoices/${found!.id}/approve`, {
    data: {},
  });
  expect(response.status(), await response.text()).toBe(200);
}

test.beforeAll(async () => {
  const api = await apiAs(login);
  expect(await upload(api, invoice.file, await skontoXml())).toBe("ready");
  await approve(api);
  await api.dispose();
});

test("an approved invoice shows with its discount and the euros at stake", async ({
  page,
}) => {
  await logIn(page, login);
  await page.getByRole("link", { name: "Zahlungen" }).click();
  await expect(
    page.getByRole("heading", { name: "Skonto und Fälligkeit" }),
  ).toBeVisible();

  const row = page.getByRole("row", { name: new RegExp(invoice.number) });
  // 2 % of the 5,137.23 to pay.
  await expect(row).toContainText("102,74 € (2 %)");
  await expect(page.getByRole("definition")).toContainText("€");

  await page.getByRole("link", { name: "Fällig am" }).click();
  await expect(page).toHaveURL(/sort=due/);
  await expect(row).toBeVisible();
});
