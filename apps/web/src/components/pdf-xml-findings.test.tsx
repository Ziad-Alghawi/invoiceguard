import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { CheckList } from "@/components/check-list";
import { CreditNoteBadge } from "@/components/credit-note-badge";
import type { InvoiceCheck } from "@/lib/invoices";
import { pdfXmlEvidence } from "@/lib/pdf-xml";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

function check(evidence: Record<string, unknown>): InvoiceCheck {
  return {
    type: "pdf_xml",
    status: "failed",
    message: "The printed PDF and the XML differ: payee IBAN.",
    evidence,
    created_at: "2026-11-30T10:00:00Z",
  };
}

describe("PdfXmlFindings", () => {
  it("names the XML value and what the PDF prints instead", () => {
    renderWithIntl(
      <CheckList
        checks={[
          check({
            checkable: true,
            compared: ["BT-1", "BT-112", "BT-84"],
            mismatches: [
              {
                term: "BT-84",
                xml: "DE111",
                pdf: ["<b>DE222</b>"],
              },
              { term: "BT-112", xml: "100.00 EUR" },
            ],
          }),
        ]}
      />,
    );

    const findings = screen.getByTestId("pdf-xml-findings");
    expect(findings.textContent).toContain("DE111");
    // Invoice text is shown as text, never as markup.
    expect(findings.textContent).toContain("<b>DE222</b>");
    expect(findings.textContent).toContain("100.00 EUR");
    expect(findings.querySelector("b")).toBeNull();
  });

  it("says when the PDF could not be compared", () => {
    renderWithIntl(<CheckList checks={[check({ checkable: false })]} />, {
      locale: "de",
    });

    expect(screen.getByText(/Nicht prüfbar/)).toBeDefined();
  });

  it("drops entries it does not know", () => {
    const evidence = pdfXmlEvidence({
      checkable: true,
      compared: ["BT-1", "BT-999"],
      mismatches: [null, { term: "BT-999", xml: "x" }],
    });

    expect(evidence).toEqual({
      checkable: true,
      compared: ["BT-1"],
      mismatches: [],
    });
  });
});

describe("CreditNoteBadge", () => {
  it("marks a credit note only", () => {
    renderWithIntl(<CreditNoteBadge typeCode="381" />, { locale: "de" });
    expect(screen.getByText("Gutschrift")).toBeDefined();
    cleanup();

    renderWithIntl(<CreditNoteBadge typeCode="380" />, { locale: "de" });
    expect(screen.queryByText("Gutschrift")).toBeNull();
  });
});
