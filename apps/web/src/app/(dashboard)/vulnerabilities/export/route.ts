import type { NextRequest } from "next/server";
import { api } from "@/lib/api";
import { download } from "@/lib/download";
import { bandOf, severityName } from "@/lib/severity";
import type { Vulnerability, VulnerabilityPage } from "@/lib/types";
import { parseVulnQuery, vulnHref } from "@/lib/vuln-query";

const PAGE = 200; // the API's largest page
const HEADER = ["ID", "Title", "Severity", "CVSS", "Published", "Package", "Ecosystem", "Version", "Fixed in", "Services"];

/** A CSV cell. Text that a spreadsheet would run as a formula gets a leading apostrophe. */
const cell = (value: string | number | null) => {
  const text = typeof value === "string" && /^[=+\-@\t\r]/.test(value) ? `'${value}` : String(value ?? "");
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
};

const lines = (v: Vulnerability) =>
  v.hits.map((h) => [
    v.osv_id,
    v.title,
    severityName(bandOf(v.severity)),
    v.cvss_score,
    v.published_at?.slice(0, 10) ?? null,
    h.name,
    h.ecosystem,
    h.version,
    h.fixed_in,
    v.services.map((s) => s.name).join("; "),
  ]);

/** The filtered list as CSV: one line per vulnerable package version. */
export async function GET(req: NextRequest) {
  const query = { ...parseVulnQuery((k) => req.nextUrl.searchParams.get(k) ?? undefined), page: 1 };
  return download("vulnerabilities.csv", "text/csv; charset=utf-8", async () => {
    const items: Vulnerability[] = [];
    for (let page = 1; ; page++) {
      const filters = vulnHref({ ...query, page }).split("?")[1];
      const got = await api<VulnerabilityPage>(`/vulnerabilities?page_size=${PAGE}${filters ? `&${filters}` : ""}`);
      items.push(...got.items);
      if (got.items.length < PAGE || items.length >= got.total) break;
    }
    // The byte order mark makes Excel read the file as UTF-8.
    return `\uFEFF${[HEADER, ...items.flatMap(lines)].map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`;
  });
}
