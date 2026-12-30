import Link from "next/link";
import { PageHeader } from "@/components/layout/PageHeader";
import { Mascot } from "@/components/mascot/Mascot";
import { Plan } from "@/components/tables/Plan";
import { PlanServiceFilter } from "@/components/tables/PlanServiceFilter";
import { tab, tabRow } from "@/components/ui/tabs";
import { api, getMe } from "@/lib/api";
import { FINDING, planKey, planTotal } from "@/lib/plan";
import type { RemediationStep, Service, StatsOverview } from "@/lib/types";

const id = (value: string | undefined) => {
  const n = Number(value);
  return Number.isSafeInteger(n) && n > 0 ? n : undefined;
};

export default async function RemediationPage({ searchParams }: { searchParams: Promise<{ team_id?: string; service?: string }> }) {
  const { team_id, service } = await searchParams;
  const asked = id(team_id);
  const askedService = id(service);
  const plan = (team: number, only?: number) => api<RemediationStep[]>(`/remediation/plan/${team}${only ? `?service_id=${only}` : ""}`);
  // A team in the URL is fetched alongside the caller's teams (a non-member team simply 404s and
  // falls back to the first team); without one the default comes from the list.
  const [{ teams }, everyService, askedSteps] = await Promise.all([
    getMe(),
    api<Service[]>("/services"),
    asked ? plan(asked, askedService).catch(() => null) : null,
  ]);
  const teamId = teams.some((t) => t.team_id === asked) ? asked : teams[0]?.team_id;
  const services = everyService.filter((s) => s.team_id === teamId && (s.vuln_count > 0 || s.service_id === askedService));
  const only = services.find((s) => s.service_id === askedService); // another team's service is no filter
  const steps = teamId === asked && only?.service_id === askedService && askedSteps ? askedSteps : teamId ? await plan(teamId, only?.service_id) : [];
  const canFix = teams.find((t) => t.team_id === teamId)?.role === "admin";
  const total = planTotal(steps);
  const fixed = steps.reduce((n, s) => n + s.new_coverage, 0);
  return (
    <>
      <PageHeader
        title="Remediation"
        actions={
          teams.length > 0 && (
            <nav aria-label="Team" className={tabRow}>
              {teams.map((t) => (
                <Link key={t.team_id} href={`/remediation?team_id=${t.team_id}`} aria-current={t.team_id === teamId ? "true" : undefined} className={tab(t.team_id === teamId)}>
                  {t.name}
                </Link>
              ))}
            </nav>
          )
        }
      />
      {teamId && (services.length > 1 || only) && <PlanServiceFilter teamId={teamId} services={services} selected={only?.service_id} />}
      {!teamId || steps.length === 0 ? (
        <Nothing service={only?.name} />
      ) : (
        <>
          <p className="mb-1 text-2xl font-semibold leading-tight tracking-[-0.03em] text-balance">
            {steps.length} {steps.length === 1 ? "upgrade clears" : "upgrades clear"} {fixed === total ? "all " : `${fixed} of `}
            {total} findings
          </p>
          <p className="max-w-[75ch] text-fg2">
            {FINDING}, so the same vulnerability in three services counts three times. Each step picks the package that clears the most findings still open, so step 1 helps most. The count on the right is a running total: what is cleared once every step up to that one is done.
            {fixed < total && " The rest have no fixed version yet."}
          </p>
          <Plan key={`${teamId} ${only?.service_id} ${planKey(steps)}`} teamId={teamId} steps={steps} total={total} canFix={canFix} filtered={only !== undefined} />
        </>
      )}
    </>
  );
}

async function Nothing({ service }: { service?: string }) {
  const stats = await api<StatsOverview>("/stats/overview").catch(() => null);
  return (
    <div className="flex items-center gap-5">
      <Mascot size={96} />
      <p className="max-w-[28em] text-fg2">
        {stats?.packages === 0 ? (
          "No packages yet. A plan appears once a service has been imported."
        ) : (
          <>
            No upgrade to plan for {service ?? "this team"}. Either nothing is open, or no fixed version exists yet.{" "}
            <Link href="/vulnerabilities" className="underline underline-offset-[3px]">
              Check Vulnerabilities for anything marked “no fix yet”
            </Link>
          </>
        )}
      </p>
    </div>
  );
}
