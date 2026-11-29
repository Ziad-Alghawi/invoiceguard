import { describe, expect, it } from "vitest";

import {
  isMailId,
  isSampleName,
  linkedInvoices,
  type MailAttachment,
  sender,
} from "@/lib/mails";

function attachment(invoiceId: string | null): MailAttachment {
  return {
    position: 1,
    filename: "r.xml",
    content_type: "application/xml",
    size_bytes: 10,
    outcome: invoiceId ? "invoice" : "not_invoice",
    invoice_id: invoiceId,
    detail: null,
  };
}

describe("mails", () => {
  it("shows the sender with or without a display name", () => {
    expect(
      sender({ from_name: "Demo GmbH", from_address: "a@b.example" }),
    ).toBe("Demo GmbH <a@b.example>");
    expect(sender({ from_name: null, from_address: "a@b.example" })).toBe(
      "a@b.example",
    );
    expect(sender({ from_name: null, from_address: null })).toBeNull();
  });

  it("lists each linked invoice once, in attachment order", () => {
    const mail = {
      attachments: [
        attachment("b"),
        attachment(null),
        attachment("a"),
        attachment("b"),
      ],
    };
    expect(linkedInvoices(mail)).toEqual(["b", "a"]);
  });

  it("accepts only sample names and mail ids it can trust in a path", () => {
    expect(isSampleName("01_rechnung_it_service.eml")).toBe(true);
    expect(isSampleName("../secret.eml")).toBe(false);
    expect(isSampleName("x.eml/../y")).toBe(false);
    expect(isMailId("8f2c4c2e-1a2b-4c3d-8e9f-0a1b2c3d4e5f")).toBe(true);
    expect(isMailId("../8f2c4c2e")).toBe(false);
  });
});
