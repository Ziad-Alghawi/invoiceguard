import type { Metadata } from "next";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { apiGet } from "@/lib/api";
import type { SupplierListItem } from "@/lib/suppliers";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("Metadata"))("suppliers") };
}

async function Suppliers() {
  const t = await getTranslations("Suppliers");
  const suppliers = await apiGet<SupplierListItem[]>("/suppliers");
  if (suppliers.length === 0) {
    return <p className="text-sm text-muted-foreground">{t("empty")}</p>;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-muted-foreground">
            <th scope="col" className="py-2 font-medium">
              {t("name")}
            </th>
            <th scope="col" className="py-2 font-medium">
              {t("vatId")}
            </th>
            <th scope="col" className="py-2 font-medium">
              {t("city")}
            </th>
            <th scope="col" className="py-2 text-right font-medium">
              {t("invoiceCount")}
            </th>
          </tr>
        </thead>
        <tbody>
          {suppliers.map((supplier) => (
            <tr key={supplier.id} className="border-t">
              <td className="py-2 pr-3">
                <Link
                  href={`/suppliers/${supplier.id}`}
                  className="font-medium underline-offset-4 hover:underline"
                >
                  {supplier.name}
                </Link>
              </td>
              <td className="py-2 pr-3 whitespace-nowrap">{supplier.vat_id}</td>
              <td className="py-2 pr-3">{supplier.city}</td>
              <td className="py-2 text-right tabular-nums">
                {supplier.invoice_count}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function SuppliersPage() {
  const t = useTranslations("Suppliers");
  const common = useTranslations("Common");
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-xl font-semibold">{t("title")}</h1>
      <Suspense
        fallback={
          <p className="text-sm text-muted-foreground">{common("loading")}</p>
        }
      >
        <Suppliers />
      </Suspense>
    </main>
  );
}
