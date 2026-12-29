import { headers } from "next/headers";
import { getAlerts } from "@/components/settings/alert-actions";
import { AlertSettings } from "@/components/settings/AlertSettings";
import { CreateTeam, InviteForm, MemberControls, RemoveInvite } from "@/components/settings/Forms";
import { tab } from "@/components/ui/tabs";
import { api, authDisabled, getMe } from "@/lib/api";
import type { TeamInvite, TeamMember } from "@/lib/types";

const roleName = (r: string) => r[0].toUpperCase() + r.slice(1);
const panel = "rounded-xl border border-[#d5deed] px-[22px] py-5";
const row = "flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line py-[11px]";

export default async function SettingsPage({ searchParams }: { searchParams: Promise<{ team_id?: string }> }) {
  const [me, { team_id }, h] = await Promise.all([getMe(), searchParams, headers()]);
  const team = me.teams.find((t) => t.team_id === Number(team_id)) ?? me.teams[0];
  const admin = team?.role === "admin";
  const [members, invites, alerts] = team
    ? await Promise.all([
        api<TeamMember[]>(`/teams/${team.team_id}/members`),
        admin ? api<TeamInvite[]>(`/teams/${team.team_id}/invites`) : [],
        admin ? getAlerts(team.team_id) : null,
      ])
    : [[], [], null];
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1>Settings</h1>
        {me.teams.length > 1 && (
          <nav aria-label="Team" className="flex flex-wrap gap-1.5">
            {/* Plain links: Next 15.5 sometimes fetches a same-page query change and never shows it. */}
            {me.teams.map((t) => (
              <a key={t.team_id} href={`/settings?team_id=${t.team_id}`} aria-current={t === team ? "true" : undefined} className={tab(t === team)}>
                {t.name}
              </a>
            ))}
          </nav>
        )}
      </div>
      <div className="mt-[26px] grid items-start gap-x-12 gap-y-8 lg:grid-cols-2">
        {team && (
          <section aria-labelledby="team-h" className={panel}>
            <h2 id="team-h" className="mb-2.5">
              {team.name} team <span className="font-normal text-fg2">({team.role})</span>
            </h2>
            <ul aria-label={`Members of ${team.name}`}>
              {members.map((m) => (
                <li key={m.user_id} className={row}>
                  <span className="min-w-0 break-all">
                    {m.email ?? <span className="font-mono text-sm">{m.user_id}</span>}
                    {m.user_id === me.user_id && <span className="text-fg2"> (you)</span>}
                  </span>
                  {admin ? (
                    <MemberControls teamId={team.team_id} userId={m.user_id} label={m.email ?? m.user_id} role={m.role} self={m.user_id === me.user_id} />
                  ) : (
                    <span className="text-fg2">{roleName(m.role)}</span>
                  )}
                </li>
              ))}
              {invites.map((i) => (
                <li key={i.email} className={row}>
                  <span className="min-w-0 break-all">
                    {i.email}
                    <span className="block text-xs text-fg2">
                      Invited as {i.role}, until {i.expires_at.slice(0, 10)}
                    </span>
                  </span>
                  <RemoveInvite teamId={team.team_id} email={i.email} />
                </li>
              ))}
            </ul>
            {admin && (
              <div className="mt-[18px] space-y-2.5">
                <InviteForm teamId={team.team_id} />
                <p className="text-xs text-fg2">
                  No email is sent. Ask them to sign in at {h.get("host") ?? "this site"} with that address and they join
                  automatically.
                </p>
              </div>
            )}
          </section>
        )}
        {me.org_admin && (
          <section aria-labelledby="create-h" className={panel}>
            <h2 id="create-h" className="mb-2.5">
              Create a team
            </h2>
            <CreateTeam />
          </section>
        )}
        <div className={`${panel} space-y-7`}>
          {alerts && team && (
            <section aria-labelledby="alerts-h">
              <h2 id="alerts-h" className="mb-2.5">
                GitHub issue alerts
              </h2>
              <AlertSettings key={team.team_id} teamId={team.team_id} initial={alerts} />
            </section>
          )}
          <section aria-labelledby="conn-h">
            <h2 id="conn-h" className="mb-2.5">
              Connection
            </h2>
            <p className={row}>
              <span>API</span>
              <span className="min-w-0 break-all text-fg2">
                {me.org_admin ? (process.env.API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "Not configured") : "Connected"}
              </span>
            </p>
            <p className={row}>
              <span>Sign-in</span>
              <span className="text-fg2">{authDisabled() ? "Off (dev mode, shared token)" : "GitHub or email, through Supabase"}</span>
            </p>
          </section>
        </div>
      </div>
    </>
  );
}
