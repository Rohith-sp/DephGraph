import Link from "next/link";
import { PageHeader } from "@/components/layout/PageHeader";
import { Mascot } from "@/components/mascot/Mascot";
import { Plan } from "@/components/tables/Plan";
import { tab } from "@/components/ui/tabs";
import { api, getMe } from "@/lib/api";
import { planKey, planTotal } from "@/lib/plan";
import type { RemediationStep, StatsOverview } from "@/lib/types";

export default async function RemediationPage({ searchParams }: { searchParams: Promise<{ team_id?: string }> }) {
  const { team_id } = await searchParams;
  const asked = Number(team_id);
  const plan = (id: number) => api<RemediationStep[]>(`/remediation/plan/${id}`);
  // A team in the URL is fetched alongside the caller's teams (a non-member team simply 404s and
  // falls back to the first team); without one the default comes from the list.
  const [{ teams }, askedSteps] = await Promise.all([
    getMe(),
    Number.isSafeInteger(asked) && asked > 0 ? plan(asked).catch(() => null) : null,
  ]);
  const teamId = teams.some((t) => t.team_id === asked) ? asked : teams[0]?.team_id;
  const steps = teamId === asked && askedSteps ? askedSteps : teamId ? await plan(teamId) : [];
  const canFix = teams.find((t) => t.team_id === teamId)?.role === "admin";
  const total = planTotal(steps);
  const fixed = steps.reduce((n, s) => n + s.new_coverage, 0);
  return (
    <>
      <PageHeader
        title="Remediation"
        actions={
          teams.length > 0 && (
            <nav aria-label="Team" className="flex flex-wrap gap-1.5">
              {/* Plain links: Next 15.5 sometimes fetches a same-page query change and never shows it. */}
              {teams.map((t) => (
                <a key={t.team_id} href={`/remediation?team_id=${t.team_id}`} aria-current={t.team_id === teamId ? "true" : undefined} className={tab(t.team_id === teamId)}>
                  {t.name}
                </a>
              ))}
            </nav>
          )
        }
      />
      {!teamId || steps.length === 0 ? (
        <Nothing />
      ) : (
        <>
          <p className="mb-1 text-2xl font-semibold leading-tight tracking-[-0.03em] text-balance">
            {steps.length} {steps.length === 1 ? "upgrade clears" : "upgrades clear"} {fixed === total ? "all " : `${fixed} of `}
            {total} findings
          </p>
          <p className="max-w-[75ch] text-fg2">
            A finding is one vulnerability in one service, so one vulnerability in three services counts three times. Each step picks the package that clears the most findings still open, so step 1 helps most. The count on the right is a running total: what is cleared once every step up to that one is done.
            {fixed < total && " The rest have no fixed version yet."}
          </p>
          <Plan key={`${teamId} ${planKey(steps)}`} teamId={teamId} steps={steps} total={total} canFix={canFix} />
        </>
      )}
    </>
  );
}

async function Nothing() {
  const stats = await api<StatsOverview>("/stats/overview").catch(() => null);
  return (
    <div className="flex items-center gap-5">
      <Mascot size={96} />
      <p className="max-w-[28em] text-fg2">
        {stats?.packages === 0 ? (
          "No packages yet. A plan appears once a service has been imported."
        ) : (
          <>
            No upgrade to plan for this team. Either nothing is open, or no fixed version exists yet.{" "}
            <Link href="/vulnerabilities" className="underline underline-offset-[3px]">
              Check Vulnerabilities for anything marked “no fix yet”
            </Link>
          </>
        )}
      </p>
    </div>
  );
}
