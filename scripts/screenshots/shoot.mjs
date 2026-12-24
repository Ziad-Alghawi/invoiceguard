// README screenshots (`make screenshots`), from the local stack right after `make demo-reset`: the
// same nine made-up invoices as the public demo. The pages come first in their fresh state; the
// supplier rule and the ZUGFeRD PDF, which the reset does not load, are added after that.
import { mkdir, stat } from "node:fs/promises";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const require = createRequire(path.join(ROOT, "apps", "web", "package.json"));
const { chromium } = require("@playwright/test");

const BASE = process.env.SCREENSHOTS_BASE_URL ?? "http://localhost:3000";
const OUT = path.join(ROOT, "docs", "images");
const PDF = path.join(ROOT, "apps", "web", "e2e", "fixtures", "zugferd-buerobedarf.pdf");
const SAMPLES = 9;
const RULE_INVOICES = ["08_it_service_support_august.xml", "09_it_service_support_september.xml"];
const RULE_ACCOUNT = "4964";
// The rest of a page's margin above what a shot scrolls to.
const SCROLL_MARGIN = 24;
const SETTLE_MS = 800;

/** A signed-in German page in the light theme; fails the run on any browser error. */
async function open(browser, button) {
  const context = await browser.newContext({
    baseURL: BASE,
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 2,
    locale: "de-DE",
    colorScheme: "light",
    reducedMotion: "reduce",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15_000);
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await page.goto("/");
  if (button) {
    await page.getByRole("main").getByRole("button", { name: button, exact: true }).first().click();
    await page.getByRole("heading", { name: "Ihre Rechnungen" }).waitFor();
  }
  return page;
}

async function shoot(page, name) {
  await page.mouse.move(0, 0);
  await page.waitForLoadState("networkidle");
  // Two frames, so a sticky sidebar is painted where the last scroll put it.
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  });
  const file = path.join(OUT, name);
  await page.screenshot({ path: file, animations: "disabled" });
  console.log(`${name}  ${Math.round((await stat(file)).size / 1024)} KB`);
}

async function openInvoice(page, file) {
  await page.goto("/invoices?filter=all");
  await page.getByRole("link", { name: file, exact: true }).click();
  await page.getByRole("region", { name: "Dokument" }).waitFor();
}

/** Opens a note by its sentence, which also marks its field, and goes back to the page's top. */
async function openNote(page, sentence, mark) {
  const note = page.getByRole("complementary").getByRole("button", { name: sentence });
  await note.click();
  await mark.waitFor();
  // The page scrolls to the mark; let that end before scrolling back.
  await page.waitForTimeout(SETTLE_MS);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
}

/** The mark on the KoSIT view of an XML invoice. */
const xmlMark = (page) => page.frameLocator("iframe").locator("#highlight");

async function scrollTo(locator) {
  await locator.evaluate(
    (element, margin) => window.scrollBy(0, element.getBoundingClientRect().top - margin),
    SCROLL_MARGIN,
  );
}

/** Books the two older support invoices on another account and accepts the rule learned from it. */
async function learnRule(page) {
  for (const file of RULE_INVOICES) {
    await openInvoice(page, file);
    const form = page.getByRole("form", { name: "Freigeben" });
    await form.getByRole("combobox").first().selectOption(RULE_ACCOUNT);
    await form.getByRole("button", { name: "Freigeben" }).click();
    await form.waitFor({ state: "detached" });
  }
  await page.goto("/suppliers");
  await page.getByRole("link", { name: "Demo IT-Service GmbH" }).click();
  await page.getByRole("button", { name: "Regel übernehmen" }).click();
  await page.getByRole("list", { name: "Regeln", exact: true }).waitFor();
}

const errors = [];
await mkdir(OUT, { recursive: true });
const browser = await chromium.launch();
try {
  await shoot(await open(browser), "home.png");

  const reviewer = await open(browser, "Demo öffnen");
  await reviewer.goto("/invoices?filter=all");
  await reviewer.getByRole("navigation", { name: "Seiten" }).waitFor();
  const loaded = await reviewer.getByRole("link", { name: /\.(xml|pdf)$/ }).count();
  if (loaded !== SAMPLES) {
    throw new Error(`${loaded} invoices instead of ${SAMPLES}: run \`make demo-reset\` first`);
  }
  await reviewer.goto("/invoices");
  await shoot(reviewer, "queue.png");

  await openInvoice(reviewer, "02_it_service_changed_iban.xml");
  await openNote(reviewer, "Neues Bankkonto, bitte bestätigen", xmlMark(reviewer));
  await shoot(reviewer, "blocked-iban.png");

  await openInvoice(reviewer, "03_logistik_over_po.xml");
  await openNote(reviewer, "Weicht von der Bestellung ab", xmlMark(reviewer));
  await shoot(reviewer, "po-match.png");

  await reviewer.goto("/payments");
  await shoot(reviewer, "skonto.png");

  const approver = await open(browser, "Als Freigeber");
  await learnRule(approver);
  await scrollTo(approver.getByRole("heading", { name: "Kontierungsregeln" }));
  await shoot(approver, "supplier-rules.png");

  await reviewer.goto("/upload");
  await reviewer.locator("input[type=file]").setInputFiles(PDF);
  await reviewer.getByRole("button", { name: "Hochladen", exact: true }).click();
  await reviewer.getByRole("link", { name: "Rechnung öffnen" }).click();
  await reviewer.getByRole("img", { name: "Seite 1 von 1" }).waitFor();
  await reviewer.getByText(/Prüfung(en)? bestanden/).click();
  const pdfMark = reviewer.getByTestId("pdf-highlight").first();
  await openNote(reviewer, "Zahlung an das bekannte Bankkonto", pdfMark);
  await shoot(reviewer, "split-view.png");
} finally {
  await browser.close();
}
if (errors.length > 0) {
  throw new Error(`browser errors:\n${errors.join("\n")}`);
}
