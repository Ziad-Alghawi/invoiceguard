import { expect, test } from "@playwright/test";

/**
 * One-click demo login (ADR-042) from the landing page. Needs the web server's DEMO_* variables
 * set to the two seeded users.
 */
for (const { button, role } of [
  { button: "Als Prüfer testen", role: "Prüfer" },
  { button: "Als Freigeber testen", role: "Freigeber" },
]) {
  test(`"${button}" opens the queue as ${role}`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") {
        errors.push(message.text());
      }
    });

    await page.goto("/");
    await page.getByRole("button", { name: button }).click();

    await expect(page).toHaveURL(/\/invoices$/);
    await expect(
      page.getByRole("heading", { name: "Rechnungseingang" }),
    ).toBeVisible();
    await expect(page.getByText(`· ${role}`)).toBeVisible();
    expect(errors).toEqual([]);
  });
}
