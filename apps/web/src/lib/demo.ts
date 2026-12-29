import "server-only";
import { cookies } from "next/headers";
import data from "@/lib/demo-data.json";
import { DEMO_COOKIE } from "@/lib/runtime";
import type { RiskPoint, VulnerabilityPage } from "@/lib/types";
import { parseVulnQuery, selectVulns } from "@/lib/vuln-query";

// The public demo replays recorded answers of the API (scripts/export_demo.py writes them). It never
// reaches the API or a database, so there is nothing a visitor could change or see of real teams.
const answers = data as unknown as Record<string, unknown>;

export const demoRequested = async () => (await cookies()).has(DEMO_COOKIE);

const DAYS = 56;
/** Eight sample weeks that end today at the number the rest of the demo shows. */
function history(): RiskPoint[] {
  const plans = Object.keys(answers).filter((k) => k.startsWith("/remediation/plan/"));
  const now = plans.reduce((n, k) => n + ((answers[k] as { total_findings: number }[])[0]?.total_findings ?? 0), 0);
  // [days ago, findings above today's, critical]: a bad advisory day, then upgrades.
  const steps = [[56, 14, 5], [47, 21, 6], [38, 33, 8], [30, 26, 6], [21, 17, 5], [12, 9, 4], [5, 4, 4], [0, 0, 3]];
  return Array.from({ length: DAYS + 1 }, (_, i) => {
    const ago = DAYS - i;
    const [, extra, critical] = steps.filter(([d]) => d >= ago).at(-1)!;
    return {
      day: new Date(Date.now() - ago * 86_400_000).toISOString().slice(0, 10),
      open_findings: now + extra,
      critical_findings: critical,
    };
  });
}

export function demoReply(path: string, method: string): { status: number; body: unknown } {
  if (method !== "GET")
    return { status: 403, body: { data: null, error: "The demo is read-only. Sign in to do this with your own code." } };
  const [route, search] = path.split("?");
  const found =
    route === "/stats/history"
      ? history()
      : route === "/vulnerabilities"
        ? vulnerabilities(new URLSearchParams(search))
        : answers[route];
  if (found !== undefined) return { status: 200, body: { data: found, error: null } };
  // Tokens are for team admins, and a demo visitor is a plain member.
  if (route.endsWith("/tokens")) return { status: 403, body: { data: null, error: "Team admin only" } };
  return { status: 404, body: { data: null, error: "Not part of the demo" } };
}

function vulnerabilities(params: URLSearchParams): VulnerabilityPage {
  const all = answers["/vulnerabilities"] as VulnerabilityPage;
  const items = selectVulns(all.items, parseVulnQuery((k) => params.get(k) ?? undefined)).rows;
  return { ...all, items, total: items.length };
}
