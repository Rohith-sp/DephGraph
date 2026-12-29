"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { toast } from "sonner";
import { addService } from "@/app/actions";
import { MascotBusy } from "@/components/mascot/MascotArt";
import { toastImport } from "@/components/settings/Forms";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import type { Repo } from "@/lib/github-user";

interface Props {
  repos: (Repo & { added: boolean })[];
  teams: { team_id: number; name: string }[];
}

export function RepoPicker({ repos, teams }: Props) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [adding, setAdding] = useState<number | null>(null);
  const [team, setTeam] = useState(teams[0].team_id);
  const [search, setSearch] = useState("");
  const shown = repos.filter((r) => r.full_name.toLowerCase().includes(search.trim().toLowerCase()));

  const add = (repo: Repo) => {
    setAdding(repo.id);
    start(async () => {
      const r = await addService(team, repo.url, "", "");
      if (!r.ok) return void toast.error(r.error);
      const created = r.value as { service_id: number; import_status?: string | null; import_error?: string | null };
      toastImport(created.import_status, repo.full_name, created.import_error);
      router.push(`/services/${created.service_id}`);
    });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-3">
        <label className="flex min-w-0 flex-1 flex-col gap-1.5 text-fg2 sm:max-w-sm">
          Find a repository
          <Input type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        {teams.length > 1 && (
          <label className="flex flex-col gap-1.5 text-fg2">
            Add to team
            <Select value={team} onChange={(e) => setTeam(Number(e.target.value))} className="w-48">
              {teams.map((t) => (
                <option key={t.team_id} value={t.team_id}>
                  {t.name}
                </option>
              ))}
            </Select>
          </label>
        )}
      </div>
      {pending && <MascotBusy>Reading the lockfile and checking every package…</MascotBusy>}
      {shown.length === 0 ? (
        <p className="text-fg2">No repository matches.</p>
      ) : (
        <ul aria-label="Your GitHub repositories" className="max-h-80 divide-y divide-line overflow-y-auto pr-2">
          {shown.map((r) => (
            <li key={r.id} className="flex items-center gap-3 py-2.5">
              <span className="min-w-0 truncate font-medium">{r.full_name}</span>
              {r.private && <span className="text-xs text-fg2">Private</span>}
              <span className="ml-auto shrink-0">
                {r.added ? (
                  <span className="px-3 text-fg2">Added</span>
                ) : (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={pending}
                    aria-label={`Add ${r.full_name}`}
                    onClick={() => add(r)}
                  >
                    {pending && adding === r.id ? "Adding…" : "Add"}
                  </Button>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
