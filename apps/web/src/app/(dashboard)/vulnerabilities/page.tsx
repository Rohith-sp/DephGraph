import { Mascot } from "@/components/mascot/Mascot";
import { VulnExplorer } from "@/components/tables/VulnExplorer";
import { api } from "@/lib/api";
import { SEVERITIES } from "@/lib/severity";
import type { Service, VulnerabilityPage } from "@/lib/types";
import { ECOSYSTEMS, ORDERS, vulnHref, type Order, type VulnQuery } from "@/lib/vuln-query";

type Params = Record<string, string | string[] | undefined>;
const PAGE = 200; // the API's largest page: nearly every team's whole list, so filters need no request

const id = (v: string | undefined) => {
  const n = Number(v);
  return Number.isSafeInteger(n) && n > 0 ? n : undefined;
};

export default async function VulnerabilitiesPage({ searchParams }: { searchParams: Promise<Params> }) {
  const sp = await searchParams;
  const one = (k: string) => (Array.isArray(sp[k]) ? sp[k][0] : sp[k]);
  // Anything the API would refuse means "no filter".
  const query: VulnQuery = {
    severity: SEVERITIES.find((s) => s === one("severity")),
    ecosystem: ECOSYSTEMS.find((e) => e === one("ecosystem")),
    service: id(one("service")),
    q: one("q")?.trim().slice(0, 200) || undefined,
    order:
      (Object.keys(ORDERS) as Order[]).find((o) => ORDERS[o].sort === one("sort") && ORDERS[o].order === (one("order") ?? "desc")) ??
      "worst",
    page: Math.min(id(one("page")) ?? 1, 1_000_000),
  };
  const [first, services] = await Promise.all([
    api<VulnerabilityPage>(`/vulnerabilities?page_size=${PAGE}`),
    api<Service[]>("/services"),
  ]);
  const complete = first.total <= PAGE;
  const filtered = vulnHref(query).split("?")[1];
  const data = complete || !filtered ? first : await api<VulnerabilityPage>(`/vulnerabilities?page_size=${PAGE}&${filtered}`);
  return (
    <>
      <h1>Vulnerabilities</h1>
      <p className="mt-2 text-fg2">Open vulnerabilities in the latest production deployment of your teams’ services. Waived ones are hidden. The number is the CVSS score, 0 to 10.</p>
      {first.total === 0 ? (
        <div className="mt-6 flex items-center gap-5">
          <Mascot
            size={112}
            mood={services.some((s) => s.package_count > 0) ? "cheer" : "happy"}
            lines={["New advisories are checked against your packages every day."]}
          />
          <p className="max-w-[26em] text-fg2">
            {services.some((s) => s.package_count > 0)
              ? "Nothing open. No package in production has a known vulnerability."
              : "Nothing to check yet. Vulnerabilities show up once a service has packages."}
          </p>
        </div>
      ) : (
        <VulnExplorer data={data} initial={query} complete={complete} services={services.filter((s) => s.vuln_count > 0 || s.service_id === query.service)} />
      )}
    </>
  );
}
