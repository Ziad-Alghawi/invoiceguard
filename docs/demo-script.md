# Demo videos

Screen recordings of the public demo (https://invoiceguard.ziadalghawi.com) in the German UI, with an English
voice-over (edge-tts, `en-US-AndrewNeural`, rate +8 %) and word-by-word English subtitles:

- **Pitch**, about 52 s: one story in the Petrol look (ADR-043), light theme. A plain `.srt` goes with it for YouTube.
- **Tour**, about 2 min 10 s: every main v2 feature. **v2, not re-recorded for the new design**: its scenes are kept
  but out of date, and `make video` does not run them unless asked.

Nothing needs a model key; model spend is $0. The recorder only uses the one-click demo login (ADR-042).

## Make the videos

```
make video                           # voice, recording, camera, subtitles, joining: the pitch
make video VIDEOS=pitch,tour         # both videos (default: VIDEOS=pitch)
make video SCENES=p4_tax,p5_skonto   # record these scenes again, then join the video again
make video-clip CLIP=p3_iban         # one scene as a preview: videos/clip-p3_iban.mp4
```

Needs `ffmpeg`, `node` (the repo's Playwright in `apps/web`) and Python 3. The first run creates `videos/.venv` and
installs `edge-tts` (pinned in `scripts/video/requirements.txt`, a local tool, not a dependency of the product).
Icons come from Lucide (ISC licence), which the web app already installs.

Output in `videos/` (ignored by git): `pitch.mp4`, `pitch.srt` and `pitch-thumb.jpg` (1280 × 720, the title card, for
YouTube); the same three for `tour`. Each scene is its own set of
frames in `videos/build/raw/` and its own audio file in `videos/build/audio/`. A scene that fails is named at the end
of the run, with the line of `scenes.mjs` that stopped; redo it with `SCENES=`.

| Step | File | What it does |
| --- | --- | --- |
| Lines | `scripts/video/narration.json` | The spoken lines per scene, the voice and the rate |
| Voice | `scripts/video/tts.py` | Every sentence on its own, 0.3 s apart; one mp3 per scene and the time of every word (cues and subtitles) |
| Recording | `scripts/video/record.mjs`, `scenes.mjs`, `lib.mjs`, `overlay.mjs`, `icons.mjs`, `colors.mjs` | A 1600 × 900 browser captured as lossless PNG frames at 2x (about 40 per second); slow eased mouse; the camera track; one set of frames per scene |
| Demo set-up | `scripts/video/prep.mjs` | Hidden, only when something is missing (see below) |
| Joining | `scripts/video/assemble.py`, `measure.mjs` | Camera zoom and pan cropped from the big frames and scaled down with lanczos, karaoke subtitles, 30 fps, soft fades through paper, loudness, `.srt`, thumbnail |

What the recording does on screen:

- **Colours:** the app's own, light theme: Petrol `#0F4A58`, paper `#F6F4EE`, ink `#14211C`, marker yellow `#F3E07A` for
  circles, amber `#C27A12` for "needs a look". No red and no gradients in anything drawn on top.
- **Cursor:** a large dark arrow with a yellow halo and a short trail; a ripple on every click; short pause before each
  click.
- **Camera:** eases in about 1.5x in 0.8 s on the area the voice talks about and follows the cursor to the next area.
  The window is widened when it would cut a heading in half.
- **Effects:** circles that draw themselves and one calm icon per scene at most (Lucide: an envelope flying in for mail,
  lock where the payment waits, § for tax, coins with "-2 %" for Skonto, a check for approved).
- **Page loads are cut out:** the frames of a page loading are dropped, so the video never shows one.
- **Subtitles:** one line of about seven words in a rounded Petrol box (about 90 % opaque), 15 % above the bottom. White
  text, the current word is bold, upcoming words are hidden.
- **Sound:** AAC 192k, two-pass loudness normalisation to -16 LUFS (measured: pitch -15.9). No music.
- **Picture:** H.264 (libx264, preset slow, crf 14, tune animation), 1920 × 1080, 30 fps. The capture cannot hold a
  clean 60 fps at this size.

## What the recorder changes on the demo

All of it is removed by the nightly reset (03:00 Europe/Berlin). Record after the reset for the cleanest queue.

- Sends sample mails (the demo has no mail server) and adds uploads: a ZUGFeRD PDF (`apps/web/e2e/fixtures`), an
  XRechnung without a delivery date, four invoices of one supplier for the rule demo, and clones of the Skonto sample.
- Keeps one approved Skonto invoice with an open deadline, so the payments page shows a real amount at stake, and one
  Skonto invoice waiting for approval.
- Approves the waiting Skonto invoice on camera (pitch), plus the prepared invoices for the rule demo.
- Adds one approval rule on camera (tour) and removes it again in every case, so visitors are not blocked.
- Creates one payment proposal (CSV).

## Pitch (about 52 s)

| Scene | Page | On screen | Spoken line |
| --- | --- | --- | --- |
| Title | Card | Logo, "InvoiceGuard", "Ein zweiter Blick auf jede Rechnung." | none |
| `p1_home` | Landing page, inbox | A slow look at the invoice card with its notes, **Demo öffnen**, the inbox "Ihre Rechnungen" | "InvoiceGuard is a second pair of eyes for every incoming invoice." |
| `p2_mail` | Mails | Pick the sample mail "neue Bankverbindung", **Beispiel-Mail senden**, an envelope flies in, circle "neue Bankverbindung" | "Here an invoice arrives by email, with a new bank account." |
| `p3_iban` | Mail, then invoice | Circle the sender domain `demo-it-servlce`; **Rechnung öffnen**; open the note **Neues Bankkonto, bitte bestätigen**, the IBAN is marked on the document; **Zahlung gesperrt** (lock icon) | "The sender's domain is one letter off, and the account is not in the master data. So the payment waits until someone confirms it." |
| `p4_tax` | Inbox, invoice | Open the invoice without a delivery date and its note **Eine Pflichtangabe fehlt**, circle **§14 Abs. 4 Nr. 6 UStG** (§ icon), highlight **Kein Vorsteuerabzug** | "Another one has no delivery date. The note names the law, and the input VAT at stake." |
| `p5_skonto` | Zahlungen | Circle **21,18 € (2 %)** in the waiting row (coin icon), then the **Skonto auf dem Spiel** amount | "This one is clean, with a two percent discount. The payments page shows what it is worth." |
| `p6_approve` | Invoice | The waiting invoice, **Alles stimmt**, click **Freigeben** (check icon), open **Verlauf** and circle the new entry | "A person approves. InvoiceGuard pays nothing, and every step is logged." |
| `p7_numbers` | Card | Three numbers pop in one by one | "The numbers are measured. None of fifty-four prompt-injection tests got through. All nineteen tax cases and all twenty-five fraud cases were found." |
| `p8_end` | End card | The motto, demo link, GitHub link | "AI reads. Code decides. A person approves." |

## Tour (about 2 min 10 s)

v2, not re-recorded for the new design: the scenes below show the old look and wording.

| Scene | Page | On screen | Spoken line |
| --- | --- | --- | --- |
| Title | Card | As in the pitch | none |
| `t01_intro` | Login, queue | Type the reviewer login, **Anmelden**, circle a blocked and a ready row | "This is InvoiceGuard version two: an inbox for incoming invoices. Some are ready, some are blocked." |
| `t02_mail` | Mails | Envelope icon, circle the invoice row and the newsletter row | "Invoices arrive by email. The inbox sorts them: invoices go on, newsletters do not." |
| `t03_sender` | Mail, supplier | Zoom on the look-alike sender, circle; **Lieferanten**, **Demo IT-Service GmbH**, circle **E-Mail-Domains** | "It checks the sender too: SPF, DKIM, DMARC, and look-alike domains. This one swaps a letter. The real domain is stored with the supplier." |
| `t04_pdf` | Invoice (PDF) | Open the ZUGFeRD PDF; click **Rechnungsnummer**, **Bruttosumme**, **IBAN**; the value is highlighted in the PDF | "A ZUGFeRD invoice shows the PDF beside the fields. Click a field, and the value lights up on the page." |
| `t05_xrechnung` | Invoice (XML) | Open an XRechnung; click **Bruttosumme**, **Verkäufer**; the element is marked in the document | "An XRechnung is plain XML, rendered as a readable invoice. Click a field, and its element is marked." |
| `t06_tax` | Invoice | The tax finding: class, law (§ icon), input-VAT effect | "Tax rules run in code. A missing delivery date is a content error, with the law, and the effect on input VAT." |
| `t07_po` | Invoice | Zoom on the order-match table, circle **Preisabweichung**, lock icon | "Every line is matched to the purchase order. Here the price is three eighty against three twenty, so it is blocked." |
| `t08_rules` | Supplier, invoice | Rule suggestion (sparks icon), **Regel übernehmen**, the active rule, then an invoice with **angewendete Regel** | "Keep correcting the same account, and InvoiceGuard suggests a supplier rule. A person accepts it. The next invoice uses it. The rule shows as applied." |
| `t09_approval` | Approval rules, queue, invoice | Add rule IT, over 1000 €; **Vertretungen**; sign out, sign in as reviewer; an IT invoice shows **Als Nächstes gibt frei** (lock icon), no approve button | "Approval rules decide who signs, by cost centre and amount. Deputies can step in. Without the right role, there is no approve button." |
| `t10_pay` | Zahlungen | Circle **Skonto auf dem Spiel**, click **Zahlungsvorschlag erstellen (CSV)** (coin icon) | "Approved invoices land on the payments page. One click makes a payment proposal as a CSV. InvoiceGuard only prepares the list." |
| `t11_jobs` | Jobs | Circle "Keine fehlgeschlagenen Jobs." | "Everything runs as background jobs, with retries. A failing job shows up here." |
| `t12_security` | Sicherheitsereignisse, invoice | Circle the newest injection event, **Rechnung öffnen**, circle "Not investigated" (lock icon) | "Attacks are logged too. This invoice tried to talk to the AI, so it was blocked, and never reached a model." |
| `t13_dark` | Queue | **English**, press `?`, spotlight and a thick circle on the theme switch | "English is one click away, the keyboard works too, and yes, there is dark mode." |
| `t14_end` | End card | The motto, demo link, GitHub link | "AI reads. Code decides. A person approves. Demo and code are linked here." |

## Known gaps on the live demo

- **Sender checks result.** The five sample mails carry invoices that the demo already holds, so the mail finds an
  existing invoice and no SPF, DKIM, DMARC or look-alike result is shown. The scenes show the look-alike address and
  the supplier's stored domain instead. To film the result itself, record against a local stack that has not run
  `make demo-reset` (`make dev`, `make seed`, `make seed-user`) with `VIDEO_BASE_URL=http://localhost:3000` (not tried;
  the recorder uses the one-click demo login, so set the `DEMO_*` variables of `.env.example`).
- **Deputy.** The demo has one approver, so the deputy list is empty; the scene shows the section but saves none.
- The uploaded PDF invoice shows a failed "Dublette" check (a copy of sample 04).
- The numbers on the pitch card come from `docs/results.md` and `docs/status.md`; update them when the evals change.
- Subtitles sit 15 % above the bottom and can cover page text in a zoomed frame; the explained element is kept in the
  upper part of the frame.

## Checks before publishing

- The recording shows only demo data and the shared demo logins, nothing from your own machine.
- The numbers in the voice-over match the README: 0 of 54 attacks, tax faults 19 of 19, fraud 25 of 25.
- Upload `pitch.srt` as English captions and `pitch-thumb.jpg` as the thumbnail on YouTube; the UI stays German.
