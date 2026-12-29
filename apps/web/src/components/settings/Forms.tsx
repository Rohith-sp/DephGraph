"use client";

import { useState, useTransition } from "react";
import { toast } from "sonner";
import {
  addService,
  createTeam,
  createToken,
  inviteMember,
  removeInvite,
  removeMember,
  revokeToken,
  setMemberRole,
} from "@/app/actions";
import { MascotBusy } from "@/components/mascot/MascotArt";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import type { Result } from "@/lib/run";

// Runs an action and toasts the outcome. The action itself revalidates the server data.
function useAction() {
  const [pending, start] = useTransition();
  const act = (fn: () => Promise<Result<unknown>>, done: string | ((v: unknown) => void), then?: (v: unknown) => void) =>
    start(async () => {
      const r = await fn();
      if (!r.ok) return void toast.error(r.error);
      if (typeof done === "function") done(r.value);
      else toast.success(done);
      then?.(r.value);
    });
  return { pending, act };
}

const slugify = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");

export function CreateTeam() {
  const { pending, act } = useAction();
  return (
    <form
      className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const name = String(new FormData(form).get("name"));
        act(() => createTeam(name, slugify(name)), "Team created", () => form.reset());
      }}
    >
      <label className="flex flex-col sm:max-w-sm sm:min-w-[14rem] sm:flex-1 gap-1.5 text-sm text-fg2">
        Team name
        <Input name="name" required maxLength={120} className="w-full" />
      </label>
      <Button type="submit" variant="outline" disabled={pending}>
        Create team
      </Button>
    </form>
  );
}

export function InviteForm({ teamId }: { teamId: number }) {
  const { pending, act } = useAction();
  return (
    <form
      className="flex flex-col gap-3 md:flex-row md:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const f = new FormData(form);
        act(() => inviteMember(teamId, String(f.get("email")), String(f.get("role"))), "Invite saved", () =>
          form.reset(),
        );
      }}
    >
      <label className="flex w-full min-w-0 flex-col gap-1.5 text-sm text-fg2 md:flex-1">
        Invite by email
        <Input name="email" type="email" required placeholder="name@example.com" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm text-fg2">
        Role
        <Select name="role" defaultValue="member" className="md:w-32">
          <option value="member">Member</option>
          <option value="admin">Admin</option>
        </Select>
      </label>
      <Button type="submit" disabled={pending}>
        Invite
      </Button>
    </form>
  );
}

export function RemoveInvite({ teamId, email }: { teamId: number; email: string }) {
  const { pending, act } = useAction();
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-label={`Cancel the invite for ${email}`}
      disabled={pending}
      onClick={() => act(() => removeInvite(teamId, email), "Invite removed")}
    >
      Cancel
    </Button>
  );
}

export function MemberControls({
  teamId,
  userId,
  role,
  label,
  self,
}: {
  teamId: number;
  userId: string;
  role: string;
  label: string;
  self: boolean;
}) {
  const { pending, act } = useAction();
  return (
    <div className="flex gap-2">
      <Select
        aria-label={`Role of ${label}`}
        className="w-32"
        value={role}
        disabled={pending}
        onChange={(e) => act(() => setMemberRole(teamId, userId, e.target.value), "Role updated")}
      >
        <option value="member">Member</option>
        <option value="admin">Admin</option>
      </Select>
      {!self && (
        <Button
          variant="ghost"
          size="sm"
          aria-label={`Remove ${label}`}
          disabled={pending}
          onClick={() => {
            if (confirm(`Remove ${label} from the team?`)) act(() => removeMember(teamId, userId), "Member removed");
          }}
        >
          Remove
        </Button>
      )}
    </div>
  );
}

function importMessage(status: string | null | undefined, repo: string, error?: string | null) {
  switch (status) {
    case "imported":
    case "unchanged":
      return "Service added, dependencies imported";
    case "no_manifest":
      return "Service added, but no supported lockfile or manifest was found there. Push one to import its dependencies";
    case "not_installed":
      return `Service added. Install the DephGraph GitHub App on ${repo} to import dependencies`;
    case "failed":
      return error
        ? `Service added. The import failed: ${error}. Fix it and push again`
        : "Service added. The import failed and will retry on the next push";
    default:
      return "Service added";
  }
}

/** A missing import has a reason and a next step, so that warning stays until dismissed. */
export function toastImport(status: string | null | undefined, repo: string, error?: string | null) {
  const message = importMessage(status, repo, error);
  if (status === "no_manifest" || status === "not_installed" || status === "failed") toast.warning(message, { duration: Infinity, closeButton: true });
  else toast.success(message);
}

export function AddServiceForm({ teams }: { teams: { team_id: number; name: string }[] }) {
  const { pending, act } = useAction();
  return (
    <form
      className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const f = new FormData(form);
        const repo = String(f.get("repo"));
        act(
          () => addService(Number(f.get("team")), repo, String(f.get("name")), String(f.get("root"))),
          (v) => {
            const done = v as { import_status?: string | null; import_error?: string | null };
            toastImport(done.import_status, repo, done.import_error);
          },
          () => form.reset(),
        );
      }}
    >
      <label className="flex flex-col gap-1.5 text-sm text-fg2">
        Team
        <Select name="team" className="sm:w-48">
          {teams.map((t) => (
            <option key={t.team_id} value={t.team_id}>
              {t.name}
            </option>
          ))}
        </Select>
      </label>
      <label className="flex flex-col gap-1.5 text-sm text-fg2">
        GitHub repository URL
        <Input name="repo" required placeholder="https://github.com/owner/repo" className="sm:w-80" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm text-fg2">
        Directory (monorepo)
        <Input name="root" placeholder="optional, e.g. apps/api" className="sm:w-48" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm text-fg2">
        Name
        <Input name="name" placeholder="optional" className="sm:w-40" />
      </label>
      <Button type="submit" disabled={pending}>
        Add service
      </Button>
      {pending && (
        <div className="basis-full">
          <MascotBusy>Reading the lockfile and checking every package…</MascotBusy>
        </div>
      )}
    </form>
  );
}

export function TokenForm({ serviceId }: { serviceId: number }) {
  const { pending, act } = useAction();
  const [secret, setSecret] = useState("");
  return (
    <div className="space-y-3">
      <form
        className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const name = String(new FormData(form).get("name"));
          act(
            () => createToken(serviceId, name),
            "Token created",
            (v) => {
              setSecret((v as { token: string }).token);
              form.reset();
            },
          );
        }}
      >
        <label className="flex flex-col sm:min-w-[14rem] sm:flex-1 gap-1.5 text-sm text-fg2">
          Token name
          <Input name="name" required maxLength={80} placeholder="e.g. production collector" className="w-full" />
        </label>
        <Button type="submit" variant="outline" disabled={pending}>
          Create token
        </Button>
      </form>
      {secret && (
        <p role="status" className="break-all rounded-lg border border-line bg-raised p-3 font-mono text-xs">
          Copy it now, it is shown once: {secret}
        </p>
      )}
    </div>
  );
}

export function RevokeToken({ serviceId, tokenId, name }: { serviceId: number; tokenId: number; name: string }) {
  const { pending, act } = useAction();
  return (
    <Button
      variant="ghost"
      size="sm"
      aria-label={`Revoke ${name}`}
      disabled={pending}
      onClick={() => {
        if (confirm(`Revoke ${name}? Collectors using it stop sending data.`)) act(() => revokeToken(serviceId, tokenId), "Token revoked");
      }}
    >
      Revoke
    </Button>
  );
}
