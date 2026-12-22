import type { InvoiceData } from "@/components/invoice-notes-card";

/**
 * Three invoices the nightly demo reset loads, copied from
 * apps/api/src/invoiceguard_api/demo_invoices (04, 02 and 03). Update them when the demo seed
 * changes (ADR-043).
 */
export const SAMPLES = {
  office: {
    supplier: "Muster Bürobedarf GmbH",
    number: "RE-2026-10417",
    format: "XRechnung",
    issueDate: "2026-11-03",
    dueDate: "2026-12-03",
    order: "PO-2026-0001",
    currency: "EUR",
    lines: [
      {
        description: "Kopierpapier A4, 80 g/m², Karton à 2.500 Blatt",
        quantity: 10,
        unitPrice: "24.90",
        net: "249.00",
      },
      {
        description: "Ordner DIN A4, 8 cm, blau",
        quantity: 50,
        unitPrice: "2.35",
        net: "117.50",
      },
    ],
    net: "366.50",
    vatRate: 19,
    vat: "69.64",
    gross: "436.14",
    iban: "DE17123456780000000001",
  },
  laptops: {
    supplier: "Demo IT-Service GmbH",
    number: "2026-IT-0816",
    format: "XRechnung",
    issueDate: "2026-11-05",
    dueDate: "2026-11-19",
    order: "PO-2026-0005",
    currency: "EUR",
    lines: [
      {
        description: "Notebook 14 Zoll, 32 GB RAM",
        quantity: 3,
        unitPrice: "1249.00",
        net: "3747.00",
      },
      {
        description: "Einrichtung und Inbetriebnahme",
        quantity: 6,
        unitPrice: "95.00",
        net: "570.00",
      },
    ],
    net: "4317.00",
    vatRate: 19,
    vat: "820.23",
    gross: "5137.23",
    iban: "DE58876543210000000099", // pragma: allowlist secret
  },
  courier: {
    supplier: "Beispiel Logistik AG",
    number: "BL-2026-1187",
    format: "XRechnung",
    issueDate: "2026-11-09",
    dueDate: "2026-11-23",
    order: "PO-2026-0004",
    currency: "EUR",
    lines: [
      {
        description: "Expresszustellung Ersatzteile",
        quantity: 1,
        unitPrice: "380.00",
        net: "380.00",
      },
    ],
    net: "380.00",
    vatRate: 19,
    vat: "72.20",
    gross: "452.20",
    iban: "DE87123456780000000002",
  },
} satisfies Record<string, InvoiceData>;

export type SampleId = keyof typeof SAMPLES;

/** German in both languages: the suppliers are German. */
export const DRAFTS = {
  laptops: `Guten Tag,
vielen Dank für Ihre Rechnung 2026-IT-0816. Die Bankverbindung weicht von den Daten ab, die wir für Sie gespeichert haben. Bitte bestätigen Sie uns die neue Bankverbindung kurz telefonisch.
Freundliche Grüße`,
  courier: `Guten Tag,
vielen Dank für Ihre Rechnung BL-2026-1187. Bestellt war die Expresszustellung zu 320,00 € netto, berechnet sind 380,00 €. Können Sie uns den Unterschied kurz erklären oder eine korrigierte Rechnung senden?
Freundliche Grüße`,
};
