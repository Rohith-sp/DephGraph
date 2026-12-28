import { ArrowDown, ArrowUp } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import type { Severity, Vulnerability, VulnerabilityPage } from "@/lib/types";

export interface VulnQuery {
  severity?: string;
  ecosystem?: string;
  q?: string;
  sort: "cvss_score" | "published_at";
  order: "asc" | "desc";
  page: number;
  vuln?: string; // open detail panel
}

const VARIANT = { CRITICAL: "critical", HIGH: "high", MEDIUM: "medium", LOW: "low" } as const;

export const SeverityBadge = ({ severity }: { severity: Severity | "NONE" | null }) =>
  severity && severity !== "NONE" ? (
    <Badge variant={VARIANT[severity]} className="lowercase first-letter:uppercase">
      {severity}
    </Badge>
  ) : <span className="text-fg3">—</span>;

const pageLink =
  "inline-flex h-8 items-center rounded-lg border border-line-strong bg-card px-3 font-medium text-fg transition-colors hover:bg-raised";

// Links built with this are plain <a>, not next/link: Next 15.5's router sometimes fetches a same-page query
// change and then never shows it, so the click does nothing (not seen in 16.5).
export const vulnHref = (query: VulnQuery, patch: Partial<VulnQuery>) => {
  const m = { ...query, ...patch };
  const p = new URLSearchParams();
  (["severity", "ecosystem", "q"] as const).forEach((k) => m[k] && p.set(k, m[k]));
  p.set("sort", m.sort);
  p.set("order", m.order);
  p.set("page", String(m.page));
  if (m.vuln) p.set("vuln", m.vuln);
  return `/vulnerabilities?${p}`;
};

function SortHeader({ col, label, query }: { col: VulnQuery["sort"]; label: string; query: VulnQuery }) {
  const active = query.sort === col;
  const order = active && query.order === "desc" ? "asc" : "desc";
  const Icon = query.order === "desc" ? ArrowDown : ArrowUp;
  return (
    <TH aria-sort={active ? (query.order === "desc" ? "descending" : "ascending") : "none"}>
      <a
        href={vulnHref(query, { sort: col, order, page: 1, vuln: undefined })}
        className={cn("inline-flex items-center gap-1 transition-colors hover:text-fg", active && "text-fg")}
      >
        {label}
        {active && <Icon aria-hidden strokeWidth={1.5} className="h-3.5 w-3.5" />}
      </a>
    </TH>
  );
}

interface Props {
  data: VulnerabilityPage;
  query: VulnQuery;
  /** The detail panel is open beside the table: leave out the columns it already covers. */
  compact?: boolean;
}

export function VulnTable({ data, query, compact = false }: Props) {
  const extra = compact ? "xl:hidden" : "";
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  if (data.items.length === 0) {
    return data.total === 0 ? (
      <p className="text-fg2">No vulnerabilities match.</p>
    ) : (
      <p className="flex items-center gap-3 text-fg2">
        There is no page {data.page}.
        <a className={pageLink} href={vulnHref(query, { page: pages, vuln: undefined })}>
          Go to page {pages}
        </a>
      </p>
    );
  }
  return (
    <div className="space-y-3">
      <Table>
        <caption className="sr-only">Vulnerabilities</caption>
        <THead>
          <TR>
            <TH>ID</TH>
            <TH>Title</TH>
            <TH>Severity</TH>
            <SortHeader col="cvss_score" label="CVSS" query={query} />
            <SortHeader col="published_at" label="Published" query={query} />
            <TH className={cn("text-right", extra)}>Packages</TH>
            <TH className={cn("text-right", extra)}>Services</TH>
            <TH className={extra}>Fix</TH>
          </TR>
        </THead>
        <TBody>
          {data.items.map((v) => (
            <TR key={v.vuln_id} className={cn(query.vuln === String(v.vuln_id) && "bg-raised")}>
              <TD className="whitespace-nowrap text-xs">{v.osv_id}</TD>
              <TD className="min-w-56">
                <a
                  href={vulnHref(query, { vuln: String(v.vuln_id) })}
                  aria-current={query.vuln === String(v.vuln_id) ? "true" : undefined}
                  className="font-medium hover:text-accent"
                >
                  {v.title ?? v.osv_id}
                </a>
              </TD>
              <TD>
                <SeverityBadge severity={v.severity} />
              </TD>
              <TD>{v.cvss_score?.toFixed(1) ?? "—"}</TD>
              <TD className="whitespace-nowrap text-fg2">{v.published_at?.slice(0, 10) ?? "—"}</TD>
              <TD className={cn("text-right", extra)}>{v.affected_packages}</TD>
              <TD className={cn("text-right", extra)}>{v.affected_services}</TD>
              <TD className={extra}>{v.has_fix ? "Yes" : "No"}</TD>
            </TR>
          ))}
        </TBody>
      </Table>
      <nav aria-label="Pagination" className="flex items-center justify-between gap-3 text-fg2">
        <span className="tabular-nums">
          Page {data.page} of {pages} ({data.total} total)
        </span>
        <span className="flex gap-2">
          {data.page > 1 && (
            <a className={pageLink} href={vulnHref(query, { page: data.page - 1, vuln: undefined })}>
              Previous
            </a>
          )}
          {data.page < pages && (
            <a className={pageLink} href={vulnHref(query, { page: data.page + 1, vuln: undefined })}>
              Next
            </a>
          )}
        </span>
      </nav>
    </div>
  );
}
