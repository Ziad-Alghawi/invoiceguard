import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FoldSection, StickySection } from "@/components/invoice-section";
import { SelectionProvider, useSelection } from "@/components/review-selection";
import { ReviewNotes } from "@/components/review-notes";
import type { Locale } from "@/i18n/config";
import { CHECK_TYPES } from "@/lib/codes";
import type {
  CheckStatus,
  InvoiceCheck,
  InvoiceField,
  InvoiceStatus,
  Reason,
} from "@/lib/invoices";
import { renderWithIntl } from "@/test/intl";

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const check = (
  type: string,
  status: CheckStatus,
  evidence: Record<string, unknown> = {},
): InvoiceCheck => ({
  type,
  status,
  message: `The ${type} message.`,
  evidence,
  created_at: "2026-12-24T10:00:00Z",
});

const field = (code: string, value: string): InvoiceField => ({
  name: code,
  code,
  line_no: null,
  value,
  source: "xml",
  confidence: null,
  low_confidence: false,
  evidence: null,
});

const IBAN = check("iban", "failed", { supplier_id: "s" });
const PO = check("po_match", "passed", { order_id: "o" });
const VAT = check("vat_math", "passed");

function Selected() {
  const { selected, follow } = useSelection();
  return <output>{`${selected} ${follow}`}</output>;
}

function notes(
  checks: InvoiceCheck[],
  {
    status = "blocked" as InvoiceStatus,
    reason = null as Reason | null,
    locale = "de" as Locale,
  } = {},
) {
  return renderWithIntl(
    <SelectionProvider>
      <ReviewNotes
        status={status}
        checks={checks}
        fields={[field("BT-13", "PO-7"), field("BT-84", "DE1")]}
        reason={reason}
        bankChanges={<p>Bank change</p>}
      />
      <Selected />
    </SelectionProvider>,
    { locale },
  );
}

const names = () =>
  screen.getAllByRole("button", { hidden: true }).map((b) => b.textContent);

describe("ReviewNotes", () => {
  it("numbers what needs a look first and folds the passed notes", () => {
    notes([VAT, IBAN, PO, check("tax_rules", "warning")]);

    expect(names()).toEqual([
      "1Neues Bankkonto, bitte bestätigen",
      "2Eine Pflichtangabe fehlt",
      "3USt und Gesamtbetrag stimmen",
      "4Passt zur Bestellung PO-7",
    ]);
    expect(screen.getByText("2 Punkte vor der Freigabe")).toBeTruthy();
    expect(screen.getByText("4 Notizen, 2 brauchen Sie")).toBeTruthy();
    const fold = screen.getByText("2 Prüfungen bestanden").closest("details");
    expect(fold?.open).toBe(false);
    expect(
      within(fold!).getByText("USt und Gesamtbetrag stimmen"),
    ).toBeTruthy();
    expect(
      within(fold!).queryByText("Neues Bankkonto, bitte bestätigen"),
    ).toBeNull();
  });

  it("does not count a skipped check as passed", () => {
    notes([VAT, check("kosit", "skipped")], { status: "ready" });

    expect(
      screen.getByText("1 Prüfung bestanden, 1 nicht gelaufen"),
    ).toBeTruthy();
    expect(screen.getByText("KoSIT-Validierung: nicht geprüft")).toBeTruthy();
    expect(screen.queryByText(/alles in Ordnung/)).toBeNull();
  });

  it("opens a note's details with the API's English message", () => {
    notes([IBAN]);
    expect(screen.queryByText("The iban message.")).toBeNull();

    const note = screen.getByRole("button", { name: /Neues Bankkonto/ });
    fireEvent.click(note);

    expect(note.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("The iban message.").lang).toBe("en");
    expect(screen.getByText("Nachweis")).toBeTruthy();
  });

  it("selects the note's field on click and on focus, and none without one", () => {
    notes([IBAN, check("tax_rules", "failed"), PO]);
    const selected = () => screen.getByRole("status").textContent;

    fireEvent.click(screen.getByRole("button", { name: /Neues Bankkonto/ }));
    expect(selected()).toBe("BT-84 true");
    fireEvent.focus(screen.getByRole("button", { name: /Pflichtangabe/ }));
    expect(selected()).toBe("null true");
    fireEvent.focus(screen.getByText("Passt zur Bestellung PO-7"));
    expect(selected()).toBe("BT-13 true");
  });

  it("does not scroll to the document when it is below the notes", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    notes([IBAN]);

    fireEvent.click(screen.getByRole("button", { name: /Neues Bankkonto/ }));
    expect(screen.getByRole("status").textContent).toBe("BT-84 false");
  });

  it("puts the bank change under the IBAN note, or after the notes", () => {
    notes([IBAN]);
    expect(screen.getByText("Bank change").closest("li")?.textContent).toMatch(
      /Neues Bankkonto/,
    );
    cleanup();

    notes([check("iban", "passed")], { status: "ready" });
    expect(screen.getByText("Bank change").closest("details")).toBeNull();
  });

  it("shows the status reason of a decided invoice as written", () => {
    const reason = { text: "Wrong company.", code: null, checks: [] };
    notes([IBAN], { status: "rejected", reason });

    expect(screen.getByText("Diese Rechnung ist abgelehnt.")).toBeTruthy();
    expect(screen.getByText("Wrong company.")).toBeTruthy();
    expect(screen.getByText("1 Notiz")).toBeTruthy();
  });

  it("has a passed sentence for every check type, and one for new types", () => {
    notes(
      [...CHECK_TYPES, "new_check"].map((type) => check(type, "passed")),
      { status: "ready", locale: "en" },
    );

    expect(names()).toHaveLength(CHECK_TYPES.length + 1);
    expect(names().at(-1)).toBe("15new_check: fine");
    expect(names().filter((name) => name?.endsWith(": fine"))).toHaveLength(1);
  });

  it("does not claim every tax detail when some were not readable", () => {
    notes([check("tax_rules", "passed", { not_readable: ["parties"] })], {
      status: "ready",
    });
    expect(
      screen.getByText("Pflichtangaben vorhanden, soweit lesbar"),
    ).toBeTruthy();
  });
});

describe("invoice page sections", () => {
  it("keeps the decision at the bottom of the viewport on wide screens", () => {
    renderWithIntl(<StickySection title="Decision">content</StickySection>);
    const card = screen
      .getByRole("heading", { name: "Decision" })
      .closest("section");
    expect(card?.className).toMatch(/lg:\S*:sticky/);
    expect(card?.className).toMatch(/lg:\S*:bottom-4/);
  });

  it("shows a closed card's hint", () => {
    renderWithIntl(
      <FoldSection title="Fields" hint="2 fields to compare">
        content
      </FoldSection>,
    );
    const hint = screen.getByText("2 fields to compare");
    expect(hint.closest("summary")).not.toBeNull();
    expect(hint.closest("details")?.open).toBe(false);
  });
});
