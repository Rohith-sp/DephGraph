import Link from "next/link";
import { Suspense } from "react";
import { SeverityBars } from "@/components/charts/SeverityBars";
import { MetricCard } from "@/components/layout/MetricCard";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, getMe } from "@/lib/api";
import { planTotal } from "@/lib/plan";
import type { RemediationStep, Service, StatsOverview } from "@/lib/types";
import { cn } from "@/lib/utils";

/** The single upgrade that fixes the most, across the caller's teams. */
async function bestStep() {
  const { teams } = await getMe();
  const plans = await Promise.all(
    teams.map((t) =>
      api<RemediationStep[]>(`/remediation/plan/${t.team_id}`)
        .then((steps) => ({ team: t, step: steps[0], total: planTotal(steps) }))
        .catch(() => null), // the banner is a shortcut; the page works without it
    ),
  );
  return plans
    .filter((p) => p?.step)
    .sort((a, b) => b!.step.new_coverage - a!.step.new_coverage)[0];
}

async function FirstUpgrade() {
  const best = await bestStep();
  if (!best) return null;
  return (
    <section aria-labelledby="first-h" className="grid gap-6 rounded-2xl bg-accent p-6 text-on-accent sm:p-8 md:grid-cols-[1fr_auto] md:items-end">
      <div>
        <h2 id="first-h" className="text-[28px] leading-tight tracking-[-0.035em] sm:text-[34px]">
          Upgrade {best.step.package} first
        </h2>
        <p className="mt-2 text-base">
          Go from {best.step.from_version} to {best.step.to_version}. No other single upgrade fixes more for{" "}
          {best.team.name}.
        </p>
        <Link
          href={`/remediation?team_id=${best.team.team_id}`}
          className={cn(buttonVariants(), "mt-5 bg-card text-fg hover:bg-raised")}
        >
          See the full plan
        </Link>
      </div>
      <div className="md:w-60">
        <p>
          <span className="text-[56px] font-semibold leading-none tracking-[-0.05em] tabular-nums">
            {best.step.new_coverage}
          </span>{" "}
          of {best.total} findings
        </p>
        <div aria-hidden className="mt-3 h-2.5 rounded-full bg-white/25">
          <div
            className="h-2.5 rounded-full bg-white"
            style={{ width: `${(best.step.new_coverage / best.total) * 100}%` }}
          />
        </div>
      </div>
    </section>
  );
}

export default async function OverviewPage() {
  const [s, services] = await Promise.all([
    api<StatsOverview>("/stats/overview"),
    api<Service[]>("/services"),
  ]);
  const exposed = services
    .filter((v) => v.vuln_count > 0)
    .sort((a, b) => b.vuln_count - a.vuln_count || a.name.localeCompare(b.name))
    .slice(0, 6);
  const max = exposed[0]?.vuln_count ?? 1;
  return (
    <>
      <h1>Overview</h1>
      <Suspense fallback={<Skeleton className="h-52 w-full rounded-2xl" />}>
        <FirstUpgrade />
      </Suspense>
      <dl className="grid grid-cols-2 gap-6 lg:grid-cols-4">
        <MetricCard title="Services" value={s.services} />
        <MetricCard title="Packages" value={s.packages} />
        <MetricCard title="Open vulns" value={s.open_vulns} />
        <MetricCard title="Critical vulns" value={s.critical_vulns} tone="crit" />
      </dl>
      <div className="grid gap-x-14 gap-y-10 pt-2 lg:grid-cols-2">
        <section aria-labelledby="exposed-h">
          <h2 id="exposed-h">Most exposed services</h2>
          {exposed.length === 0 ? (
            <p className="mt-4 text-fg2">No service has open vulnerabilities.</p>
          ) : (
            <ol className="mt-4 space-y-4">
              {exposed.map((v) => (
                <li key={v.service_id}>
                  <div className="flex items-baseline justify-between gap-3">
                    <Link href={`/services/${v.service_id}`} className="truncate font-medium hover:text-accent">
                      {v.name}
                    </Link>
                    <span className="tabular-nums text-fg2">{v.vuln_count}</span>
                  </div>
                  <div aria-hidden className="mt-2 h-2 rounded-full bg-raised">
                    <div className="h-2 rounded-full bg-accent" style={{ width: `${(v.vuln_count / max) * 100}%` }} />
                  </div>
                </li>
              ))}
            </ol>
          )}
        </section>
        <section aria-labelledby="severity-h">
          <h2 id="severity-h">Open vulnerabilities by severity</h2>
          <div className="mt-4">
            <SeverityBars counts={s.severity_counts} />
          </div>
        </section>
      </div>
    </>
  );
}
