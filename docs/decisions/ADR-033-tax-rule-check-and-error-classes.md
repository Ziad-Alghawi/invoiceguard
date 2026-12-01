# ADR-033: Tax-rule check and error classes

- **Status:** Accepted
- **Date:** 2026-11-30

## Context

An incoming invoice gives the right to deduct input VAT (§15 Abs. 1 Satz 1 Nr. 1 UStG) only when it
holds the required details. Until P3a the app checked the EN 16931 rules (KoSIT, ADR-009) and the VAT
arithmetic, but not the German list of required details. A reviewer could not tell whether a KoSIT
message costs the company its input VAT or is only a technical flaw.

The law, checked on gesetze-im-internet.de on 2026-11-30:

- **§14 Abs. 4 Satz 1 UStG** lists the required details: Nr. 1 full name and full address of the
  supplier and of the recipient; Nr. 2 the supplier's tax number (Steuernummer) or VAT ID; Nr. 3 the
  issue date; Nr. 4 a sequential invoice number "einmalig vergeben", with one or more series of
  numbers; Nr. 5 the quantity and kind of the goods or the scope and kind of the service; Nr. 6 the
  time of the supply; Nr. 7 the net amount broken down by rate and by exemption; Nr. 8 the rate and
  the tax amount, or a note on the exemption; Nr. 9 the recipient's retention duty (§14b Abs. 1
  Satz 5, private building work only); Nr. 10 the word "Gutschrift" for self-billing.
- **§14a Abs. 5 UStG** (§13b, reverse charge): the invoice must carry the note
  "Steuerschuldnerschaft des Leistungsempfängers", and the separate tax amount of §14 Abs. 4 Nr. 8
  does not apply: no VAT may be shown. **§13b Abs. 5 Satz 1 UStG**: the recipient owes the tax.
- **§33 UStDV** (invoices whose gross total is at most €250): only the supplier's full name and
  address, the issue date, the quantity and kind of the goods or service, and the net amount and tax
  "in einer Summe" with the rate, or a note on the exemption. **Satz 3**: not for supplies under
  §§3c, 6a and 13b UStG.

The BMF letter of 15 October 2024 on the mandatory e-invoice sorts errors into three kinds. We could
not fetch it on 2026-11-30 (HTTP 503 three times), so the definitions below were our reading of it.
They were checked against the amending letter on 2026-12-01 (see the update at the end).

## Decision

**A deterministic check `tax_rules` (no model) tests each required detail and gives every finding
one error class with its input-VAT effect. Only content errors block.**

### Items and how code checks them

| Item | Law | Check (EN 16931 terms) |
| --- | --- | --- |
| `parties` | §14 Abs. 4 Nr. 1 | seller and buyer each with name, street line, post code and city (BG-5, BG-8) |
| `tax_id` | §14 Abs. 4 Nr. 2, BR-S-02, BR-AE-02 | seller VAT ID (BT-31), tax number (BT-32) or tax representative VAT ID (BT-63); with reverse charge also the buyer's VAT ID (BT-48) or legal registration (BT-47) |
| `issue_date` | §14 Abs. 4 Nr. 3 | BT-2 is required: the readers refuse a file without it (status `failed`; KoSIT: schema error). A date check against the receipt was dropped: it made results depend on the day of the run |
| `invoice_number` | §14 Abs. 4 Nr. 4 | contains at least one digit |
| `goods_or_services` | §14 Abs. 4 Nr. 5 | at least one line, each with a name and a quantity |
| `delivery_date` | §14 Abs. 4 Nr. 6 | delivery date (BT-72), invoicing period (BG-14), a line period (BG-26), or a note that the delivery date is the invoice date |
| `net_by_rate` | §14 Abs. 4 Nr. 7 | a VAT breakdown, and one group for every rate used on a line |
| `rate_and_tax` | §14 Abs. 4 Nr. 8 | a rate and a tax total for taxed groups (S, AA, Z, L, M) |
| `exemption_note` | §14 Abs. 4 Nr. 8 | an exemption reason (BT-120 or BT-121) for E, K, G and O groups |
| `reverse_charge_note` | §14a Abs. 5 Satz 1 | an exemption reason for AE groups (BR-AE-10) |
| `reverse_charge_vat` | §14a Abs. 5 Satz 2 | no tax amount and no rate above zero in AE groups |

Nr. 9 and Nr. 10 are not checked: we read invoices from businesses (no private building work) and
type code 389 (self-billing) is not in scope yet.

An invoice in EUR with a gross total of at most €250 and no AE, K or G group (§13b, §6a) is a
**small-amount invoice**: only `parties` (supplier only), the issue date, `goods_or_services` and
`rate_and_tax` (rate only) apply.

For a plain PDF (extraction by a model, ADR-010) the schema has no addresses, tax number, delivery
date or exemption reason. Those items are listed as "not readable" in the evidence and never fail;
the extraction schema is not changed, so no recording is made again.

### Error classes and their input-VAT effect

