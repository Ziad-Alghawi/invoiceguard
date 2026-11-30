import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import de from "../../messages/de.json";
import en from "../../messages/en.json";
import { CheckList } from "@/components/check-list";
import type { InvoiceCheck } from "@/lib/invoices";
import { ERROR_CLASSES, TAX_ITEMS, taxEvidence } from "@/lib/tax";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

const TAX_CHECK: InvoiceCheck = {
  type: "tax_rules",
  status: "failed",
  message:
    "Required tax details missing or wrong (§14 Abs. 4 UStG): delivery_date.",
  evidence: {
    regime: "full",
    findings: [
      {
        item: "delivery_date",
        rule: "§14 Abs. 4 Nr. 6 UStG",
        message: "No delivery date, service period or equivalent note.",
        codes: [],
        error_class: "content",
      },
      {
        item: "business_rule",
        rule: "EN 16931 / XRechnung",
        message: "<b>[BR-CO-26]</b> seller identifier",
        codes: ["BR-CO-26"],
        error_class: "business_rule",
      },
    ],
    not_readable: [],
  },
  created_at: "2026-11-30T10:00:00Z",
};

describe("TaxFindings", () => {
  it("shows each finding with its error class and input-VAT effect in German", () => {
    renderWithIntl(<CheckList checks={[TAX_CHECK]} />, { locale: "de" });

    expect(screen.getByText("Pflichtangaben (§14 UStG)")).toBeTruthy();
    expect(screen.getByText("Inhaltlicher Fehler")).toBeTruthy();
    expect(screen.getByText("Leistungsdatum")).toBeTruthy();
    expect(screen.getByText("§14 Abs. 4 Nr. 6 UStG")).toBeTruthy();
    expect(
      screen.getByText(/Kein Vorsteuerabzug aus dieser Rechnung/),
    ).toBeTruthy();
    expect(screen.getByText("Geschäftsregel-Fehler")).toBeTruthy();
    expect(screen.getByText("EN 16931 / XRechnung · BR-CO-26")).toBeTruthy();
    // KoSIT text is untrusted: shown as text, never as markup.
    expect(
      screen.getByText("<b>[BR-CO-26]</b> seller identifier"),
    ).toBeTruthy();
  });

  it("shows the small-amount rule and unreadable items in English", () => {
    const check: InvoiceCheck = {
      ...TAX_CHECK,
      status: "passed",
      evidence: {
        regime: "small_amount",
        findings: [],
        not_readable: ["delivery_date", "parties"],
      },
    };
    renderWithIntl(<CheckList checks={[check]} />, { locale: "en" });

    expect(screen.getByText(/Small-amount invoice up to €250/)).toBeTruthy();
    expect(
      screen.getByText(
        "Not readable from a PDF, so not checked: Delivery date, Name and address.",
      ),
    ).toBeTruthy();
  });

  it("ignores malformed evidence", () => {
    expect(
      taxEvidence({ findings: [{ item: "x" }, "y"], not_readable: [1] }),
    ).toEqual({
      smallAmount: false,
      profile: null,
      findings: [],
      notReadable: [],
    });
  });

  it("has a label for every item and class in both languages", () => {
    for (const messages of [de, en]) {
      for (const item of TAX_ITEMS) {
        expect(messages.TaxFindings.item[item]).toBeTruthy();
      }
      for (const errorClass of ERROR_CLASSES) {
        expect(messages.TaxFindings.class[errorClass]).toBeTruthy();
        expect(messages.TaxFindings.effect[errorClass]).toBeTruthy();
      }
    }
  });
});
