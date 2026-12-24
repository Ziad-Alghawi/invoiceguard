// What happens on screen in each scene. The spoken lines and their timing are in narration.json and
// the audio files; `h.cue(i)` and `h.word(w)` wait for the voice, so an action lands on its words.
// Every scene moves the whole time: the cursor travels, the camera zooms, circles draw themselves.
import * as prep from "./prep.mjs";
import { BASE, demoButton, sleep } from "./lib.mjs";

const SAMPLE_BANK_MAIL = "Rechnung 2026-IT-0816 - neue Bankverbindung";
const SAMPLE_NEWSLETTER = "Neu im Herbst: Kalender und Mailings für Ihre Kunden";
const SAMPLE_INVOICE_MAIL = "Ihre Rechnung von Muster Bürobedarf";

const RED = "#ef4444";
const AMBER = "#fbbf24";

const CARD_CSS = `
  html,body{margin:0;height:100%;overflow:hidden;background:#0b1220;color:#f8fafc;font-family:"Segoe UI",Inter,Arial,sans-serif}
  #__fx{display:none}
  .bg{position:fixed;inset:-10%;background:radial-gradient(900px 600px at 18% 22%,#173a6e 0%,transparent 62%),radial-gradient(900px 640px at 85% 88%,#34205e 0%,transparent 60%),#0b1220;animation:drift 7s ease-in-out infinite alternate}
  @keyframes drift{from{filter:hue-rotate(0deg);transform:translate(0,0) scale(1)}to{filter:hue-rotate(28deg);transform:translate(-2%,2%) scale(1.06)}}
  .lift{padding-bottom:24vh;box-sizing:border-box}
  .wrap{position:relative;height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:26px}
  .logo{width:104px;height:104px;border-radius:28px;background:linear-gradient(135deg,#3b82f6,#8b5cf6);display:flex;align-items:center;justify-content:center;box-shadow:0 18px 50px rgba(59,130,246,.45);animation:pop .8s cubic-bezier(.3,1.4,.5,1) both}
  .logo svg{width:60px;height:60px}
  h1{font-size:84px;margin:0;letter-spacing:-1.5px;font-weight:700;animation:rise .8s .25s cubic-bezier(.2,.8,.2,1) both}
  .bar{height:6px;width:0;border-radius:3px;background:linear-gradient(90deg,#60a5fa,#a78bfa);animation:grow 1s .6s cubic-bezier(.2,.8,.2,1) forwards}
  .sub{font-size:36px;color:#cbd5e1;animation:rise .8s .7s cubic-bezier(.2,.8,.2,1) both}
  .motto{font-size:70px;font-weight:700;line-height:1.2}
  .motto span{display:inline-block;animation:rise .7s cubic-bezier(.2,.8,.2,1) both}
  .motto .a{color:#60a5fa}.motto .b{color:#fbbf24;animation-delay:.9s}.motto .c{color:#34d399;animation-delay:1.8s}
  .links{display:flex;flex-direction:column;gap:14px;font-size:34px;color:#e2e8f0;animation:rise .8s 2.6s cubic-bezier(.2,.8,.2,1) both}
  .links b{color:#93c5fd;font-weight:600}
  .stats{display:flex;gap:44px;margin-top:18px}
  .stat{background:rgba(17,28,51,.85);border:1px solid #1e3a5f;border-radius:22px;padding:34px 42px;min-width:320px;opacity:0;transform:translateY(24px) scale(.94);transition:all .7s cubic-bezier(.3,1.3,.5,1)}
  .stat.on{opacity:1;transform:none}
  .stat .n{font-size:88px;font-weight:700;color:#34d399}
  .stat .l{font-size:27px;color:#cbd5e1;margin-top:6px}
  .note{font-size:24px;color:#94a3b8;opacity:0;transition:opacity .8s}.note.on{opacity:1}
  @keyframes rise{from{opacity:0;transform:translateY(26px)}to{opacity:1;transform:none}}
  @keyframes pop{from{opacity:0;transform:scale(.3) rotate(-14deg)}to{opacity:1;transform:none}}
  @keyframes grow{to{width:360px}}
`;

