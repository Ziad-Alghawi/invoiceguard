import { useTranslations } from "next-intl";

import { isCreditNote } from "@/lib/invoices";

/** "Gutschrift" on a credit note (BT-3 = 381); nothing on other documents. */
export function CreditNoteBadge({
  typeCode,
}: {
  typeCode: string | null | undefined;
}) {
  const t = useTranslations("CreditNote");
  if (!isCreditNote(typeCode)) return null;
  return (
    <span className="inline-flex w-fit items-center rounded-md border border-sky-500/40 bg-sky-500/10 px-2 py-0.5 text-xs font-medium whitespace-nowrap">
      {t("label")}
    </span>
  );
}
