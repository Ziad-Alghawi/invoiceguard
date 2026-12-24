import { expect, test } from "@playwright/test";

import {
  apiAs,
  approverLogin,
  history,
  invoiceXml,
  logIn,
  openCard,
  openNote,
  openPassed,
  reviewerLogin,
  upload,
} from "./helpers";

/**
 * A bank change request (ADR-035) in the browser: a known supplier's new IBAN blocks the
 * invoice; the uploader cannot decide it, an approver confirms it after a call-back to the
 * master-data number.
 */

const run = Date.now().toString();
const file = `e2e-${run}-bankchange.xml`;
const reviewer = reviewerLogin();
const approver = approverLogin();

/** A new, valid German IBAN per run: a confirmed one stays in the supplier's accounts. */
function newIban(): string {
  const bban = `87654321${run.slice(-10)}`;
  const check = BigInt(98) - (BigInt(`${bban}131400`) % BigInt(97));
  return `DE${check.toString().padStart(2, "0")}${bban}`;
}

const iban = newIban();

test.beforeAll(async () => {
  const api = await apiAs(reviewer);
  const xml = await invoiceXml(
    "ubl_fraud_iban.xml",
    "2026-IT-0816",
    `E2E-${run}-BANK`,
  );
  // Another supplier than the other tests' fraud invoices: confirming changes its accounts.
  const changed = xml
    .toString("utf-8")
    .replaceAll("DE999000033", "DE999000050")
    .replace("DE58876543210000000099", iban); // pragma: allowlist secret
  expect(changed).toContain(iban);
  expect(await upload(api, file, Buffer.from(changed, "utf-8"))).toBe(
    "blocked",
  );
  await api.dispose();
});

test("an approver confirms a new IBAN after a call-back", async ({ page }) => {
  const banner = page.getByRole("region", {
    name: "Neue Bankverbindung – Zahlung gesperrt",
  });

  // The reviewer uploaded it: they see the request, but no decision and no override.
  await logIn(page, reviewer);
  const row = page.getByRole("row").filter({ hasText: file });
  await expect(
    row.getByText("Neues Bankkonto, bitte bestätigen"),
  ).toBeVisible();
  await row.getByRole("link", { name: file }).click();
  await expect(banner).toContainText(iban);
  await expect(banner).toContainText("+49 30 23125 105");
  await expect(banner.getByRole("button", { name: "Bestätigen" })).toHaveCount(
    0,
  );
  await expect(
    page.getByRole("button", { name: "Ausnahmefreigabe beantragen" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Abmelden" }).click();

  await logIn(page, approver);
  await page.getByRole("link", { name: file }).click();
  await banner.getByRole("button", { name: "Bestätigen" }).click();
  const dialog = page.getByRole("dialog", {
    name: "Rückruf dokumentieren",
  });
  await dialog.getByLabel("Wer wurde angerufen?").fill("Frau Beispiel");
  await dialog.getByLabel("Notiz zum Anruf").fill("IBAN am Telefon bestätigt.");
  await dialog.getByRole("button", { name: "Bestätigen" }).click();

  await expect(page.getByText(/nach Anruf bei Frau Beispiel/)).toBeVisible();
  await openCard(page, "Verlauf");
  await expect(
    history(page).getByText("Bankänderung bestätigt", { exact: true }),
  ).toBeVisible();
  // The worker runs the checks again on the new master data.
  await expect(async () => {
    await page.reload();
    await expect(
      history(page).getByText("Zahlung an das bekannte Bankkonto"),
    ).toBeAttached({ timeout: 1_000 });
    await openPassed(page);
    await openNote(page, /Zahlung an das bekannte Bankkonto/);
    await expect(page.getByText(/matches a verified account of/)).toBeVisible({
      timeout: 1_000,
    });
  }).toPass({ timeout: 60_000 });
  await expect(banner).toHaveCount(0);

  // The supplier screen now knows the account; an approver can edit the master data.
  await page.getByRole("link", { name: "Lieferanten", exact: true }).click();
  await page.getByRole("link", { name: "Exempel Druck & Medien GmbH" }).click();
  await expect(
    page.getByRole("listitem").filter({ hasText: iban }),
  ).toBeVisible();
  const form = page.getByRole("form", { name: "Stammdaten" });
  await form.getByRole("button", { name: "Speichern" }).click();
  await expect(form.getByRole("button", { name: "Speichern" })).toBeEnabled();
  await expect(form.getByRole("alert")).toHaveCount(0);
});