| Class | When | Input VAT | Blocks |
| --- | --- | --- | --- |
| **format error** | the XML breaks the schema (KoSIT message from the XSD step, `val-xsd.*`) | not a valid e-invoice; in the transition (to the end of 2026, 2027 for small suppliers) it counts as a "sonstige Rechnung", so input VAT stays deductible if every required detail is there; after that, ask for a corrected e-invoice | no (the KoSIT check still blocks, ADR-009) |
| **business-rule error** | an EN 16931 or XRechnung rule is broken (KoSIT Schematron, `val-sch.*`) but no required detail is missing | not affected; ask the supplier to correct it for next time | no (the KoSIT check still blocks, ADR-009) |
| **content error** | a required detail of §14 Abs. 4, §14a Abs. 5 or §33 UStDV is missing or wrong, by our code or by a mapped KoSIT rule | no deduction from this invoice until the supplier sends a correction (a correction can work back, §31 Abs. 5 UStDV) | **yes** |

KoSIT rules that are required details are content errors, not business-rule errors: BR-S-02,
BR-AE-02 and BR-DE-16 (tax number or VAT ID) map to `tax_id`, BR-AE-10 to `reverse_charge_note`,
BR-E-10 to `exemption_note`. A KoSIT finding and our own finding for the same item are one finding
with both references.

The check fails when there is a content error and passes otherwise; format and business-rule
errors are listed with their class and effect in a passing result. They are KoSIT's findings, and
the KoSIT check already warns or blocks for them, so a second warning would say nothing new (and
would change the agent's case file for every KoSIT-rejected invoice). The KoSIT check keeps blocking every rejected invoice (ADR-009): the
class tells the reviewer what the error means for input VAT, and loosening the block would need its
own decision.

### VAT ID check (VIES)

A second check `vat_id_vies` asks the EU VIES REST service whether the seller's VAT ID is valid,
through the standard library (as for KoSIT). Answers `valid` and `invalid` are cached in
`vies_results` for `INVOICEGUARD_VIES_CACHE_DAYS` (7). A VIES error, a timeout or an unavailable
member state gives **"not checkable"**: a warning, never a block. An invalid VAT ID is a warning too:
the tax number may still satisfy Nr. 2, and a person should look. The check runs only when
`INVOICEGUARD_VIES_URL` is set; it is off in CI and on the demo, whose suppliers have made-up VAT
IDs. Tests replay recorded VIES replies; nothing calls VIES in CI.

## Consequences

- Reviewers see which detail is missing, the law behind it and what it means for input VAT, in
  German and English.
- The new terms are read for the check only and not stored as invoice fields, so the agent's case
  file, and with it every recorded agent reply, stays the same for invoices without a tax finding.
- Plain PDFs are checked on fewer items until the extraction schema grows (P4 changes it anyway).
- Simplified: the address check asks for street, post code and city, not whether they are real;
  "sequential" is not checked across invoices (the duplicate check covers the same number twice); the
  note "Leistungsdatum entspricht Rechnungsdatum" is matched by a short pattern. Not tax advice.

## Update 2026-12-01: checked against the BMF letter

Checked against the BMF letter of 15 October 2025, III C 2 - S 7287-a/00019/007/243 (33 pages, from
bundesfinanzministerium.de), which amends the letter of 15 October 2024. Only the amending letter was
read: it gives Rn. 6a, 6b and 35a in full and the changed UStAE sections, not the unchanged rest of
the 2024 letter.

**Confirmed.** A format error is a file that does not meet the permitted syntaxes or their technical
rules, or does not allow a correct and complete extraction (Rn. 6a); it counts as a "sonstige
Rechnung". A business-rule error breaks the format's business rules (Rn. 6b) and is irrelevant for
VAT where it concerns other content (Rn. 35a). A content error is a breach of §14 Abs. 4 or §14a
(Rn. 35a); it can exist without any validator message (a wrong tax rate).

**Fixed.**

- Rn. 35a: a breach of a required detail is a content error even when a validator reports it as a
  business rule. Rules such as BR-IC-10, BR-G-10, BR-O-10, BR-08 or BR-25 were not mapped, so KoSIT's
  message was listed again as "input VAT is not affected" beside our content error for the same gap.
  `KOSIT_ITEMS` now maps BR-02, BR-06, BR-07, BR-08, BR-10, BR-16, BR-22, BR-25, BR-CO-18, BR-AE-09,
  BR-DE-3, BR-DE-4, BR-DE-8, BR-DE-9, BR-G-10, BR-IC-10 and BR-O-10 (IDs checked in the pinned
  validator configuration). The buyer rules do not apply to a small-amount invoice.
- The format-error effect now says what UStAE 15.2a Abs. 1 and Rn. 22 say: up to €250 another invoice
  is always allowed; where an e-invoice is required, another invoice gives in principle no deduction
  until an e-invoice corrects it (replaces "after that ask for a corrected e-invoice").

**Open (a tax advisor's question, not guessed).**

- A tax amount that does not fit the rate (BR-CO-14, BR-CO-17, BR-S-09): Rn. 6b names it as an
  example of a business-rule error, while Rn. 35a makes a breach of a required detail (the tax amount,
  §14 Abs. 4 Nr. 8) a content error. We keep it a business-rule error, so its "input VAT is not
  affected" may be too generous; the `vat_math` check blocks such an invoice either way.
- The exception of UStAE 15.2a Abs. 1a (another invoice as proof although an e-invoice was required)
  needs a judgement per case and is not modelled; the effect text says "in principle".
- A hybrid file whose data cannot be extracted completely is a format error by Rn. 6a; the app ends
  such a file `failed` or reports the PDF-vs-XML difference, without an error class.
