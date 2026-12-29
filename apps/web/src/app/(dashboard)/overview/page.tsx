import Link from "next/link";
import { Suspense } from "react";
import { Bars } from "@/components/charts/Bars";
import { RiskChart } from "@/components/charts/RiskChart";
import { MetricCard } from "@/components/layout/MetricCard";
import { PageHeader } from "@/components/layout/PageHeader";
import { Mascot } from "@/components/mascot/Mascot";
import type { Mood } from "@/components/mascot/MascotArt";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, getMe } from "@/lib/api";
import { FINDING, planTotal } from "@/lib/plan";
import { SEVERITIES, sevColor, severityName } from "@/lib/severity";
import type { RemediationStep, RiskPoint, Service, StatsOverview } from "@/lib/types";
import { cn } from "@/lib/utils";

/** The single upgrade that fixes the most, across the caller's teams; `failed` when a plan did not load. */
async function bestStep() {
  const { teams } = await getMe();
  const plans = await Promise.all(
    teams.map((t) =>
      api<RemediationStep[]>(`/remediation/plan/${t.team_id}`)
        .then((steps) => ({ team: t, step: steps[0], total: planTotal(steps) }))
        .catch(() => null), // the banner is a shortcut; the page works without it
    ),
  );
  const best = plans.filter((p) => p?.step).sort((a, b) => b!.step.new_coverage - a!.step.new_coverage)[0];
  return { best, failed: plans.includes(null) };
}

function Banner({
  title,
  text,
  action,
  lines,
  mood,
  finds,
  children,
}: {
  title: string;
  text: string;
  action: { href: string; label: string };
  lines: string[];
  mood?: Mood;
  finds?: boolean;
  children?: React.ReactNode;
}) {
  return (
    <section
      aria-labelledby="first-h"
      className="flex flex-wrap items-center justify-between gap-x-8 gap-y-6 rounded-[14px] bg-accent px-6 py-[26px] text-on-accent sm:px-8"
    >
      <div className="min-w-0 max-w-[34em]">
        <h2 id="first-h" className="text-[27px] leading-tight tracking-[-0.035em] sm:text-[32px]">
          {title}
        </h2>
        <p className="mb-5 mt-1.5">{text}</p>
        <Link href={action.href} className={cn(buttonVariants(), "bg-card text-fg hover:bg-raised focus-visible:outline-white")}>
          {action.label}
        </Link>
      </div>
      <div className="flex flex-wrap items-end gap-7">
        {children}
        <Mascot size={128} light className="hidden sm:block" mood={mood} finds={finds} lines={lines} />
      </div>
    </section>
  );
}

async function FirstUpgrade({ stats }: { stats: StatsOverview }) {
  if (stats.services === 0) {
    const me = await getMe();
    if (!me.teams.some((t) => t.role === "admin"))
      return (
        <Banner
          title="No services yet"
          text="A team admin adds services. Ask one to add your team’s repositories."
          action={{ href: "/settings", label: "See your team" }}
          lines={["Hi, I’m Dex. I keep hold of every package you use.", "Ask a team admin to give me a repository."]}
        />
      );
    return (
      <Banner
        title="Add your first service"
        text="Pick a GitHub repository. DephGraph reads its lockfile and lists every package in it."
        action={{ href: "/services", label: "Add a service" }}
        lines={["Hi, I’m Dex. I keep hold of every package you use.", "Give me a repository and I’ll check it."]}
      />
    );
  }
  if (stats.packages === 0)
    return (
      <Banner
        title="No packages yet"
        text="Your services have no imported dependencies. Install the GitHub App on the repository, or push a commit with a lockfile."
        action={{ href: "/services", label: "Open services" }}
        lines={["Nothing to hold yet.", "I need a lockfile, like package-lock.json or poetry.lock."]}
      />
    );
  if (stats.open_vulns === 0)
    return (
      <Banner
        mood="cheer"
        title="No open vulnerabilities"
        text={`${stats.packages.toLocaleString("en-US")} packages checked against OSV.dev.`}
        action={{ href: "/services", label: "See your services" }}
        lines={["All clear. I checked every package.", "New advisories are checked against your packages every day."]}
      />
    );
  const { best, failed } = await bestStep();
  if (!best)
    return (
      <Banner
        mood="worried"
        finds
        title={`${stats.open_vulns} open ${stats.open_vulns === 1 ? "vulnerability" : "vulnerabilities"}`}
        text={failed ? "The upgrade plan could not be loaded. Reload the page to try again." : "None of them has a fixed version to upgrade to yet."}
        action={{ href: "/vulnerabilities", label: "See the list" }}
        lines={[failed ? "I couldn’t work out the upgrades just now." : "No upgrade fixes these yet.", "Check which services they reach."]}
      />
    );
  const { step, team, total } = best;
  return (
    <Banner
      mood={stats.critical_vulns > 0 ? "worried" : "happy"}
      finds
      title={`Upgrade ${step.package} first`}
      text={`One upgrade clears ${step.new_coverage} of the ${team.name} team’s ${total} open findings. ${FINDING}. Move it from ${step.from_version.replace(/, ([^,]*)$/, " and $1")} to ${step.to_version} in ${step.services_affected.join(", ").replace(/, ([^,]*)$/, " and $1")}.`}
      action={{ href: `/remediation?team_id=${team.team_id}`, label: "Open the plan" }}
      lines={["Start with this one.", "Press the button to see the whole plan."]}
    >
      <div className="w-full text-[17px] sm:w-[300px]">
        <p>
          <span className="mr-2.5 text-[64px] font-semibold leading-none tracking-[-0.05em] tabular-nums sm:text-[76px]">
            {step.new_coverage}
          </span>
          of {total} cleared by this upgrade
        </p>
        <div aria-hidden className="mt-3 h-3 overflow-hidden rounded-full bg-white/25">
          <div className="h-3 rounded-full bg-white/60" style={{ width: `${(step.new_coverage / total) * 100}%` }} />
        </div>
      </div>
    </Banner>
  );
}