const SHIELD =
  '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/></svg>';

const setCard = (page, body, className = "") =>
  page.setContent(`<!doctype html><meta charset="utf-8"><style>${CARD_CSS}</style><div class="bg"></div><div class="wrap ${className}">${body}</div>`);

const titleCard = (page) =>
  setCard(
    page,
    `<div class="logo">${SHIELD}</div><h1>InvoiceGuard v2</h1><div class="bar"></div>
     <div class="sub">incoming invoices for German AP teams</div>`,
  );

const endCard = (page) =>
  setCard(
    page,
    `<div class="logo">${SHIELD}</div>
     <div class="motto"><span class="a">AI reads.</span> <span class="b">Code decides.</span><br><span class="c">A person approves.</span></div>
     <div class="links"><div>Live demo: <b>invoiceguard.ziadalghawi.com</b></div>
     <div>Code: <b>github.com/Ziad-Alghawi/invoiceguard</b></div></div>`,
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
  p1_mail: {
    session: "approver",
    url: "/mails",
    needs: ["mails"],
    act: async (h, page) => {
      const select = page.locator("select[name=sample]");
      await h.point(select, 150);
      await select.selectOption({ label: SAMPLE_BANK_MAIL });
      const before = await page.locator(MAIL_HREF).count();
      await h.zoom(page.getByRole("button", { name: "Beispiel-Mail senden" }));
      await h.word("email", { early: 0.5 });
      await h.click(page.getByRole("button", { name: "Beispiel-Mail senden" }), { settle: 200 });
      await h.hidden(async () => {
        for (let i = 0; i < 25 && (await page.locator(MAIL_HREF).count()) === before; i++) {
          await sleep(800);
          await page.reload();
          await page.waitForLoadState("load");
        }
      });
      h.zoomOut();
      const row = page.locator(MAIL_HREF).first();
      await h.icon("mail", row, { dx: -200 });
      await h.cue(1);
      await h.circle(row, { color: AMBER });
      await h.zoom(row);
      await h.pause(1800);
    },
  },

  p2_iban: {
    session: "approver",
    url: "/mails",
    needs: ["mails"],
    act: async (h, page) => {
      const sender = page.getByText(/demo-it-servlce\.example/).first();
      const banner = page.getByText("Neue Bankverbindung – Zahlung gesperrt");
      await h.word("mail", { early: 0.3 });
      await h.moveTo(640, 300);
      await h.click(page.getByRole("link", { name: SAMPLE_BANK_MAIL }).first(), { nav: true });
      await h.word("claims");
      await h.circle(page.getByText("neue Bankverbindung").first(), { color: AMBER });
      await h.cue(2, 0.3);
      const domain = await h.textBox(sender, "demo-it-servlce.example");
      await h.zoom(domain);
      await h.moveTo(domain.x + domain.width / 2, domain.y + domain.height + 6);
      await h.word("fake", { early: 0.35 });
      await h.circle(domain, { color: RED, pad: 12 });
      await h.icon("fraud", domain, { hold: 1700 });
      await h.cue(3, 0.5);
      h.zoomOut();
      await h.click(page.getByRole("link", { name: "Rechnung öffnen" }).first(), { nav: banner });
      await h.zoom(banner);
      await h.spot(banner, { hold: 3000 });
      await h.word("master", { early: 0.2 });
      await h.circle(banner, { color: RED, hold: 2000 });
      await h.word("blocks", { early: 0.3 });
      await h.arrow(banner, { side: "left", color: AMBER });
      await h.pause(1500);
      h.zoomOut();
      await h.pause(600);
    },
  },

  p3_tax: {
    session: "approver",
    url: "/invoices",
    needs: ["tax"],
    act: async (h, page) => {
      const findings = page.getByTestId("tax-findings");
      await h.moveTo(700, 380);
      await h.click(page.getByRole("link", { name: prep.FILES.tax, exact: true }), { nav: note(page, TAX_NOTE) });
      await h.click(note(page, TAX_NOTE));
      await h.zoom(findings);
      await h.word("delivery", { early: 0.2 });
      await h.circle(findings.getByText("Inhaltlicher Fehler"), { color: RED });
      await h.word("law", { early: 0.3 });
      await h.icon("tax", findings.getByText("§14 Abs. 4 Nr. 6 UStG"));
      await h.circle(findings.getByText("§14 Abs. 4 Nr. 6 UStG"), { color: AMBER });
      await h.word("VAT", { early: 0.3 });
      await h.circle(findings.getByText(/Kein Vorsteuerabzug/), { color: RED });
      await h.pause(1500);
      h.zoomOut();
    },
  },

  p4_skonto: {
    session: "approver",
    url: "/payments",
    needs: ["skonto"],
    act: async (h, page) => {
      const row = page.getByText("Wartet auf Freigabe").locator("xpath=following::tr[contains(.,'2026-IT-0901')][1]");
      const atStake = page.getByText(/^[\d.]+,\d\d\s€$/).first();
      await h.point(page.getByText("Wartet auf Freigabe"), 200);
      await h.zoom(row);
      await h.word("clean", { early: 0.2 });
      await h.circle(row, { color: "#22c55e" });
      await h.word("discount", { early: 0.3 });
      await h.icon("skonto", row.getByText(/\(2 %\)/), { dx: -60 });
      await h.circle(row.getByText(/\(2 %\)/), { color: AMBER });
      await h.word("worth", { early: 0.4 });
      await h.zoom(atStake, { z: 1.6 });
      await h.circle(atStake, { color: AMBER, width: 8, pad: 22 });
      await h.spot(atStake, { hold: 2200 });
      await h.pause(1500);
      h.zoomOut();
    },
  },

  p5_approve: {
    session: "approver",
    url: "/payments",
    needs: ["skonto"],
    act: async (h, page) => {
      const account = page.locator("select[name=account-1]");
      await h.click(page.getByText("Wartet auf Freigabe").locator("xpath=following::a[starts-with(@href,'/invoices/')][1]"), { nav: account });
      await h.zoom(account);
      await h.word("account", { early: 0.2 });
      await h.circle(account, { color: AMBER });
      const approve = page.getByRole("button", { name: "Freigeben", exact: true }).first();
      await h.word("approves", { early: 0.9 });
      await h.zoom(approve);
      const where = await h.box(approve);
      await h.click(approve, { settle: 700 });
      await h.icon("approved", where, { dx: 100 });
      await h.cue(1);
      const history = page.getByText("Verlauf", { exact: true }).first();
      await h.zoom(history);
      await h.word("logged", { early: 0.3 });
      await h.circle(history, { color: "#22c55e" });
      await h.pause(1500);
      h.zoomOut();
    },
  },

  p6_numbers: {
    session: null,
    act: async (h, page) => {
      await setCard(
        page,
        `<h1 style="font-size:64px">Measured, not claimed</h1>
         <div class="stats">
           <div class="stat" id="s1"><div class="n">0 / 54</div><div class="l">injection attacks succeeded</div></div>
           <div class="stat" id="s2"><div class="n">19 / 19</div><div class="l">tax faults found</div></div>
           <div class="stat" id="s3"><div class="n">25 / 25</div><div class="l">fraud cases caught</div></div>
         </div>
         <div class="note" id="note">Recorded eval sets, docs/results.md in the repository</div>`,
        "lift",
      );
      const on = (id) => page.evaluate((x) => document.getElementById(x).classList.add("on"), id);
      await h.cue(1);
      await on("s1");
      pushIn(h, 5000);
      await h.cue(2);
      await on("s2");
      await h.cue(3);
      await on("s3");
      await h.pause(1500);
      await on("note");
      await h.pause(1000);
    },
  },

  p7_end: {
    session: null,
    act: async (h, page) => {
      await endCard(page);
      pushIn(h, 4200);
      await h.pause(2500);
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
      await h.icon("fraud", domain);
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
