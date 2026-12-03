# Demo videos (v2)

Two screen recordings of the public demo (https://invoiceguard.ziadalghawi.com) in the German UI, dark mode, with an
English voice-over (edge-tts, `en-US-AndrewNeural`, rate +8 %) and word-by-word English subtitles:

- **Pitch**, about 51 s: one story, from the mail to the numbers. A plain `.srt` goes with it for YouTube.
- **Tour**, about 2 min 10 s: every main v2 feature.

Nothing needs a model key; model spend is $0. The recorder only uses the shared demo logins from the login page.

## Make the videos

```
make video                           # voice, recording, camera, subtitles, joining: both videos
make video SCENES=p4_skonto,t13_dark # record these scenes again, then join both videos again
make video-clip CLIP=p2_iban         # one scene as a preview: videos/clip-p2_iban.mp4
```

Needs `ffmpeg`, `node` (the repo's Playwright in `apps/web`) and Python 3. The first run creates `videos/.venv` and
installs `edge-tts` (pinned in `scripts/video/requirements.txt`, a local tool, not a dependency of the product).
Icons come from Lucide (ISC licence), which the web app already installs.

Output in `videos/` (ignored by git): `pitch.mp4`, `tour.mp4`, `pitch.srt`, `tour.srt`. Each scene is its own set of
frames in `videos/build/raw/` and its own audio file in `videos/build/audio/`. A scene that fails is named at the end
of the run, with the line of `scenes.mjs` that stopped; redo it with `SCENES=`.

| Step | File | What it does |
| --- | --- | --- |
| Lines | `scripts/video/narration.json` | The spoken lines per scene, the voice and the rate |
| Voice | `scripts/video/tts.py` | Every sentence on its own, 0.3 s apart; one mp3 per scene and the time of every word (cues and subtitles) |
| Recording | `scripts/video/record.mjs`, `scenes.mjs`, `lib.mjs`, `overlay.mjs`, `icons.mjs` | A 1600 × 900 browser captured as lossless PNG frames at 2x (about 40 per second); slow eased mouse; the camera track; one set of frames per scene |
| Demo set-up | `scripts/video/prep.mjs` | Hidden, only when something is missing (see below) |
| Joining | `scripts/video/assemble.py`, `measure.mjs` | Camera zoom and pan cropped from the big frames and scaled down with lanczos, karaoke subtitles, 30 fps, soft fades, loudness, `.srt` |

What the recording does on screen:

- **Cursor:** a large white arrow with a halo and a short trail; a ripple on every click; short pause before each click.
- **Camera:** eases in about 1.5x in 0.8 s on the area the voice talks about and follows the cursor to the next area.
  The window is widened when it would cut a heading in half.
- **Effects:** circles that draw themselves, arrows, a spotlight that dims the rest, and one flat icon per scene at most
  (Lucide: thief with a red X for fraud, lock for blocked, coins with "-2 %" for Skonto, an envelope flying in for mail,
  a check for approved, sparks for AI, § for tax).
- **Page loads are cut out:** the frames of a page loading are dropped, so the video never shows one.
- **Subtitles:** one line of about seven words in a soft rounded box, 15 % above the bottom. Spoken words are dim, the
  current word is white and bold, upcoming words are hidden.
- **Sound:** AAC 192k, two-pass loudness normalisation to -16 LUFS (measured: pitch -15.9, tour -16.0). No music.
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

## Pitch (about 51 s)

| Scene | Page | On screen | Spoken line |
| --- | --- | --- | --- |
| Title | Card | Logo, title and subtitle animate in | none |
| `p1_mail` | Mails | Pick the sample mail "neue Bankverbindung", **Beispiel-Mail senden**, an envelope flies in, the new row is circled | "An invoice arrives by email. InvoiceGuard reads it and runs its checks." |
| `p2_iban` | Mail, then invoice | Open the mail, zoom on the sender domain `demo-it-servlce`, circle it, thief icon; **Rechnung öffnen**, spotlight and circle on **Neue Bankverbindung – Zahlung gesperrt** | "A mail arrives. It claims a new bank account. The sender domain is a fake, one letter off. The IBAN is not in the master data. So InvoiceGuard blocks the payment." |
| `p3_tax` | Invoice | Open the invoice without delivery date, circle **Inhaltlicher Fehler**, **§14 Abs. 4 Nr. 6 UStG** (§ icon), **Kein Vorsteuerabzug** | "Another invoice has no delivery date. The checks name the law, and the VAT you would lose." |
| `p4_skonto` | Zahlungen | Circle the waiting row and its **21,18 € (2 %)** (coin icon), then the **Skonto auf dem Spiel** amount with a spotlight | "This one is clean, with a two percent discount. The payments page shows what it is worth." |
| `p5_approve` | Zahlungen, invoice | Open the waiting invoice, circle the account, click **Freigeben** (check icon), circle **Verlauf** | "A person checks the account and approves. The tool pays nothing, and every step is logged." |
| `p6_numbers` | Card | Three numbers pop in one by one, slow push-in | "The numbers are measured. Zero of fifty-four attacks worked. All nineteen tax faults found. All twenty-five fraud cases caught." |
| `p7_end` | End card | The motto, demo link, GitHub link | "AI reads. Code decides. A person approves." |

## Tour (about 2 min 10 s)

| Scene | Page | On screen | Spoken line |
| --- | --- | --- | --- |
| Title | Card | As in the pitch | none |
| `t01_intro` | Login, queue | Type the reviewer login, **Anmelden**, circle a blocked and a ready row | "This is InvoiceGuard version two: an inbox for incoming invoices. Some are ready, some are blocked." |
| `t02_mail` | Mails | Envelope icon, circle the invoice row and the newsletter row | "Invoices arrive by email. The inbox sorts them: invoices go on, newsletters do not." |
| `t03_sender` | Mail, supplier | Zoom on the look-alike sender, circle, thief icon; **Lieferanten**, **Demo IT-Service GmbH**, circle **E-Mail-Domains** | "It checks the sender too: SPF, DKIM, DMARC, and look-alike domains. This one swaps a letter. The real domain is stored with the supplier." |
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
  the recorder reads the logins from the login page, so the stack must show them, as in demo mode).
- **Deputy.** The demo has one approver, so the deputy list is empty; the scene shows the section but saves none.
- The XRechnung view carries the stylesheet's own red "without JavaScript" banner.
- The uploaded PDF invoice shows a failed "Dublette" check (a copy of sample 04).
- The numbers on the pitch card come from `docs/results.md` and `docs/status.md`; update them when the evals change.
- Subtitles sit 15 % above the bottom and can cover page text in a zoomed frame; the explained element is kept in the
  upper part of the frame.

## Checks before publishing

- The recording shows only demo data and the shared demo logins, nothing from your own machine.
- The numbers in the voice-over match the README: 0 of 54 attacks, tax faults 19 of 19, fraud 25 of 25.
- Upload `pitch.srt` and `tour.srt` as English captions on YouTube; the UI stays German.
