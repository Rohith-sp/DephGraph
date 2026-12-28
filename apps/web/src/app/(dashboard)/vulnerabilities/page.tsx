import { Suspense } from "react";
import { VulnDetailPanel } from "@/components/tables/VulnDetailPanel";
import { VulnFilters } from "@/components/tables/VulnFilters";
import { VulnTable, vulnHref, type VulnQuery } from "@/components/tables/VulnTable";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError } from "@/lib/api";
import { ECOSYSTEMS, SEVERITIES } from "@/lib/severity";
import type { VulnDetail, VulnerabilityPage } from "@/lib/types";
import { cn } from "@/lib/utils";

type Params = Record<string, string | string[] | undefined>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v);
// Anything outside the list would be a 422 from the API, so unknown values mean "no filter".
const oneOf = (v: string | string[] | undefined, allowed: readonly string[]) => {
  const x = one(v);
  return x && allowed.includes(x) ? x : undefined;
};

async function Results({ query }: { query: VulnQuery }) {
  const qs = new URLSearchParams({ sort: query.sort, order: query.order, page: String(query.page), page_size: "50" });
  (["severity", "ecosystem", "q"] as const).forEach((k) => query[k] && qs.set(k, query[k]));
  const [data, detail] = await Promise.all([
    api<VulnerabilityPage>(`/vulnerabilities?${qs}`),
    query.vuln
      ? api<VulnDetail>(`/vulnerabilities/${query.vuln}`).catch((e) => {
          if (e instanceof ApiError && e.status === 404) return null; // stale or foreign link: just the list
          throw e;
        })
      : null,
  ]);
  return (
    <div className={cn("grid gap-8", detail && "xl:grid-cols-[minmax(0,1fr)_360px]")}>
      {detail && <VulnDetailPanel vuln={detail} closeHref={vulnHref(query, { vuln: undefined })} />}
      <div className="min-w-0 xl:order-first">
        <VulnTable data={data} query={query} compact={detail !== null} />
      </div>
    </div>
  );
}

// No loading.tsx for this route: one makes the router bug described at vulnHref far more frequent.
export default async function VulnerabilitiesPage({ searchParams }: { searchParams: Promise<Params> }) {
  const sp = await searchParams;
  const query: VulnQuery = {
    severity: oneOf(sp.severity, SEVERITIES),
    ecosystem: oneOf(sp.ecosystem, ECOSYSTEMS),
    q: one(sp.q),
    sort: one(sp.sort) === "published_at" ? "published_at" : "cvss_score",
    order: one(sp.order) === "asc" ? "asc" : "desc",
    page: Math.max(1, Number(one(sp.page)) || 1),
    vuln: /^\d+$/.test(one(sp.vuln) ?? "") ? one(sp.vuln) : undefined,
  };
  return (
    <>
      <h1>Vulnerabilities</h1>
      <VulnFilters />
      <Suspense fallback={<Skeleton className="h-96" />}>
        <Results query={query} />
      </Suspense>
    </>
  );
}
