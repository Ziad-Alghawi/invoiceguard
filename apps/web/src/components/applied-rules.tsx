import { useTranslations } from "next-intl";

import type { Bookings } from "@/lib/bookings";

/** The lines a supplier rule decides (ADR-039): booked by one, or pre-filled by an active one. */
export function appliedRules(bookings: Bookings, open: boolean) {
  return bookings.lines.flatMap((line) => {
    if (line.booked !== null) {
      const { account, name, rule_version: version } = line.booked;
      return version === null
        ? []
        : [{ line: line.line_no, account, name, version }];
    }
    return open && line.rule !== null
      ? [{ line: line.line_no, ...line.rule }]
      : [];
  });
}

export function AppliedRules({
  rules,
}: {
  rules: ReturnType<typeof appliedRules>;
}) {
  const t = useTranslations("AppliedRules");
  return (
    <ul className="flex flex-col gap-1 text-sm">
      {rules.map((rule) => (
        <li key={rule.line}>{t("line", rule)}</li>
      ))}
    </ul>
  );
}
