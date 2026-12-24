import { expect, test } from "@playwright/test";

import {
  apiAs,
  invoiceXml,
  logIn,
  openNote,
  reviewerLogin,
  upload,
} from "./helpers";

/**
 * Tax rules (ADR-033): an XRechnung without a delivery date misses a required detail of
 * §14 Abs. 4 Nr. 6 UStG. It is blocked, and the invoice page names the item, the law, the error
 * class and its input-VAT effect.
 */

const login = reviewerLogin();
const run = Date.now().toString();
const file = `e2e-${run}-no-delivery-date.xml`;

test.beforeAll(async () => {
  const api = await apiAs(login);
  const xml = (
    await invoiceXml("ubl_xrechnung.xml", "2026-IT-0815", `E2E-${run}-TAX`)
  )
    .toString("utf-8")
    .replace(/<cac:Delivery>[\s\S]*?<\/cac:Delivery>/, "");
  expect(xml).not.toContain("ActualDeliveryDate");
  expect(await upload(api, file, Buffer.from(xml, "utf-8"))).toBe("blocked");
  await api.dispose();
});

test("a missing delivery date shows as a content error", async ({ page }) => {
  await logIn(page, login);
  await page.getByRole("link", { name: file }).click();

  await openNote(page, "Eine Pflichtangabe fehlt");
  const findings = page.getByTestId("tax-findings");
  await expect(findings.getByText("Inhaltlicher Fehler")).toBeVisible();
  await expect(findings.getByText("Leistungsdatum")).toBeVisible();
  await expect(findings.getByText("§14 Abs. 4 Nr. 6 UStG")).toBeVisible();
  await expect(
    findings.getByText(/Kein Vorsteuerabzug aus dieser Rechnung/),
  ).toBeVisible();
});
