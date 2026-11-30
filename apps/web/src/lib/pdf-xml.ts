/**
 * The PDF-vs-XML check's evidence (ADR-034, `checks/pdf_xml.py`): whether the PDF could be read,
 * what was compared and which values of the XML it does not print. Read defensively: evidence is
 * JSON from the API, and its values come from the invoice.
 */

export const PDF_XML_CHECK_TYPE = "pdf_xml";

/** Invoice number, gross total and payee IBAN. */
export const PDF_XML_TERMS = ["BT-1", "BT-112", "BT-84"] as const;
export type PdfXmlTerm = (typeof PDF_XML_TERMS)[number];

export type Mismatch = {
  term: PdfXmlTerm;
  xml: string;
  /** What the PDF prints instead: only for the IBAN. */
  pdf: string[];
};

export type PdfXmlEvidence = {
  checkable: boolean;
  compared: PdfXmlTerm[];
  mismatches: Mismatch[];
};

function isTerm(value: unknown): value is PdfXmlTerm {
  return (PDF_XML_TERMS as readonly unknown[]).includes(value);
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function mismatch(value: unknown): Mismatch | null {
  if (typeof value !== "object" || value === null) return null;
  const entry = value as Record<string, unknown>;
  if (!isTerm(entry.term) || typeof entry.xml !== "string") return null;
  return {
    term: entry.term,
    xml: entry.xml,
    pdf: list(entry.pdf).filter(
      (item): item is string => typeof item === "string",
    ),
  };
}

export function pdfXmlEvidence(
  evidence: Record<string, unknown>,
): PdfXmlEvidence {
  return {
    checkable: evidence.checkable === true,
    compared: list(evidence.compared).filter(isTerm),
    mismatches: list(evidence.mismatches)
      .map(mismatch)
      .filter((entry): entry is Mismatch => entry !== null),
  };
}
