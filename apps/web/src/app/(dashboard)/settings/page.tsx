import { headers } from "next/headers";
import Link from "next/link";
import { PageHeader } from "@/components/layout/PageHeader";
import { AlertSettings } from "@/components/settings/AlertSettings";
import { JobStatus } from "@/components/settings/JobStatus";
import { CreateTeam, InviteForm, MemberControls, RemoveInvite } from "@/components/settings/Forms";
import { tab, tabRow } from "@/components/ui/tabs";
import { api, authDisabled, getMe } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { AlertSettings as Alerts, JobHealth, TeamInvite, TeamMember } from "@/lib/types";

const roleName = (r: string) => r[0].toUpperCase() + r.slice(1);
const row = "flex items-center gap-3 border-b border-line py-3 last:border-0";
const circle = "flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent/10 text-sm font-medium text-accent";

function Section({ id, title, description, children }: { id: string; title: React.ReactNode; description: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="grid gap-4 border-t border-line py-8 md:grid-cols-[15rem_minmax(0,1fr)] md:gap-10">
      <div>
        <h2 id={id} className="text-base font-semibold">
          {title}
        </h2>
        <p className="mt-1 text-sm text-fg2">{description}</p>
      </div>
      <div className="min-w-0 max-w-2xl">{children}</div>
    </section>
  );
}

export default async function SettingsPage({ searchParams }: { searchParams: Promise<{ team_id?: string }> }) {
  const [me, { team_id }, h] = await Promise.all([getMe(), searchParams, headers()]);
  const team = me.teams.find((t) => t.team_id === Number(team_id)) ?? me.teams[0];
  const admin = team?.role === "admin";
  // null when the API is older than this page (the two deploy separately) or the read fails
  const jobRuns = api<JobHealth[]>("/stats/jobs").catch(() => null);
  const [members, invites, alerts] = team
    ? await Promise.all([
        api<TeamMember[]>(`/teams/${team.team_id}/members`),
        admin ? api<TeamInvite[]>(`/teams/${team.team_id}/invites`) : [],
        admin ? api<Alerts>(`/teams/${team.team_id}/alerts`) : null,
      ])
    : [[], [], null];
  return (
    <>
      <PageHeader title="Settings" description="Team members, alerts and connection. Changes apply to the team picked below." />
      {me.teams.length > 1 && (
        <div className="mb-6 flex flex-wrap items-center gap-3">
          <span className="text-sm text-fg2">Team</span>
          <nav aria-label="Team" className={cn(tabRow, "max-sm:flex-1")}>
            {me.teams.map((t) => (
              <Link key={t.team_id} href={`/settings?team_id=${t.team_id}`} aria-current={t === team ? "true" : undefined} className={tab(t === team)}>
                {t.name}
              </Link>
            ))}
          </nav>
        </div>
      )}
      {team && (
        <Section
          id="team-h"
          title={
            <>
              {team.name} team{admin && <span className="font-normal text-fg2"> (admin)</span>}
            </>
          }
          description="Who can see this team's services. Admins add services, change roles and invite people."
        >
          <ul aria-label={`Members of ${team.name}`}>
            {members.map((m) => {
              const self = m.user_id === me.user_id;
              return (
                <li key={m.user_id} className={row}>
                  <span aria-hidden className={circle}>
                    {m.email?.[0].toUpperCase() ?? (self ? "Y" : "U")}
                  </span>
                  {/* Flat on purpose: e2e reaches the row from the "you" marker with ../.. */}
                  <div className="min-w-0 flex-1 truncate" title={m.email ?? m.user_id}>
                    {m.email ?? (self ? <span>You</span> : `User ${m.user_id.slice(0, 8)}`)}
                    {m.email && self && <span className="text-fg2"> (you)</span>}
                    <span className="block text-xs text-fg2">Joined {m.created_at.slice(0, 10)}</span>
                  </div>
                  {admin ? (
                    <MemberControls teamId={team.team_id} userId={m.user_id} label={m.email ?? m.user_id} role={m.role} self={self} />
                  ) : (
                    <span className="text-sm text-fg2">{roleName(m.role)}</span>
                  )}
                </li>
              );
            })}
            {invites.map((i) => (
              <li key={i.email} className={row}>
                <span aria-hidden className={circle}>
                  {i.email[0].toUpperCase()}
                </span>
                <div className="min-w-0 flex-1 truncate" title={i.email}>
                  {i.email}
                  <span className="block whitespace-normal text-xs text-fg2">
                    Invited as {i.role}, until {i.expires_at.slice(0, 10)}
                  </span>
                </div>
                <RemoveInvite teamId={team.team_id} email={i.email} />
              </li>
            ))}
          </ul>
          {admin && (
            <div className="mt-4 space-y-2">
              <InviteForm teamId={team.team_id} />
              <p className="text-xs text-fg2">
                No email is sent. Ask them to sign in at {h.get("host") ?? "this site"} with that address and they join
                automatically.
              </p>
            </div>
          )}
        </Section>
      )}
      {alerts && team && (
        <Section
          id="alerts-h"
          title="GitHub issue alerts"
          description="Opens an issue in the service's repository when a vulnerability at or above the chosen severity reaches it, and closes it once fixed."
        >
          <AlertSettings key={team.team_id} teamId={team.team_id} initial={alerts} />
        </Section>
      )}
      {me.org_admin && (
        <Section id="create-h" title="Create a team" description="Only organisation admins can create teams. You become its admin.">
          <CreateTeam />
        </Section>
      )}
      <Section id="conn-h" title="Connection" description="Where this dashboard gets its data.">
        <dl className="text-sm">
          <div className="flex justify-between gap-4 py-2">
            <dt>API</dt>
            <dd className="min-w-0 break-all text-right text-fg2">
              {me.org_admin ? (process.env.API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "Not configured") : "Connected"}
            </dd>
          </div>
          <div className="flex justify-between gap-4 py-2">
            <dt>Sign-in</dt>
            <dd className="min-w-0 text-right text-fg2">{authDisabled() ? "Off (dev mode, shared token)" : "GitHub or email, through Supabase"}</dd>
          </div>
        </dl>
        <JobStatus runs={await jobRuns} />
      </Section>
    </>
  );
}
