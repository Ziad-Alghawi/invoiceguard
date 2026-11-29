/**
 * Received mails (ADR-031), as `GET /mails` returns them. Sender, subject, text and file names
 * are untrusted: React renders them as text, never as markup, and links in a mail are never
 * made clickable.
 */

export const MAIL_TYPES = [
  "invoice",
  "reminder",
  "order_confirmation",
  "question",
  "other",
] as const;

export const ATTACHMENT_OUTCOMES = [
  "invoice",
  "duplicate",
  "not_invoice",
  "too_large",
  "refused",
] as const;

export type MailType = (typeof MAIL_TYPES)[number];
export type AttachmentOutcome = (typeof ATTACHMENT_OUTCOMES)[number];

export type MailAttachment = {
  position: number;
  filename: string;
  content_type: string;
  size_bytes: number;
  outcome: AttachmentOutcome;
  invoice_id: string | null;
  detail: string | null;
};

export type Mail = {
  id: string;
  source: "imap" | "sample";
  status: "received" | "too_large" | "unreadable";
  received_at: string;
  sent_at: string | null;
  from_address: string | null;
  from_name: string | null;
  subject: string | null;
  mail_type: MailType | null;
  type_source: "rule" | "model" | null;
  type_rule: string | null;
  attachments: MailAttachment[];
};

export type MailDetail = Mail & {
  reply_to: string | null;
  message_id: string | null;
  size_bytes: number;
  body_text: string | null;
  injection_findings: { rule: string; snippet: string }[];
};

export type SampleMail = { name: string; subject: string | null };

const MAIL_ID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const SAMPLE_NAME = /^[a-z0-9_]+\.eml$/;

export function isMailId(value: string): boolean {
  return MAIL_ID.test(value);
}

export function isSampleName(value: string): boolean {
  return SAMPLE_NAME.test(value);
}

/** "Name <address>", the address alone, or null. */
export function sender(
  mail: Pick<Mail, "from_name" | "from_address">,
): string | null {
  if (mail.from_name && mail.from_address) {
    return `${mail.from_name} <${mail.from_address}>`;
  }
  return mail.from_address ?? mail.from_name;
}

/** The invoices a mail's attachments became or point to, each once, in attachment order. */
export function linkedInvoices(mail: Pick<Mail, "attachments">): string[] {
  const ids = mail.attachments
    .map((attachment) => attachment.invoice_id)
    .filter((id): id is string => id !== null);
  return [...new Set(ids)];
}
