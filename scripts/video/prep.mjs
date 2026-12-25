// Hidden set-up on the demo before scenes are recorded (not recorded itself). Each helper checks
// first and only changes the demo when something is missing, so a re-run does not pile up data.
// Everything it creates is removed by the demo's nightly reset (03:00 Europe/Berlin).
import { readFile } from "node:fs/promises";
import path from "node:path";

import { BASE, ROOT, VIEWPORT, login, sleep } from "./lib.mjs";

const FIXTURES = path.join(ROOT, "apps", "api", "tests", "fixtures");
const E2E_FIXTURES = path.join(ROOT, "apps", "web", "e2e", "fixtures");

export const FILES = {
  tax: "video-tax-missing-date.xml",
  pdf: "zugferd-buerobedarf.pdf",
  rule: (n) => `video-rule-${n}.xml`,
};
export const RULE_ITEM = "Wartungsvertrag Rechenzentrum";
export const RULE_ACCOUNT = "4964";

export async function hiddenPage(browser, role) {
  const context = await browser.newContext({ viewport: VIEWPORT, locale: "de-DE" });
  const page = await context.newPage();
  page.setDefaultTimeout(30_000);
  await login(page, role);
  return { page, close: () => context.close() };
}

async function queueText(page) {
  await page.goto(`${BASE}/invoices?filter=all`);
  await page.waitForLoadState("load");
  await sleep(700);
  return page.locator("body").innerText();
}

async function rowFor(page, name) {
  return page.getByRole("row").filter({ has: page.getByRole("link", { name, exact: true }) });
}

/** Polls the queue until the file's row has left "in Bearbeitung". Returns its row text. */
async function waitProcessed(page, name) {
  for (let i = 0; i < 40; i++) {
    await page.goto(`${BASE}/invoices?filter=all`);
    await page.waitForLoadState("load");
    const row = await rowFor(page, name);
    if ((await row.count()) > 0) {
      const text = await row.first().innerText();
      if (/bereit|gesperrt|freigegeben|abgelehnt/.test(text)) return text;
    }
    await sleep(1500);
  }
  throw new Error(`${name} was not processed in time`);
}

async function upload(page, name, mimeType, buffer) {
  await page.goto(`${BASE}/upload`);
  await page.waitForLoadState("load");
  await page.locator("input[type=file]").setInputFiles({ name, mimeType, buffer });
  await page.getByRole("button", { name: "Hochladen", exact: true }).click();
  return waitProcessed(page, name);
}

async function fixtureXml(file, from, to, edit = (xml) => xml) {
  const xml = await readFile(path.join(FIXTURES, file), "utf-8");
  const renamed = xml.replace(`<cbc:ID>${from}</cbc:ID>`, `<cbc:ID>${to}</cbc:ID>`);
  if (renamed === xml) throw new Error(`invoice number ${from} not found in ${file}`);
  return Buffer.from(edit(renamed), "utf-8");
}

export async function invoiceLinkHref(page, name) {
  await page.goto(`${BASE}/invoices?filter=all`);
  await page.waitForLoadState("load");
  const link = page.getByRole("link", { name, exact: true }).first();
  return (await link.count()) ? link.getAttribute("href") : null;
}

/** Sends a sample mail (the demo has no mail server) unless one with that subject is there. */
export async function ensureMail(page, subject) {
  await page.goto(`${BASE}/mails`);
  await page.waitForLoadState("load");
  await sleep(600);
  const list = page.getByRole("link", { name: subject });
  if ((await list.count()) > 0) return;
  await page.locator("select[name=sample]").selectOption({ label: subject });
  await page.getByRole("button", { name: "Beispiel-Mail senden" }).click();
  for (let i = 0; i < 20; i++) {
    await sleep(1000);
    await page.reload();
    if ((await page.getByRole("link", { name: subject }).count()) > 0) return;
  }
  throw new Error(`sample mail "${subject}" did not arrive`);
}

/**
 * An XRechnung without a delivery date: a content error under §14 Abs. 4 Nr. 6 UStG. It is dated 16
 * days before the sample it copies, or the duplicate check would flag it too.
 */
export async function ensureTaxInvoice(page) {
  if (await invoiceLinkHref(page, FILES.tax)) return;
  const xml = await fixtureXml("ubl_xrechnung.xml", "2026-IT-0815", "VIDEO-TAX-2", (text) =>
    text
      .replace(/<cac:Delivery>[\s\S]*?<\/cac:Delivery>/, "")
      .replace(/(<cbc:(?:Issue|Due)Date>)([\d-]+)/g, (_, tag, day) => tag + daysBefore(day, 16)),
  );
  const row = await upload(page, FILES.tax, "application/xml", xml);
  if (!/gesperrt/.test(row)) throw new Error(`tax invoice is not blocked: ${row}`);
}

/** A ZUGFeRD PDF, so the split view has a PDF to show. */
export async function ensurePdfInvoice(page) {
  if (await invoiceLinkHref(page, FILES.pdf)) return;
  const buffer = await readFile(path.join(E2E_FIXTURES, FILES.pdf));
  await upload(page, FILES.pdf, "application/pdf", buffer);
}

const daysBefore = (day, count) => new Date(Date.parse(day) - count * 86_400_000).toISOString().slice(0, 10);

