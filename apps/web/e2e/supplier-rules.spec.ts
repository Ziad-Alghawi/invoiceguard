import { expect, test } from "@playwright/test";

import {
  apiAs,
  approverLogin,
  invoiceXml,
  logIn,
  openNote,
  openPassed,
  upload,
} from "./helpers";

/**
 * Learned supplier rules and the line match (ADR-039): a reviewer's correction repeated becomes a
 * suggestion, an approver accepts it, and the next invoice shows the applied rule. The item name
 * is unique per run, so earlier runs teach nothing. Needs `make seed`.
 */

const approver = approverLogin();
const SUPPLIER_VAT_ID = "DE999000033";
const ACCOUNT = "4964";

const run = Date.now().toString();
// Letters only, so no part of it reads as a date.
const token = [...run].map((digit) => "abcdefghij"[Number(digit)]).join("");
const item = `Wartungsvertrag ${token}`;
const ids: string[] = [];

test.beforeAll(async () => {
  const api = await apiAs(approver);
  for (const n of [1, 2, 3, 4]) {
    const number = `E2E-${run}-RULE-${n}`;
    const xml = await invoiceXml("ubl_xrechnung.xml", "2026-IT-0815", number);
    const renamed = Buffer.from(
      xml.toString("utf-8").replace("Notebook 14 Zoll, 32 GB RAM", item),
      "utf-8",
    );
    expect(await upload(api, `e2e-${run}-rule-${n}.xml`, renamed)).toBe(
      "ready",
    );
    const queue = await api.get("/invoices?status=ready&limit=200");
    ids.push(
      (
        (await queue.json()) as { id: string; original_filename: string }[]
      ).find((found) => found.original_filename === `e2e-${run}-rule-${n}.xml`)!
        .id,
    );
  }
  // The first books one account, the next two a person corrects to another.
  for (const [index, account] of ["4806", ACCOUNT, ACCOUNT].entries()) {
    const response = await api.post(`/invoices/${ids[index]}/approve`, {
      data: {
        bookings: [
          { line_no: 1, account },
          { line_no: 2, account: "4806" },
        ],
      },
    });
    expect(response.status(), await response.text()).toBe(200);
  }
  await api.dispose();
});

// A rule left behind would pre-fill later runs' lines.
test.afterAll(async () => {
  const api = await apiAs(approver);
  const suppliers = (await (await api.get("/suppliers")).json()) as {
    id: string;
    vat_id: string;
  }[];
  const { id } = suppliers.find((found) => found.vat_id === SUPPLIER_VAT_ID)!;
  const { rules } = (await (
    await api.get(`/suppliers/${id}/rules`)
  ).json()) as {
    rules: { id: string; example_text: string }[];
  };
  for (const rule of rules.filter((found) => found.example_text === item)) {
    await api.delete(`/suppliers/${id}/rules/${rule.id}`);
  }
  await api.dispose();
});

test("an accepted rule is shown on the next invoice", async ({ page }) => {
  await logIn(page, approver);
  await page.getByRole("link", { name: "Lieferanten" }).click();
  await page.getByRole("link", { name: "Demo IT-Service GmbH" }).click();

  const suggestion = page
    .getByRole("list", { name: "Regelvorschläge" })
    .getByRole("listitem")
    .filter({ hasText: item });
  await expect(suggestion).toContainText(ACCOUNT);
  await suggestion.getByRole("button", { name: "Regel übernehmen" }).click();
  await expect(suggestion).toHaveCount(0);
  await expect(
    page
      .getByRole("list", { name: "Regeln", exact: true })
      .getByRole("listitem")
      .filter({ hasText: item }),
  ).toContainText("Aktiv · Version 1");

  await page.goto(`/invoices/${ids[3]}`);
  await expect(
    page.getByText(`Position 1: angewendete Regel (Version 1): ${ACCOUNT}`),
  ).toBeVisible();
  await expect(page.getByLabel(`1. ${item}`)).toHaveValue(ACCOUNT);
  await openPassed(page);
  await openNote(page, /Passt zur Bestellung/);
  await expect(
    page
      .getByRole("table", { name: "Positionen gegen die Bestellung" })
      .getByRole("row")
      .filter({ hasText: item }),
  ).toContainText("Passt");
});
