import { bandOf, SEVERITIES } from "@/lib/severity";
import type { Severity, Vulnerability } from "@/lib/types";

// Must equal the backend parser set (osv_fetcher.OSV_ECOSYSTEM); apps/api/tests/test_parity.py asserts it.
export const ECOSYSTEMS = ["pypi", "npm", "go", "cargo"];

export const ORDERS = {
  worst: { label: "Worst first", sort: "cvss_score", order: "desc" },
  mildest: { label: "Mildest first", sort: "cvss_score", order: "asc" },
  newest: { label: "Newest first", sort: "published_at", order: "desc" },
  oldest: { label: "Oldest first", sort: "published_at", order: "asc" },
} as const;
export type Order = keyof typeof ORDERS;

export interface VulnQuery {
  severity?: Severity;
  ecosystem?: string;
  service?: number;
  q?: string;
  order: Order;
  page: number;
}

/** The query as the API takes it, which is also how the page's own address carries it. */
export const vulnHref = ({ severity, ecosystem, service, q, order, page }: VulnQuery) => {
  const p = new URLSearchParams();
  if (q) p.set("q", q);
  if (service) p.set("service", String(service));
  if (ecosystem) p.set("ecosystem", ecosystem);
  if (severity) p.set("severity", severity);
  if (order !== "worst") {
    p.set("sort", ORDERS[order].sort);
    p.set("order", ORDERS[order].order);
  }
  if (page > 1) p.set("page", String(page));
  return `/vulnerabilities${p.size ? `?${p}` : ""}`;
};

const id = (v: string | undefined) => {
  const n = Number(v);
  return Number.isSafeInteger(n) && n > 0 ? n : undefined;
};

/** The query in an address. Anything the API would refuse means "no filter". */
export const parseVulnQuery = (one: (key: string) => string | undefined): VulnQuery => ({
  severity: SEVERITIES.find((s) => s === one("severity")),
  ecosystem: ECOSYSTEMS.find((e) => e === one("ecosystem")),
  service: id(one("service")),
  q: one("q")?.trim().slice(0, 200) || undefined,
  order:
    (Object.keys(ORDERS) as Order[]).find((o) => ORDERS[o].sort === one("sort") && ORDERS[o].order === (one("order") ?? "desc")) ??
    "worst",
  page: Math.min(id(one("page")) ?? 1, 1_000_000),
});

/** The rules of GET /vulnerabilities, for a list that is complete. `matching` ignores the severity. */
export function selectVulns(items: Vulnerability[], query: VulnQuery) {
  const q = query.q?.toLowerCase();
  const matching = items.filter(
    (v) =>
      (!query.service || v.services.some((s) => s.service_id === query.service)) &&
      (!query.ecosystem || v.hits.some((h) => h.ecosystem === query.ecosystem)) &&
      (!q || [v.osv_id, v.title ?? "", ...v.hits.map((h) => h.name)].some((t) => t.toLowerCase().includes(q))),
  );
  const { sort, order } = ORDERS[query.order];
  const rank = (v: Vulnerability) => (sort === "cvss_score" ? v.cvss_score : v.published_at ? Date.parse(v.published_at) : null);
  const rows = matching
    .filter((v) => !query.severity || bandOf(v.severity) === query.severity)
    .sort((a, b) => {
      const [x, y] = [rank(a), rank(b)];
      if (x == null || y == null) return Number(x == null) - Number(y == null) || a.vuln_id - b.vuln_id; // unknown last
      return (order === "asc" ? x - y : y - x) || a.vuln_id - b.vuln_id;
    });
  return { matching, rows };
}
