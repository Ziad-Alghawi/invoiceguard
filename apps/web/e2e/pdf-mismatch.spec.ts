import { readFile } from "node:fs/promises";
import path from "node:path";

import { expect, test } from "@playwright/test";

import { apiAs, logIn, openNote, reviewerLogin, upload } from "./helpers";

/**
 * PDF-vs-XML (ADR-034): a hybrid invoice whose printed IBAN differs from the XML's payee IBAN is
 * blocked, and the invoice page shows both. The fixture is a made-up ZUGFeRD PDF:
 * `cii_xrechnung.xml` embedded in a page that prints another account.
 */

const login = reviewerLogin();
const run = Date.now().toString();
const file = `e2e-${run}-iban-mismatch.pdf`;

test.beforeAll(async () => {
  const api = await apiAs(login);
  const pdf = await readFile(
    path.join(__dirname, "fixtures", "zugferd-iban-mismatch.pdf"),
  );
  // A PDF comment after the end makes the file new for the SHA-256 duplicate check.
  const unique = Buffer.concat([pdf, Buffer.from(`\n% ${run}\n`)]);
  expect(await upload(api, file, unique)).toBe("blocked");
  await api.dispose();
});

test("an IBAN printed differently from the XML shows as a mismatch", async ({
  page,
}) => {
  await logIn(page, login);
  await page.getByRole("link", { name: file }).click();

  await openNote(page, "PDF und XML stimmen nicht überein");
  const findings = page.getByTestId("pdf-xml-findings");
  await expect(findings.getByText(/PDF und XML weichen ab/)).toBeVisible();
  await expect(findings.getByText("IBAN des Empfängers")).toBeVisible();
  await expect(findings.getByText(/DE89370400440532013000/)).toBeVisible();
});
