// What happens on screen in each scene. The spoken lines and their timing are in narration.json and
// the audio files; `h.cue(i)` and `h.word(w)` wait for the voice, so an action lands on its words.
// Every scene moves the whole time: the cursor travels, the camera zooms, circles draw themselves.
import * as prep from "./prep.mjs";
import { COLORS } from "./colors.mjs";
import { BASE, demoButton, sleep } from "./lib.mjs";

const SAMPLE_BANK_MAIL = "Rechnung 2026-IT-0816 - neue Bankverbindung";
const SAMPLE_NEWSLETTER = "Neu im Herbst: Kalender und Mailings für Ihre Kunden";
const SAMPLE_INVOICE_MAIL = "Ihre Rechnung von Muster Bürobedarf";

const { amber } = COLORS;
/** Only the tour still uses these two; it predates the Petrol look. */
const RED = "#ef4444";
const AMBER = "#fbbf24";

const CARD_CSS = `
  html,body{margin:0;height:100%;overflow:hidden;background:${COLORS.paper};color:${COLORS.ink};font-family:"Segoe UI",Inter,Arial,sans-serif}
  #__fx{display:none}
  .lift{padding-bottom:24vh;box-sizing:border-box}
  .wrap{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:30px}
  .logo{width:132px;height:132px;animation:rise .7s cubic-bezier(.2,.8,.2,1) both}
  h1{font-size:128px;line-height:1.1;margin:0;letter-spacing:-3px;font-weight:600;animation:rise .7s .15s cubic-bezier(.2,.8,.2,1) both}
  .sub{font-size:56px;color:${COLORS.petrol};animation:rise .7s .4s cubic-bezier(.2,.8,.2,1) both}
  .mark{box-shadow:inset 0 -.42em ${COLORS.marker}}
  .motto{font-size:78px;font-weight:600;line-height:1.3;letter-spacing:-1px}
  .motto span{display:inline-block;animation:rise .7s cubic-bezier(.2,.8,.2,1) both}
  .motto .b{animation-delay:.9s}.motto .c{animation-delay:1.8s}
  .links{display:flex;flex-direction:column;gap:14px;font-size:34px;animation:rise .7s 2.4s cubic-bezier(.2,.8,.2,1) both}
  .links b{color:${COLORS.petrol};font-weight:600}
  .stats{display:flex;gap:40px;margin-top:18px}
  .stat{background:#fff;border:2px solid #0F4A5833;border-radius:24px;padding:34px 40px;min-width:340px;opacity:0;transform:translateY(24px);transition:all .6s cubic-bezier(.2,.8,.2,1)}
  .stat.on{opacity:1;transform:none}
  .stat .n{font-size:92px;font-weight:600;color:${COLORS.petrol}}
  .stat .l{font-size:28px;margin-top:6px}
  .note{font-size:25px;opacity:0;transition:opacity .8s}.note.on{opacity:1}
  @keyframes rise{from{opacity:0;transform:translateY(26px)}to{opacity:1;transform:none}}
`;

