import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { InvoiceSamples } from "@/components/landing/invoice-samples";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

const show = (locale: "de" | "en" = "de") =>
  renderWithIntl(<InvoiceSamples />, { locale });

const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));

/** The notes are the only ordered list on the card. */
const notes = () =>
  within(
    screen.getAllByRole("list").find((list) => list.tagName === "OL")!,
  ).getAllByRole("button");

const area = (container: HTMLElement, name: string) =>
  container.querySelector(`[data-area="${name}"]`)!;

/** Intl puts a no-break space before the euro sign. */
const text = (container: HTMLElement) =>
  container.textContent!.replaceAll("\u00a0", " ");

describe("InvoiceNotesCard with the landing samples", () => {
  it.each([
    ["Büro", "Muster Bürobedarf GmbH", "436,14 €", "fällig 03.12."],
    ["Laptops", "Demo IT-Service GmbH", "5.137,23 €", "fällig 19.11."],
    ["Kurier", "Beispiel Logistik AG", "452,20 €", "fällig 23.11."],
  ])("%s shows its supplier, amount and 4 notes", (tab, supplier, ...rest) => {
    const { container } = show();
    click(tab);
    expect(
      screen.getByRole("button", { name: tab }).getAttribute("aria-pressed"),
    ).toBe("true");
    expect(screen.getByRole("heading", { name: supplier })).toBeTruthy();
    for (const expected of rest) {
      expect(text(container)).toContain(expected);
    }
    expect(notes()).toHaveLength(4);
  });

  it("says how many notes need a person", () => {
    show();
    expect(screen.getByText("4 Notizen, alles in Ordnung")).toBeTruthy();
    click("Laptops");
    expect(screen.getByText("4 Notizen, 1 braucht Sie")).toBeTruthy();
  });

  it("formats amounts and dates in the active language", () => {
    const german = show("de");
    click("Laptops");
    expect(text(german.container)).toContain("5.137,23 €");
    expect(text(german.container)).toContain("19.11.2026");
    german.unmount();

    const english = show("en");
    click("Laptops");
    expect(text(english.container)).toContain("€5,137.23");
    expect(text(english.container)).toContain("19 Nov 2026");
  });

  it("highlights a note's area on hover and on focus", () => {
    const { container } = show();
    const [order, , , bank] = notes();

    fireEvent.mouseEnter(bank);
    expect(area(container, "bank").hasAttribute("data-active")).toBe(true);
    expect(area(container, "order").hasAttribute("data-active")).toBe(false);
    fireEvent.mouseLeave(bank);
    expect(container.querySelector("[data-active]")).toBeNull();

    fireEvent.focus(order);
    expect(area(container, "order").hasAttribute("data-active")).toBe(true);
    fireEvent.blur(order);
    expect(container.querySelector("[data-active]")).toBeNull();
  });

  it("confirms the approval and takes it back", () => {
    show();
    click("Freigeben");
    expect(screen.getByRole("status").textContent).toBe(
      "Freigegeben. In der Demo können Sie das wirklich tun.",
    );
    expect(screen.queryByRole("button", { name: "Freigeben" })).toBeNull();

    click("Rückgängig");
    expect(screen.getByRole("status").textContent).toBe("");
    expect(screen.getByRole("button", { name: "Freigeben" })).toBe(
      document.activeElement,
    );
  });

  it("moves the focus to undo and back without scrolling the page", () => {
    show();
    click("Laptops");
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    for (const [clicked, focused] of [
      ["Nachricht an Lieferanten entwerfen", "Rückgängig"],
      ["Rückgängig", "Nachricht an Lieferanten entwerfen"],
    ]) {
      focus.mockClear();
      click(clicked);
      expect(document.activeElement).toBe(
        screen.getByRole("button", { name: focused }),
      );
      expect(focus.mock.calls).toEqual([[{ preventScroll: true }]]);
    }
    focus.mockRestore();
  });

  it("shows the German draft in English too", () => {
    show("en");
    click("Laptops");
    click("Draft a note to the supplier");
    expect(screen.getByText(/^Guten Tag,/).lang).toBe("de");
  });
});
