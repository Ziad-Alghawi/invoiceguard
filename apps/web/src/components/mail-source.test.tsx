import { cleanup, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { MailSource } from "@/components/mail-source";
import { MailsTable } from "@/components/mails-table";
import type { InvoiceMail } from "@/lib/invoices";
import type { Mail } from "@/lib/mails";
import { renderWithIntl } from "@/test/intl";

afterEach(cleanup);

const MAIL: InvoiceMail = {
  id: "8f2c4c2e-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
  from_address: "buchhaltung@demo-it-servlce.example",
  from_name: "Demo IT-Service GmbH",
  subject: "<script>alert(1)</script> Rechnung",
  received_at: "2026-11-20T08:00:00Z",
  mail_type: "invoice",
  authentication: {
    authserv_id: "mx.invoiceguard.example",
    spf: "pass",
    dkim: null,
    dmarc: "fail",
  },
};

describe("MailSource", () => {
  it("shows the sender, the verdicts and the mail as text", () => {
    renderWithIntl(<MailSource mail={MAIL} />, { locale: "en" });

    expect(
      screen.getByText(
        /From Demo IT-Service GmbH <buchhaltung@demo-it-servlce.example>/,
      ),
    ).toBeTruthy();
    expect(screen.getByText("SPF: pass")).toBeTruthy();
    expect(screen.getByText("DKIM: not reported")).toBeTruthy();
    expect(screen.getByText("DMARC: fail")).toBeTruthy();
    // Untrusted subject: shown as text, never as markup.
    expect(
      screen.getByText(/<script>alert\(1\)<\/script> Rechnung/),
    ).toBeTruthy();
    expect(document.querySelector("script")).toBeNull();
    expect(
      screen.getByRole("link", { name: "Open the mail" }).getAttribute("href"),
    ).toBe(`/mails/${MAIL.id}`);
  });

  it("shows unknown verdicts when the server sent none", () => {
    renderWithIntl(<MailSource mail={{ ...MAIL, authentication: null }} />, {
      locale: "de",
    });

    expect(screen.getByText("DMARC: nicht gemeldet")).toBeTruthy();
    expect(screen.getByText("Einsortiert als: Rechnung")).toBeTruthy();
  });
});

describe("MailsTable", () => {
  const mail: Mail = {
    id: MAIL.id,
    source: "sample",
    status: "received",
    received_at: MAIL.received_at,
    sent_at: null,
    from_address: "debitoren@beispiel-logistik.example",
    from_name: null,
    subject: "Zahlungserinnerung",
    mail_type: null,
    type_source: null,
    type_rule: null,
    attachments: [],
  };

  it("lists mails with their type and invoices", () => {
    renderWithIntl(
      <MailsTable
        mails={[
          mail,
          {
            ...mail,
            id: "9f2c4c2e-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
            subject: "Rechnung",
            mail_type: "invoice",
            type_source: "rule",
            attachments: [
              {
                position: 1,
                filename: "r.xml",
                content_type: "application/xml",
                size_bytes: 1,
                outcome: "invoice",
                invoice_id: "1f2c4c2e-1a2b-4c3d-8e9f-0a1b2c3d4e5f",
                detail: null,
              },
            ],
          },
        ]}
      />,
      { locale: "en" },
    );

    expect(screen.getByText("not sorted")).toBeTruthy();
    expect(screen.getByText("by a rule")).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Invoice 1" }).getAttribute("href"),
    ).toBe("/invoices/1f2c4c2e-1a2b-4c3d-8e9f-0a1b2c3d4e5f");
  });

  it("says when there are no mails", () => {
    renderWithIntl(<MailsTable mails={[]} />, { locale: "en" });
    expect(screen.getByText("No mails yet.")).toBeTruthy();
  });
});
