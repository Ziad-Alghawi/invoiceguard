import { Check } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { getTranslations } from "next-intl/server";
import { connection } from "next/server";
import { cache, Suspense } from "react";

import { exportDatev } from "@/app/actions";
import { ExportButton } from "@/components/export-button";
import { InvoiceCard } from "@/components/invoice-card";
import { QueueShortcuts } from "@/components/queue-shortcuts";
import { ReviewSummary } from "@/components/review-summary";
import { apiFetch, ApiError, errorMessage } from "@/lib/api";
import {
  type InvoiceStatus,
  isQueueFilter,
  isQueueSort,
  nextDueSort,
  QUEUE_FILTERS,
  type QueueFilter,
  type QueueItem,
  type QueueSort,
} from "@/lib/invoices";
import { greetingAt, groupForReview } from "@/lib/queue";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 25;

type SearchParams = Promise<Record<string, string | string[] | undefined>>;

function queueHref(
  filter: QueueFilter,
  page = 1,
  sort: QueueSort = "received",
): string {
  const query = new URLSearchParams({ filter });
  if (sort !== "received") {
    query.set("sort", sort);
  }
  if (page > 1) {
    query.set("page", String(page));
  }
  return `/invoices?${query}`;
}

const SORT_LABEL = {
  received: "sortDue",
  due_date: "sortedAsc",
  "-due_date": "sortedDesc",
} as const;

const LINK =
  "rounded underline underline-offset-4 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** One page of invoices, and how many match in all. */
async function fetchInvoices(
  query: URLSearchParams,
  statuses: readonly InvoiceStatus[],
): Promise<{ invoices: QueueItem[]; total: number }> {
  for (const status of statuses) {
    query.append("status", status);
  }
  const response = await apiFetch(`/invoices?${query}`);
  if (!response.ok) {
    throw new ApiError(response.status, await errorMessage(response));
  }
  const invoices = (await response.json()) as QueueItem[];
  return {
    invoices,
    total: Number(response.headers.get("X-Total-Count") ?? invoices.length),
  };
}

/** How many invoices wait, by what they need; one pair of calls per request. */
const waitingCounts = cache(async () => {
  const count = async (statuses: InvoiceStatus[]) =>
    (await fetchInvoices(new URLSearchParams({ limit: "1" }), statuses)).total;
  const [ready, needs] = await Promise.all([
    count(["ready"]),
    count(["blocked", "override_requested"]),
  ]);
  return { ready, needs };
});

async function filterOf(searchParams: SearchParams): Promise<QueueFilter> {
  const { filter } = await searchParams;
  return isQueueFilter(filter) ? filter : "review";
}

async function Greeting({ searchParams }: { searchParams: SearchParams }) {
  const t = await getTranslations("Queue");
  const filter = await filterOf(searchParams);
  const counts = filter === "review" ? await waitingCounts() : null;
  if (counts && counts.ready + counts.needs === 0) {
    return t("waiting.none");
  }
  await connection();
  const greeting = t(`greeting.${greetingAt(new Date())}`);
  if (!counts) {
    return greeting;
  }
  const waiting =
    counts.needs === 0 ? "ready" : counts.ready === 0 ? "needs" : "both";
  return `${greeting} ${t(`waiting.${waiting}`, counts)}`;
}

async function Queue({ searchParams }: { searchParams: SearchParams }) {
  const t = await getTranslations("Queue");
  const params = await searchParams;
  const filter = await filterOf(searchParams);
  const sort = isQueueSort(params.sort) ? params.sort : "received";
  const page = Math.max(
    1,
    Number.parseInt(String(params.page ?? "1"), 10) || 1,
  );

  const [{ invoices, total }, counts] = await Promise.all([
    fetchInvoices(
      new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String((page - 1) * PAGE_SIZE),
        sort,
      }),
      QUEUE_FILTERS[filter].statuses,
    ),
    filter === "review" ? waitingCounts() : null,
  ]);
  const now = new Date();
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const groups = groupForReview(invoices);

  return (
    <>
      {counts && counts.ready + counts.needs > 0 && (
        <ReviewSummary {...counts} />
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <nav
          aria-label={t("filterLabel")}
          className="flex max-w-full gap-1 overflow-x-auto rounded-xl bg-secondary p-1"
        >
          {(Object.keys(QUEUE_FILTERS) as QueueFilter[]).map((key) => (
            <Link
              key={key}
              href={queueHref(key, 1, sort)}
              aria-current={key === filter ? "page" : undefined}
              className={cn(
                "rounded-lg px-3 py-1.5 text-sm whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring",
                key === filter
                  ? "bg-card font-medium text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground",
              )}
            >
              {t(`filters.${key}`)}
            </Link>
          ))}
        </nav>
        <Link
          href={queueHref(filter, 1, nextDueSort(sort))}
          className={cn(LINK, "text-sm text-muted-foreground")}
        >
          {t(SORT_LABEL[sort])}
        </Link>
      </div>
      {invoices.length === 0 ? (
        <div className="flex flex-col items-center gap-3 rounded-2xl border bg-card px-6 py-14 text-center text-muted-foreground">
          <span className="flex size-10 items-center justify-center rounded-full bg-ok-soft text-ok">
            <Check aria-hidden="true" className="size-5" />
          </span>
          <p>
            {t(filter === "review" && total === 0 ? "emptyReview" : "empty")}
          </p>
        </div>
      ) : filter === "review" ? (
        <>
          {groups.look.length > 0 && (
            <InvoiceCard title={t("look")} invoices={groups.look} now={now} />
          )}
          {groups.ready.length > 0 && (
            <InvoiceCard title={t("ready")} invoices={groups.ready} now={now} />
          )}
        </>
      ) : (
        <InvoiceCard
          title={t(`filters.${filter}`)}
          titleHidden
          invoices={invoices}
          now={now}
          showStatus
        />
      )}
      <nav
        aria-label={t("pagesLabel")}
        className="flex items-center gap-4 text-sm text-muted-foreground"
      >
        {page > 1 && (
          <Link href={queueHref(filter, page - 1, sort)} className={LINK}>
            {t("previous")}
          </Link>
        )}
        <span>{t("pageInfo", { page, pages, total })}</span>
        {page < pages && (
          <Link href={queueHref(filter, page + 1, sort)} className={LINK}>
            {t("next")}
          </Link>
        )}
      </nav>
    </>
  );
}

export default function QueuePage({ searchParams }: PageProps<"/invoices">) {
  const t = useTranslations("Queue");
  const common = useTranslations("Common");
  return (
    <main className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="font-heading text-3xl font-semibold tracking-tight">
            {t("title")}
          </h1>
          <p className="min-h-6 text-muted-foreground">
            <Suspense fallback={null}>
              <Greeting searchParams={searchParams} />
            </Suspense>
          </p>
        </div>
        <div className="flex flex-wrap items-start gap-3">
          <Link
            href="/upload"
            className="inline-flex h-9 items-center justify-center rounded-md border border-input bg-card px-4 text-sm font-medium hover:bg-secondary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            {t("upload")}
          </Link>
          <ExportButton exportDatev={exportDatev} />
        </div>
      </div>
      <QueueShortcuts />
      <Suspense
        fallback={
          <p className="text-sm text-muted-foreground">{common("loading")}</p>
        }
      >
        <Queue searchParams={searchParams} />
      </Suspense>
    </main>
  );
}
