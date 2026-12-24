import { useTranslations } from "next-intl";

import { isCheckType } from "@/lib/codes";

/** A check type's label in the UI language; an unknown type as the API sent it. */
export function useCheckTypeLabel(): (type: string) => string {
  const t = useTranslations("Codes.checkType");
  return (type) => (isCheckType(type) ? t(type) : type);
}
