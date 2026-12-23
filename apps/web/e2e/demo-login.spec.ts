import { expect, test } from "@playwright/test";

/**
 * One-click demo login (ADR-042) from the landing page. Needs the web server's DEMO_* variables
 * set to the two seeded users.
 */
for (const { button, role } of [
  { button: "Demo öffnen", role: "Prüfer" },
  { button: "Als Freigeber", role: "Freigeber" },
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
    // The hero's buttons; the header and the call to action repeat the first one.
    await page
      .getByRole("main")
      .getByRole("button", { name: button, exact: true })
      .first()
      .click();

    await expect(page).toHaveURL(/\/invoices$/);
    await expect(
      page.getByRole("heading", { name: "Ihre Rechnungen" }),
    ).toBeVisible();
    await expect(page.getByText(role, { exact: true })).toBeVisible();
    expect(errors).toEqual([]);
  });
}
