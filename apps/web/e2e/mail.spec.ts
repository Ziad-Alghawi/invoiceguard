import { expect, test } from "@playwright/test";

import { logIn, reviewerLogin } from "./helpers";

/**
 * The inbox (ADR-031): "send sample mail" goes through the same inbox code as an IMAP mail, the
 * rule sorts it as an invoice, and its XRechnung attachment reaches the review queue. On a
 * long-lived stack the attachment may already be an invoice from an earlier run: it is then
 * linked to that invoice as a duplicate (CI starts from an empty stack, so there it is new).
 */

const SUBJECT = "Rechnung 2026-IT-0815 zu Ihrer Bestellung PO-2026-0005";
const ATTACHMENT = "01_it_service_clean.xml";

test("a sample mail's invoice appears in the queue", async ({ page }) => {
  await logIn(page, reviewerLogin());

  await page.getByRole("link", { name: "Mails", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Mails" })).toBeVisible();
  await page.getByLabel("Beispiel-Mail").selectOption({ label: SUBJECT });
  await page.getByRole("button", { name: "Beispiel-Mail senden" }).click();

  const row = page.getByRole("row").filter({ hasText: SUBJECT }).first();
  await expect(row).toBeVisible();
  // Sorted by the attachment rule, no model call.
  await expect(row.getByRole("cell").nth(1)).toHaveText("Rechnungper Regel");

  await row.getByRole("link", { name: SUBJECT }).click();
  const attachment = page.getByRole("listitem").filter({ hasText: ATTACHMENT });
  await expect(attachment).toBeVisible();
  const isNew = (await attachment.textContent())?.includes("neue Rechnung");

  await attachment.getByRole("link", { name: "Rechnung öffnen" }).click();
  await expect(
    page.getByRole("heading", { name: "Demo IT-Service GmbH" }),
  ).toBeVisible();
  await expect(page.getByRole("main").getByText(ATTACHMENT)).toBeVisible();
  if (isNew) {
    await expect(
      page.getByRole("heading", { name: "Per Mail erhalten" }),
    ).toBeVisible();
    await page.getByRole("link", { name: "← Rechnungseingang" }).click();
    await expect(
      page.getByRole("link", { name: ATTACHMENT }).first(),
    ).toBeVisible();
  }
});