/** The app's mark (apps/web/src/components/logo.tsx). */
const LOGO = `<svg class="logo" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="${COLORS.petrol}"/><path d="M10 7.5h8.5L23 12v12.5H10z" fill="none" stroke="#DFEDEF" stroke-width="1.75" stroke-linejoin="round"/><path d="m13 17.5 2.5 2.5 4.5-5" fill="none" stroke="#F4DCC0" stroke-width="2.25" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

const setCard = (page, body, className = "") =>
  page.setContent(`<!doctype html><meta charset="utf-8"><style>${CARD_CSS}</style><div class="wrap ${className}">${body}</div>`);

const titleCard = (page) =>
  setCard(
    page,
    `${LOGO}<h1>InvoiceGuard</h1>
     <div class="sub">Ein zweiter Blick auf <span class="mark">jede Rechnung.</span></div>`,
  );

const endCard = (page) =>
  setCard(
    page,
    `${LOGO}
     <div class="motto"><span class="a">AI reads.</span> <span class="b">Code decides.</span><br><span class="c mark">A person approves.</span></div>
     <div class="links"><div>Live demo: <b>invoiceguard.ziadalghawi.com</b></div>
     <div>Code: <b>github.com/Ziad-Alghawi/invoiceguard</b></div></div>`,
    "lift",
  );

const MAIL_HREF = "a[href^='/mails/']";
/** An invoice page's note, by its sentence; a click opens its details. */
const note = (page, sentence) => page.getByRole("complementary").getByRole("button", { name: sentence });
const TAX_NOTE = "Eine Pflichtangabe fehlt";
/** The heading of the closed card with the extracted fields; a click opens it. */
const fieldsCard = (page) => page.getByRole("heading", { name: "Ausgelesene Felder" });
const pushIn = (h, ms) => h.cameraGo({ z: 1.08, cx: 0.5, cy: 0.5 }, ms);

export const SCENES = {
  title: {
    silent: 3.4,
    session: null,
    act: async (h, page) => {
      await titleCard(page);
      pushIn(h, 3200);
      await h.pause(3200);
    },
  },

  // ---------------------------------------------------------------- pitch
  p1_home: {
    session: null,
    url: "/",
    act: async (h, page) => {
      const card = page.getByText("Alles stimmt. Bereit zur Freigabe.").first();
      await h.zoom(card, { z: 1.35 });
      await h.moveTo(1130, 425, 800);
      await h.moveTo(1130, 575, 1100);
      h.zoomOut(600);
      await h.pause(620);
      await h.click(demoButton(page.getByRole("main"), "reviewer").first(), {
        nav: page.getByRole("heading", { name: "Ihre Rechnungen" }),
      });
      await h.moveTo(700, 470, 900);
      await h.pause(700);
    },
  },

  p2_mail: {
    session: "approver",
    url: "/mails",
    act: async (h, page) => {
      const select = page.locator("select[name=sample]");
      const send = page.getByRole("button", { name: "Beispiel-Mail senden" });
      const before = await page.locator(MAIL_HREF).count();
      await h.zoom(send, { z: 1.35 });
      await h.point(select, 50);
      await select.selectOption({ label: SAMPLE_BANK_MAIL });
      await h.click(send, { settle: 150 });
      await h.hidden(async () => {
        for (let i = 0; i < 25 && (await page.locator(MAIL_HREF).count()) === before; i++) {
          await sleep(800);
          await page.reload();
          await page.waitForLoadState("load");
        }
      });
      const mail = page.locator(MAIL_HREF).first();
      await h.icon("mail", mail, { dx: 330, dy: 80, hold: 1300 });
      await h.word("bank", { early: 0.3 });
      await h.circle(await h.textBox(mail, "neue Bankverbindung"), { color: amber, pad: 8 });
      await h.pause(1500);
    },
  },

  p3_iban: {
    session: "approver",
    url: "/mails",
    needs: ["bankMail"],
    before: async (page) => {
      await page.getByRole("link", { name: SAMPLE_BANK_MAIL }).first().click();
      await page.getByRole("link", { name: "Rechnung öffnen" }).first().waitFor();
    },
    act: async (h, page) => {
      const sender = page.getByText(/demo-it-servlce\.example/).first();
      const bankNote = note(page, "Neues Bankkonto, bitte bestätigen");
      const iban = page.frameLocator("iframe").getByText("DE58876543210000000099").first();
      const domain = await h.textBox(sender, "demo-it-servlce");
      // From the start of the line, so the camera can go close without cutting the subject above it.
      const line = { ...domain, x: 432, width: 690 };
      h.zoom(line, { z: 2.1, ms: 600 });
      await h.moveTo(domain.x + domain.width / 2, domain.y + domain.height + 40, 500);
      await h.word("domain", { early: 0.1 });
      await h.circle(domain, { color: amber, pad: 6, hold: 1100 });
      await h.word("off");
      h.zoomOut(600);
      await h.click(page.getByRole("link", { name: "Rechnung öffnen" }).first(), { nav: bankNote });
      await h.click(bankNote, { nav: iban });
      await h.zoom(iban, { z: 1.4, ms: 600 });
      await h.circle(iban, { pad: 14, hold: 1500 });
      await h.word("payment", { early: 0.4 });
      const waits = await h.textBox(page.getByText("Neue Bankverbindung – Zahlung gesperrt"));
      await h.zoom(waits, { z: 1.4 });
      await h.circle(waits, { color: amber, pad: 7, hold: 2200 });
      await h.icon("blocked", waits, { dx: 240, dy: 70, hold: 2000 });
      await h.pause(2300);
    },
  },

  p4_tax: {
    session: "approver",
    url: "/invoices",
    needs: ["tax"],
    act: async (h, page) => {
      const findings = page.getByTestId("tax-findings");
      const law = findings.getByText("§14 Abs. 4 Nr. 6 UStG");
      await h.click(page.getByRole("link", { name: prep.FILES.tax, exact: true }), { nav: note(page, TAX_NOTE) });
      await h.click(note(page, TAX_NOTE), { settle: 200 });
      await h.zoom(findings);
      await h.word("law", { early: 0.3 });
      await h.icon("tax", law, { dx: 150, dy: 20 });
      await h.circle(law, { pad: 6 });
      await h.word("VAT", { early: 0.3 });
      await h.circle(await h.textBox(findings, "Kein Vorsteuerabzug"), { color: amber, pad: 6 });
      await h.pause(1600);
    },
  },

  p5_skonto: {
    session: "approver",
    url: "/payments",
    needs: ["skonto"],
    act: async (h, page) => {
      const waiting = page.getByText("Wartet auf Freigabe");
      const row = waiting.locator("xpath=following::tr[contains(.,'2026-IT-0901')][1]");
      const discount = row.getByText(/\(2 %\)/);
      const atStake = page.getByText(/^[\d.]+,\d\d\s€$/).first();
      await h.zoom(row, { z: 1.4 });
      await h.point(waiting, 100);
      await h.word("two", { early: 0.3 });
      await h.circle(await h.textBox(discount), { pad: 8 });
      await h.icon("skonto", discount, { dx: -40, dy: 10 });
      await h.word("payments", { early: 0.3 });
      await h.zoom(atStake, { z: 1.5 });
      await h.word("worth", { early: 0.5 });
      await h.circle(await h.textBox(atStake), { pad: 8 });
      await h.pause(1500);
    },
  },

  p6_approve: {
    session: "approver",
    url: "/payments",
    needs: ["skonto"],
    before: async (page) => {
      await page.getByText("Wartet auf Freigabe").locator("xpath=following::a[starts-with(@href,'/invoices/')][1]").click();
      await page.getByRole("button", { name: "Freigeben", exact: true }).first().waitFor();
    },
    act: async (h, page) => {
      const fine = page.getByText("Alles stimmt. Bereit zur Freigabe.");
      const approve = page.getByRole("button", { name: "Freigeben", exact: true }).first();
      const history = page.getByRole("heading", { name: "Verlauf" });
      await h.zoom(fine, { z: 1.3, ms: 600 });
      await h.moveTo(1240, 235, 600);
      const where = await h.box(approve);
      await h.click(approve, { settle: 500 });
      await h.icon("approved", where, { dx: 150, dy: 40 });
      const heading = await h.box(history);
      // The entries open below the heading: aim there, so the subtitles stay off them.
      h.zoom({ ...heading, y: heading.y + 170 }, { z: 1.4 });
      await h.click(history, { settle: 300 });
      const entry = page.getByRole("listitem").filter({ hasText: "bereit → freigegeben" }).last();
      await h.word("logged", { early: 0.4 });
      await h.circle(entry, { pad: 6 });
      await h.pause(1500);
    },
  },

  p7_numbers: {
    session: null,
    act: async (h, page) => {
      await setCard(
        page,
        `<h1 style="font-size:72px;letter-spacing:-1px">Measured, not claimed</h1>
         <div class="stats">
           <div class="stat" id="s1"><div class="n">0 / 54</div><div class="l">prompt injections got through</div></div>
           <div class="stat" id="s2"><div class="n">19 / 19</div><div class="l">tax cases found</div></div>
           <div class="stat" id="s3"><div class="n">25 / 25</div><div class="l">fraud cases found</div></div>
         </div>
         <div class="note" id="note">Recorded test sets, docs/results.md in the repository</div>`,
        "lift",
      );
      const on = (id) => page.evaluate((x) => document.getElementById(x).classList.add("on"), id);
      await h.cue(1);
      await on("s1");
      pushIn(h, 6000);
      await h.word("nineteen", { early: 0.2 });
      await on("s2");
      await h.word("fraud", { early: 0.9 });
      await on("s3");
      await h.pause(900);
      await on("note");
      await h.pause(900);
    },
  },

  p8_end: {
    session: null,
    act: async (h, page) => {
      await endCard(page);
      pushIn(h, 4200);
      await h.pause(4300);
    },
  },

  // ----------------------------------------------------------------- tour
  t01_intro: {
    session: null,
    url: "/login",
    act: async (h, page) => {
      await h.click(demoButton(page, "reviewer"), {
        nav: page.getByRole("heading", { name: "Ihre Rechnungen" }),
      });
      await h.cue(1);
      const blocked = page.getByRole("row").filter({ hasText: "03_logistik_over_po.xml" });
      const ready = page.getByRole("row").filter({ hasText: "04_buerobedarf_cii.xml" });
      await h.zoom(blocked);
      await h.circle(blocked, { color: RED });
      await h.pause(900);
      await h.zoom(ready);
      await h.circle(ready, { color: "#22c55e" });
      await h.pause(1400);
      h.zoomOut();
    },
  },

  t02_mail: {
    session: "approver",
    url: "/mails",
    needs: ["mails"],
    act: async (h, page) => {
      const newsletter = page.getByRole("row").filter({ hasText: SAMPLE_NEWSLETTER }).first();
      const invoice = page.getByRole("row").filter({ hasText: SAMPLE_INVOICE_MAIL }).first();
      await h.zoom(page.getByRole("row").filter({ hasText: SAMPLE_INVOICE_MAIL }).first(), { z: 1.3 });
      await h.word("email", { early: 0.4 });
      await h.icon("mail", invoice, { dx: -260 });
      await h.word("invoices", { early: 0.2 });
      await h.circle(invoice, { color: "#22c55e" });
      await h.word("newsletters", { early: 0.3 });
      await h.moveTo(900, 200);
      await h.circle(newsletter, { color: RED });
      await h.pause(1600);
      h.zoomOut();
    },
  },

  t03_sender: {
    session: "approver",
    url: "/mails",
    needs: ["mails"],
    act: async (h, page) => {
      const sender = page.getByText(/demo-it-servlce\.example/).first();
      await h.click(page.getByRole("link", { name: SAMPLE_BANK_MAIL }).first(), { nav: sender });
      const domain = await h.textBox(sender, "demo-it-servlce.example");
      await h.zoom(domain);
      await h.word("swaps", { early: 0.3 });
      await h.circle(domain, { color: RED, pad: 12 });
      await h.cue(2, 0.4);
      h.zoomOut();
      await h.click(page.getByRole("link", { name: "Lieferanten" }), { nav: true });
      const field = page.getByLabel("E-Mail-Domains (durch Komma getrennt)");
      await h.click(page.getByRole("link", { name: "Demo IT-Service GmbH" }), { nav: field });
      await h.zoom(field);
      await h.circle(field, { color: "#22c55e" });
      await h.pause(1500);
      h.zoomOut();
    },
  },

  t04_pdf: {
    session: "approver",
    url: "/invoices",
    needs: ["pdf"],
    act: async (h, page) => {
      const number = page.getByRole("button", { name: "Rechnungsnummer im Dokument zeigen" });
      await h.click(page.getByRole("link", { name: prep.FILES.pdf, exact: true }), { nav: fieldsCard(page) });
      await h.hidden(() => sleep(1500));
      await h.click(fieldsCard(page));
      await h.zoom(number, { z: 1.2 });
      await h.cue(1);
      await h.click(number, { settle: 1100 });
      await h.icon("ai", number, { dx: -120 });
      await h.click(page.getByRole("button", { name: "Bruttosumme im Dokument zeigen" }), { settle: 1100 });
      await h.click(page.getByRole("button", { name: "IBAN des Zahlungsempfängers im Dokument zeigen" }), { settle: 1500 });
      h.zoomOut();
    },
  },

  t05_xrechnung: {
    session: "approver",
    url: "/invoices",
    act: async (h, page) => {
      const gross = page.getByRole("button", { name: "Bruttosumme im Dokument zeigen" });
      await h.click(page.getByRole("link", { name: "04_buerobedarf_cii.xml", exact: true }), { nav: fieldsCard(page) });
      await h.hidden(() => sleep(1200));
      await h.click(fieldsCard(page));
      await h.zoom(gross, { z: 1.2 });
      await h.cue(1);
      await h.click(gross, { settle: 1200 });
      await h.click(page.getByRole("button", { name: "Verkäufer im Dokument zeigen" }), { settle: 1600 });
      h.zoomOut();
    },
  },

  t06_tax: {
    session: "approver",
    url: "/invoices",
    needs: ["tax"],
    act: async (h, page) => {
      const findings = page.getByTestId("tax-findings");
      await h.click(page.getByRole("link", { name: prep.FILES.tax, exact: true }), { nav: note(page, TAX_NOTE) });
      await h.click(note(page, TAX_NOTE));
      await h.zoom(findings);
      await h.circle(findings, { color: AMBER });
      await h.word("law", { early: 0.3 });
      await h.icon("tax", findings.getByText("§14 Abs. 4 Nr. 6 UStG"));
      await h.circle(findings.getByText("§14 Abs. 4 Nr. 6 UStG"), { color: AMBER });
      await h.word("VAT", { early: 0.3 });
      await h.circle(findings.getByText(/Kein Vorsteuerabzug/), { color: RED });
      await h.pause(1500);
      h.zoomOut();
    },
  },

  t07_po: {
    session: "approver",
    url: "/invoices",
    act: async (h, page) => {
      const table = page.getByRole("table", { name: "Positionen gegen die Bestellung" });
      await h.click(page.getByRole("link", { name: "03_logistik_over_po.xml", exact: true }), { nav: note(page, "Weicht von der Bestellung ab") });
      await h.click(note(page, "Weicht von der Bestellung ab"));
      await h.zoom(table);
      await h.word("price", { early: 0.2 });
      await h.circle(table.getByText("Preisabweichung"), { color: RED });
      await h.word("blocked", { early: 0.3 });
      await h.icon("blocked", table.getByText("Preisabweichung"), { dx: -60 });
      await h.pause(1700);
      h.zoomOut();
    },
  },

  t08_rules: {
    session: "approver",
    url: "/suppliers",
    needs: ["rules"],
    act: async (h, page) => {
      const suggestions = page.getByRole("list", { name: "Regelvorschläge" });
      await h.click(page.getByRole("link", { name: "Demo IT-Service GmbH" }), { nav: suggestions });
      await h.zoom(suggestions);
      await h.word("suggests", { early: 0.3 });
      await h.icon("ai", suggestions, { dx: -200 });
      await h.cue(1);
      const accept = page.getByRole("button", { name: "Regel übernehmen" });
      if ((await accept.count()) > 0) await h.click(accept.first(), { settle: 1200 });
      const rules = page.getByRole("list", { name: "Regeln", exact: true });
      await h.zoom(rules);
      await h.circle(rules, { color: "#22c55e" });
      await h.cue(2, 0.6);
      h.zoomOut();
      await h.hidden(async () => {
        await page.goto(`${BASE}/invoices`);
        await page.waitForLoadState("load");
      });
      const applied = page.getByText(/angewendete Regel/).first();
      await h.click(page.getByRole("link", { name: prep.FILES.rule(4), exact: true }), { nav: applied });
      await h.zoom(applied);
      await h.circle(applied, { color: "#22c55e" });
      await h.pause(1500);
      h.zoomOut();
    },
  },

  t09_approval: {
    session: "approver",
    url: "/approvals",
    cleanup: "rules",
    relogin: true,
    act: async (h, page) => {
      const form = page.getByRole("form", { name: "Regel hinzufügen" });
      await h.zoom(form, { z: 1.3 });
      await h.type(form.getByLabel("Kostenstelle (leer: alle)"), "IT", 60);
      await h.type(form.getByLabel("Bruttobetrag über (EUR)"), "1000", 60);
      await h.click(form.getByRole("button", { name: "Regel hinzufügen" }), { settle: 900 });
      await h.cue(1);
      const deputies = page.getByRole("heading", { name: "Vertretungen" });
      await h.zoom(deputies);
      await h.circle(deputies, { color: AMBER });
      await h.cue(2, 0.5);
      h.zoomOut();
      await h.click(page.getByRole("button", { name: "Abmelden" }), { nav: page.getByLabel("E-Mail") });
      await h.click(demoButton(page, "reviewer"), {
        nav: page.getByRole("heading", { name: "Ihre Rechnungen" }),
      });
      const next = page.getByText(/Als Nächstes gibt frei/);
      await h.click(page.getByRole("link", { name: "09_it_service_support_september.xml", exact: true }), { nav: next });
      await h.zoom(next);
      await h.circle(next, { color: RED });
      await h.icon("blocked", next);
      await h.pause(1500);
      h.zoomOut();
    },
  },

  t10_pay: {
    session: "approver",
    url: "/payments",
    needs: ["skonto"],
    act: async (h, page) => {
      const risk = page.getByText("Skonto auf dem Spiel (nur Euro)");
      await h.zoom(risk, { z: 1.4 });
      await h.circle(risk, { color: AMBER });
      await h.cue(1, 0.3);
      const csv = page.getByRole("button", { name: "Zahlungsvorschlag erstellen (CSV)" });
      await h.zoom(csv, { z: 1.3 });
      const where = await h.box(csv);
      await h.click(csv, { settle: 900 });
      await h.icon("skonto", where, { dx: 160 });
      await h.cue(2);
      await h.pause(1800);
      h.zoomOut();
    },
  },

  t11_jobs: {
    session: "approver",
    url: "/invoices",
    act: async (h, page) => {
      const none = page.getByText("Keine fehlgeschlagenen Jobs.");
      await h.click(page.getByRole("link", { name: "Jobs" }), { nav: none });
      await h.zoom(none, { z: 1.4 });
      await h.cue(1);
      await h.circle(none, { color: "#22c55e" });
      await h.pause(1800);
      h.zoomOut();
    },
  },

  t12_security: {
    session: "approver",
    url: "/invoices",
    act: async (h, page) => {
      const event = page.getByText("Verdacht auf Prompt-Injection").first();
      await h.click(page.getByRole("link", { name: "Sicherheitsereignisse" }), { nav: event });
      await h.zoom(event);
      await h.circle(event, { color: RED });
      await h.cue(1, 0.3);
      const open = page.getByRole("link", { name: "Rechnung öffnen" }).first();
      const state = page.getByText(/Not investigated/);
      await h.click(open, { nav: state });
      await h.zoom(state);
      await h.word("blocked", { early: 0.3 });
      await h.circle(state, { color: RED });
      await h.icon("blocked", state);
      await h.pause(1500);
      h.zoomOut();
    },
  },

  t13_dark: {
    session: "approver",
    url: "/invoices",
    act: async (h, page) => {
      await h.word("English", { early: 0.5 });
      await h.click(page.getByRole("button", { name: "English", exact: true }), { settle: 900 });
      await h.word("keyboard", { early: 0.5 });
      await page.keyboard.press("?");
      await h.pause(1400);
      await page.keyboard.press("Escape");
      await h.word("dark", { early: 0.5 });
      const theme = page.getByRole("button", { name: "Dark", exact: true });
      await h.zoom(theme, { z: 1.8 });
      await h.spot(theme, { hold: 2600, pad: 10 });
      await h.circle(theme, { color: "#facc15", width: 9, pad: 20, hold: 2400 });
      await h.pause(1500);
      h.zoomOut();
    },
  },

  t14_end: {
    session: null,
    act: async (h, page) => {
      await endCard(page);
      pushIn(h, 4200);
      await h.pause(2500);
    },
  },
};

export const PREP = {
  bankMail: (page) => prep.ensureMail(page, SAMPLE_BANK_MAIL),
  mails: async (page) => {
    await prep.ensureMail(page, SAMPLE_BANK_MAIL);
    await prep.ensureMail(page, SAMPLE_INVOICE_MAIL);
    await prep.ensureMail(page, SAMPLE_NEWSLETTER);
  },
  skonto: prep.ensureSkontoInvoice,
  pdf: prep.ensurePdfInvoice,
  rules: prep.ensureRuleSuggestion,
  tax: prep.ensureTaxInvoice,
};

export const CLEANUP = { rules: prep.clearApprovalRules };
export { BASE };
