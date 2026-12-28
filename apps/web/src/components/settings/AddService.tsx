import { GitHubButton } from "@/components/layout/GitHubButton";
import { AddServiceForm } from "@/components/settings/Forms";
import { RepoPicker } from "@/components/settings/RepoPicker";
import { buttonVariants } from "@/components/ui/button";
import { authDisabled } from "@/lib/api";
import { INSTALL_URL, listRepos } from "@/lib/github-user";
import { createClient } from "@/lib/supabase/server";
import type { MeTeam, Service } from "@/lib/types";

const norm = (url: string) => url.toLowerCase().replace(/(\.git)?\/*$/, "");

async function signsInWithGitHub(): Promise<boolean> {
  const { data } = await (await createClient()).auth.getClaims();
  const providers = data?.claims.app_metadata?.providers;
  return Array.isArray(providers) && providers.includes("github");
}

/** Pick a repository from GitHub, or paste its address. Only rendered for team admins. */
export async function AddService({ teams, services }: { teams: MeTeam[]; services: Service[] }) {
  const list = await listRepos();
  const connect = list.status === "disconnected" && !authDisabled();
  const linked = connect && (await signsInWithGitHub());
  const taken = new Set(services.filter((s) => s.repo_url && !s.root_path).map((s) => norm(s.repo_url!)));
  return (
    <section aria-labelledby="add-h" className="space-y-5 rounded-2xl bg-raised p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="add-h">Add a service</h2>
        {list.status === "ok" && (
          <a href={INSTALL_URL} className={buttonVariants({ variant: "outline" })}>
            Choose repositories on GitHub
          </a>
        )}
      </div>
      {connect && (
        <div className="space-y-3">
          <p className="text-fg2">Connect GitHub to pick a repository from a list. You choose which ones DephGraph can read.</p>
          <GitHubButton next="/services?add" link={!linked}>
            {linked ? "Reconnect GitHub" : "Connect GitHub"}
          </GitHubButton>
        </div>
      )}
      {list.status === "error" && (
        <p role="status" className="text-fg2">
          GitHub did not answer. Reload to try again, or paste a link below.
        </p>
      )}
      {list.status === "ok" &&
        (list.repos.length > 0 ? (
          <>
            <RepoPicker teams={teams} repos={list.repos.map((r) => ({ ...r, added: taken.has(norm(r.url)) }))} />
            {list.truncated && (
              <p className="text-fg2">Only part of your repositories are listed. Paste a link for any other.</p>
            )}
          </>
        ) : (
          <p className="text-fg2">No repositories are shared with DephGraph yet. Choose some on GitHub, then come back here.</p>
        ))}
      <details open={list.status !== "ok"}>
        <summary className="w-fit cursor-pointer font-medium">Paste a link instead</summary>
        <div className="mt-4">
          <AddServiceForm teams={teams} />
        </div>
      </details>
    </section>
  );
}