export default async function OverviewPage() {
  const [stats, services, history] = await Promise.all([
    api<StatsOverview>("/stats/overview"),
    api<Service[]>("/services"),
    api<RiskPoint[]>("/stats/history").catch(() => null), // an extra: the page works without it
  ]);
  const exposed = services
    .filter((v) => v.vuln_count > 0)
    .sort((a, b) => b.vuln_count - a.vuln_count || a.name.localeCompare(b.name))
    .slice(0, 6);
  return (
    <>
      <PageHeader title="Overview" />
      <div className="space-y-10">
          <Suspense fallback={<Skeleton className="h-[182px] w-full animate-pulse rounded-[14px]" />}>
            <FirstUpgrade stats={stats} />
          </Suspense>
        <div>
          <p className="mb-3 text-sm text-fg2">
            Your teams’ services, as of each one’s latest production deployment. Waived vulnerabilities are not counted.
          </p>
          <dl className="grid grid-cols-2 gap-x-5 gap-y-6 lg:grid-cols-4">
            <MetricCard title="Services" value={stats.services} />
            <MetricCard title="Unique packages in production" value={stats.packages} />
            <MetricCard title="Unique open vulnerabilities" value={stats.open_vulns} />
            <MetricCard title="Unique critical vulnerabilities" value={stats.critical_vulns} tone="crit" />
          </dl>
        </div>
        {services.length > 0 && history && (
          <section aria-labelledby="history-h">
            <h2 id="history-h">Open findings over time</h2>
            <RiskChart points={history} />
          </section>
        )}
        {services.length > 0 && (
          <div className="grid gap-x-12 gap-y-10 lg:grid-cols-2">
            <section aria-labelledby="exposed-h">
              <h2 id="exposed-h" className="mb-3">
                {exposed.length ? "Most exposed services (open vulnerabilities in each)" : "Services by package count"}
              </h2>
              <Bars
                rows={
                  exposed.length
                    ? exposed.map((s) => ({ label: s.name, value: s.vuln_count, href: `/services/${s.service_id}` }))
                    : [...services]
                        .sort((a, b) => b.package_count - a.package_count)
                        .slice(0, 6)
                        .map((s) => ({ label: s.name, value: s.package_count, href: `/services/${s.service_id}` }))
                }
              />
            </section>
            <section aria-labelledby="severity-h">
              <h2 id="severity-h" className="mb-3">
                Open vulnerabilities by severity
              </h2>
              <Bars
                rows={SEVERITIES.filter((s) => s !== "UNSCORED" || stats.severity_counts[s]).map((s) => ({ label: severityName(s), value: stats.severity_counts[s] ?? 0, color: sevColor(s) }))}
              />
            </section>
          </div>
        )}
      </div>
    </>
  );
}
