import type { Severity } from "@/lib/types";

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
