import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PaymentListButton } from "@/components/payment-list-button";
import type { PaymentListState } from "@/lib/payments";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

function created(state: PaymentListState) {
  return vi.fn<() => Promise<PaymentListState>>().mockResolvedValue(state);
}

describe("PaymentListButton", () => {
  it("downloads the list and names what is left out", async () => {
    const startDownload = vi.fn<(href: string) => void>();
    renderWithIntl(
      <PaymentListButton
        createList={created({
          error: null,
          list: {
            id: "l1",
            invoiceCount: 1,
            skipped: [
              {
                invoiceId: "a2",
                number: "IT-2",
                supplier: "Beispiel IT GmbH",
                reason: "iban_not_verified",
              },
            ],
          },
        })}
        startDownload={startDownload}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Create payment list (CSV)" }),
    );

    const status = (await screen.findByRole("status")).textContent;
    expect(status).toContain("1 invoice is on the payment list.");
    expect(status).toContain(
      "IT-2 (Beispiel IT GmbH): its IBAN is not a verified account",
    );
    await waitFor(() =>
      expect(startDownload).toHaveBeenCalledWith("/payments/lists/l1/file"),
    );
  });

  it("shows the API's message when nothing is open", async () => {
    const startDownload = vi.fn<(href: string) => void>();
    renderWithIntl(
      <PaymentListButton
        createList={created({
          error: "No approved invoices are waiting to be paid.",
          list: null,
        })}
        startDownload={startDownload}
      />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "Create payment list (CSV)" }),
    );

    expect((await screen.findByRole("alert")).textContent).toBe(
      "No approved invoices are waiting to be paid.",
    );
    expect(startDownload).not.toHaveBeenCalled();
  });
});