export async function approve(page, href, account) {
  await page.goto(BASE + href);
  await page.waitForLoadState("load");
  await sleep(1200);
  if (account) await page.locator("select[name=account-1]").selectOption(account);
  await page.getByRole("button", { name: "Freigeben", exact: true }).first().click();
  await page.getByText("freigegeben").first().waitFor();
}

/**
 * A copy of the Skonto sample under a new invoice number and file name; returns the file name.
 * Each copy is dated 8 days before the last one, with longer terms and so the same Skonto
 * deadline and due date: with a close date the duplicate check would flag it, and the scene needs a clean invoice.
 */
async function cloneSkonto(page) {
  const href = await invoiceLinkHref(page, "07_it_service_skonto.xml");
  const earlier = 8 * (1 + (await page.getByRole("link", { name: /^07_it_service_skonto_\d+\.xml$/ }).count()));
  if (!href) throw new Error("07_it_service_skonto.xml is not on the demo");
  await page.goto(BASE + href);
  await page.waitForLoadState("load");
  const original = await page.getByRole("link", { name: "Original herunterladen" }).getAttribute("href");
  const response = await page.request.get(BASE + original);
  const suffix = Date.now().toString().slice(-4);
  const xml = (await response.text())
    .replace(/<cbc:ID>2026-IT-0901<\/cbc:ID>/, `<cbc:ID>2026-IT-0901-${suffix}</cbc:ID>`)
    .replace(/(<cbc:IssueDate>)([\d-]+)/g, (_, tag, day) => tag + daysBefore(day, earlier))
    .replace("30 Tagen netto", `${30 + earlier} Tagen netto`)
    .replace("10 Tage 2 %", `${10 + earlier} Tage 2 %`)
    .replace("TAGE=10#", `TAGE=${10 + earlier}#`);
  const name = `07_it_service_skonto_${suffix}.xml`;
  await upload(page, name, "application/xml", Buffer.from(xml));
  return name;
}

/**
 * The invoice that waits for approval with a Skonto (the demo's seventh sample), and an approved
 * one with an open Skonto deadline, so the payments page shows a real amount at stake. A clone
 * with another invoice number stands in when the sample was approved already, so scenes can be
 * recorded again on the same day. Everything resets overnight with the demo.
 */
export async function ensureSkontoInvoice(page) {
  await page.goto(`${BASE}/payments`);
  await page.waitForLoadState("load");
  await sleep(700);
  const risk = (await page.locator("main").innerText()).match(/Skonto auf dem Spiel \(nur Euro\)\s*([\d.]+,\d\d)\s€/);
  if (!risk || risk[1] === "0,00") {
    const name = await cloneSkonto(page);
    await approve(page, await invoiceLinkHref(page, name));
    await page.goto(`${BASE}/payments`);
    await page.waitForLoadState("load");
    await sleep(700);
  }
  if ((await page.getByText("Wartet auf Freigabe").count()) === 0) await cloneSkonto(page);
}

/**
 * Four invoices of the IT supplier with one item name: the first is booked as suggested, two
 * are corrected to another account, the fourth stays ready. The supplier page then suggests a
 * rule. Skipped when a suggestion or a rule for the item exists already.
 */
export async function ensureRuleSuggestion(page) {
  const supplier = await supplierHref(page);
  await page.goto(BASE + supplier);
  await page.waitForLoadState("load");
  await sleep(900);
  if ((await page.getByRole("button", { name: "Regel übernehmen" }).count()) > 0) return;
  if ((await page.getByText(RULE_ITEM).count()) > 0) {
    // Accepted in an earlier run today: delete the rule, which brings the suggestion back.
    await page.getByRole("button", { name: "Löschen" }).first().click();
    await sleep(1500);
    await page.reload();
    await page.getByRole("button", { name: "Regel übernehmen" }).first().waitFor();
    return;
  }
  const ids = [];
  for (const n of [1, 2, 3, 4]) {
    const name = FILES.rule(n);
    let href = await invoiceLinkHref(page, name);
    if (!href) {
      const xml = await fixtureXml("ubl_xrechnung.xml", "2026-IT-0815", `VIDEO-RULE-${n}`, (text) =>
        text.replace("Notebook 14 Zoll, 32 GB RAM", RULE_ITEM),
      );
      const row = await upload(page, name, "application/xml", xml);
      if (!/bereit/.test(row)) throw new Error(`${name} is not ready: ${row}`);
      href = await invoiceLinkHref(page, name);
    }
    ids.push(href);
  }
  await approve(page, ids[0]);
  await approve(page, ids[1], RULE_ACCOUNT);
  await approve(page, ids[2], RULE_ACCOUNT);
  await page.goto(BASE + supplier);
  await page.waitForLoadState("load");
  await page.getByText(RULE_ITEM).first().waitFor();
}

export async function supplierHref(page) {
  await page.goto(`${BASE}/suppliers`);
  await page.waitForLoadState("load");
  return page.getByRole("link", { name: "Demo IT-Service GmbH" }).first().getAttribute("href");
}

/** Removes every approval rule: a rule left on the shared demo would change who may approve. */
export async function clearApprovalRules(page) {
  await page.goto(`${BASE}/approvals`);
  await page.waitForLoadState("load");
  await sleep(800);
  for (let i = 0; i < 10; i++) {
    const remove = page.getByRole("button", { name: /entfernen|löschen/i }).first();
    if ((await remove.count()) === 0) return;
    await remove.click();
    await sleep(900);
  }
}
