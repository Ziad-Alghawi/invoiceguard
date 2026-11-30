# ADR-034: ZUGFeRD profiles, the PDF-vs-XML check and credit notes

- **Status:** Accepted
- **Date:** 2026-11-30

## Context

Three gaps remain after the tax-rule check (ADR-033):

1. The KoSIT XRechnung configuration (ADR-009) only knows the EN 16931 and XRechnung guideline IDs. ZUGFeRD /
   Factur-X MINIMUM, BASIC WL, BASIC and EXTENDED invoices end in "no scenario" and are not validated.
2. A hybrid invoice has two contents: the PDF people read and the XML software books. Nothing compares them,
   so an IBAN or an amount can differ without anyone seeing it.
3. UBL credit notes are refused, and a CII credit note looks like an invoice in the UI.

## Decision

**Profiles.** The readers take the guideline ID (BT-24) and name the profile: `minimum`, `basic_wl`, `basic`,
`en16931`, `extended`, `xrechnung`, or none. The validator daemon loads a second KoSIT scenario file
(`services/validator/zugferd/scenarios.xml`) beside the XRechnung configuration, with the XML schema and
Schematron of MINIMUM, BASIC WL, BASIC and EXTENDED. The files come from the `factur-x` 7.9 wheel on PyPI
(Factur-X 1.09.2 = ZUGFeRD 2.4), downloaded at build time and pinned by SHA-256, the same version the API
already depends on. EN 16931 and XRechnung stay with the official configuration, which is matched first.

**MINIMUM and BASIC WL** are valid ZUGFeRD files but carry no invoice lines and not every required detail, so
they are not invoices for input VAT. The tax-rule check lists this as a **format error** (ADR-033) and the
KoSIT check warns. They are blocked anyway by the content errors that follow from the missing lines.

**PDF-vs-XML check** (`pdf_xml`), by code, only for a PDF with embedded XML. The invoice number (BT-1), the
gross total (BT-112) and the payee IBAN (BT-84) of the XML are searched in the PDF's text layer with the
patterns of click-to-highlight (ADR-029). The XML is legally leading; a difference is a fraud signal:

- number or gross total of the XML not printed → failed (blocked);
- payee IBAN of the XML not printed while the PDF prints another valid IBAN → failed (blocked);
- no IBAN printed at all, or none in the XML → not compared;
- no text layer, or a PDF that cannot be read → warning "not checkable".

The result is not part of the invoice fields, so the agent's case file only changes when the check fails.

**Credit notes.** The UBL reader reads `CreditNote` documents; CII credit notes (BT-3 = 381) were already
read. The queue and the invoice page show "Gutschrift / credit note". The DATEV export already reverses the
booking direction for 381 (ADR-013). The purchase-order match is skipped for a credit note (it charges
nothing), and the amount-and-date duplicate warning compares documents of the same type only, so a credit
note for the full amount of an invoice is not reported as its duplicate.

## Alternatives

- **XSD and Schematron in the API with `lxml` / `factur-x`:** the ZUGFeRD Schematron is XSLT 2.0, which
  `lxml` cannot run; the validator JVM already has Saxon.
- **The FeRD download instead of the PyPI wheel:** it needs a form on the FeRD site, so a build cannot fetch
  it; the wheel carries the same published artefacts at a fixed URL.
- **A model comparing PDF and XML:** the three values are exact strings and numbers; code is cheaper,
  repeatable and cannot be talked out of a mismatch.
- **OCR for PDFs without text:** not in this phase; "not checkable" says so.

## Consequences

- The validator image grows by the profile files and loads four more Schematron sets (memory is measured in
  `docs/results.md`).
- A hybrid PDF that prints a value in a form the patterns do not know is blocked wrongly; the eval counts
  blocked clean invoices.
- The PDF check proves that the XML values are printed somewhere, not that they are printed as the total or
  as the account to pay. A PDF that prints both the XML's IBAN and a second one passes, and so does
  a PDF that hides the XML's values in invisible text.
- Upgrading `factur-x` and the profile files stays one step: the Dockerfile and `pyproject.toml` together.
