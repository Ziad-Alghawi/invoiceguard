import type { Metadata } from "next";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import {
  addApprovalRule,
  deleteApprovalRule,
  removeDeputy,
  saveDeputy,
} from "@/app/actions";
import { ApprovalRulesView } from "@/components/approval-rules";
import { DeputySettings } from "@/components/deputy-settings";
import { apiGet } from "@/lib/api";
import type { ApprovalRules, DeputySetting } from "@/lib/approvals";
import type { User } from "@/lib/invoices";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("Metadata"))("approvals") };
}

async function Routing() {
  const [rules, deputies, user] = await Promise.all([
    apiGet<ApprovalRules>("/approval-rules"),
    apiGet<DeputySetting[]>("/deputies"),
    apiGet<User>("/auth/me"),
  ]);
  const approver = user.role === "approver";
  return (
    <>
      <ApprovalRulesView
        data={rules}
        add={approver ? addApprovalRule : null}
        remove={deleteApprovalRule}
      />
      <DeputySettings
        deputies={deputies}
        userId={user.id}
        approvers={rules.approvers}
        actions={approver ? { save: saveDeputy, remove: removeDeputy } : null}
      />
    </>
  );
}

export default function ApprovalsPage() {
  const t = useTranslations("Approvals");
  const common = useTranslations("Common");
  return (
    <main className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-xl font-semibold">{t("title")}</h1>
        <p className="text-sm text-muted-foreground">{t("intro")}</p>
      </div>
      <Suspense
        fallback={
          <p className="text-sm text-muted-foreground">{common("loading")}</p>
        }
      >
        <Routing />
      </Suspense>
    </main>
  );
}
