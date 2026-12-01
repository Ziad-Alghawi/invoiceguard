import { expect, test } from "@playwright/test";

import {
  apiAs,
  approverLogin,
  invoiceXml,
  logIn,
  reviewerLogin,
  upload,
} from "./helpers";

/**
 * Approval routing (ADR-037): an approver adds a rule for a cost centre, the reviewer then sees
 * who has to approve and cannot, and the named approver approves. Needs `make seed`, which gives
 * the demo suppliers their cost centres.
 */

const reviewer = reviewerLogin();
const approver = approverLogin();

const run = Date.now().toString();
const invoice = { number: `E2E-${run}-ROUTE`, file: `e2e-${run}-route.xml` };
let invoiceId = "";

test.beforeAll(async () => {
  const api = await apiAs(reviewer);
  const xml = await invoiceXml(
    "ubl_xrechnung.xml",
    "2026-IT-0815",
    invoice.number,
  );
  expect(await upload(api, invoice.file, xml)).toBe("ready");
  const queue = await api.get("/invoices?status=ready&limit=200");
  invoiceId = (
    (await queue.json()) as { id: string; original_filename: string }[]
  ).find((item) => item.original_filename === invoice.file)!.id;
  await api.dispose();
});

// A rule left behind would change who can approve in the other tests.
test.afterAll(async () => {
  const api = await apiAs(approver);
  const { rules } = (await (await api.get("/approval-rules")).json()) as {
    rules: { id: string }[];
  };
  for (const rule of rules) {
    await api.delete(`/approval-rules/${rule.id}`);
  }
  await api.dispose();
});

test("a rule decides who approves the invoice", async ({ page, browser }) => {
  await logIn(page, approver);
  await page.getByRole("link", { name: "Freigaberegeln" }).click();
  const form = page.getByRole("form", { name: "Regel hinzufügen" });
  await form.getByLabel("Kostenstelle (leer: alle)").fill("IT");
  await form.getByLabel("Bruttobetrag über (EUR)").fill("5000");
  const select = form.getByRole("combobox", { name: "Freigeber", exact: true });
  const me = await apiAs(approver);
  const { id, display_name: name } = (await (
    await me.get("/auth/me")
  ).json()) as { id: string; display_name: string };
  await me.dispose();
  await select.selectOption(id);
  await form.getByRole("button", { name: "Regel hinzufügen" }).click();
  const row = page.getByRole("row", { name: /^IT / });
  await expect(row).toContainText("5.000,00 €");
  await expect(row).toContainText(name);

  const other = await browser.newPage();
  await logIn(other, reviewer);
  await other.goto(`/invoices/${invoiceId}`);
  await expect(
    other.getByText(`Als Nächstes gibt frei: ${name}`),
  ).toBeVisible();
  await expect(
    other.getByRole("button", { name: "Freigeben", exact: true }),
  ).toHaveCount(0);
  await other.close();

  await page.goto(`/invoices/${invoiceId}`);
  await page.getByRole("button", { name: "Freigeben", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Wer gibt frei" }),
  ).toHaveCount(0);
  await expect(page.getByRole("complementary")).toContainText("Freigegeben");

  await page.getByRole("link", { name: "Freigaberegeln" }).click();
  await row.getByRole("button", { name: "Löschen" }).click();
  await expect(row).toHaveCount(0);
});
