"use client";

import { Fragment, useState, useTransition } from "react";
import { toast } from "sonner";
import { openFixPr, openServiceFixPr, savePlan, setActionStatus } from "@/app/actions";
import { Button } from "@/components/ui/button";
import type { ActionStatus, RemediationStep } from "@/lib/types";
import { cn } from "@/lib/utils";

interface Row {
  step: RemediationStep;
  saved: { plan: number; seq: number; status: ActionStatus } | null; // its place in the team's saved plan
}

const FIRST = 10; // steps before "Show all"

const focus = (el: HTMLElement | null) => el?.focus(); // stable, so it runs once per mount

function opened(r: { created: boolean; needs_lockfile: boolean }, extra = "") {
  if (!r.created) return void toast.success("This pull request was already open");
  const note = r.needs_lockfile && "Update the lockfile on its branch before you merge.";
  const message = ["Pull request opened.", note, extra].filter(Boolean).join(" ");
  if (note || extra) toast.warning(message);
  else toast.success("Pull request opened");
}

/** One button per service whose own manifest can be edited; a link once there is a pull request. */
function FixPrs({ step }: { step: RemediationStep }) {
  const [busy, setBusy] = useState<number | null>(null);
  const targets = step.targets.filter((t) => t.can_open_pr);
  if (targets.length === 0) return null;
  const open = async (id: number) => {
    setBusy(id);
    const r = await openFixPr(id, step.package_id);
    setBusy(null);
    if (!r.ok) return void toast.error(r.error);
    opened(r.value);
  };
  return (
    <div className="order-last col-span-full flex flex-wrap gap-2">
      {targets.map((t) =>
        t.pr_url && t.pr_state !== "CLOSED" ? (
          <a key={t.service_id} href={t.pr_url} target="_blank" rel="noreferrer" className="inline-flex h-10 items-center text-sm font-medium text-accent underline underline-offset-[3px]">
            {t.pr_state === "MERGED" ? "Merged" : "View pull request"} for {t.name}
          </a>
        ) : (
          <Button key={t.service_id} size="sm" variant="outline" disabled={busy !== null || step.to_version_vulns.length > 0} aria-label={`Open fix PR: ${step.package} in ${t.name}`} onClick={() => open(t.service_id)}>
            {busy === t.service_id ? "Opening…" : `Open fix PR in ${t.name}`}
          </Button>
        ),
      )}
    </div>
  );
}

/** "Fix all" for every service with two or more packages that can be raised, after a confirmation. */
function FixAllBar({ steps }: { steps: RemediationStep[] }) {
  const [asking, setAsking] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const services = new Map<number, { name: string; steps: RemediationStep[] }>();
  for (const step of steps)
    for (const t of step.targets) {
      // As the API: a package with an open or merged pull request is left out.
      if (!t.can_open_pr || step.to_version_vulns.length > 0 || (t.pr_state && t.pr_state !== "CLOSED")) continue;
      const found = services.get(t.service_id) ?? { name: t.name, steps: [] };
      found.steps.push(step);
      services.set(t.service_id, found);
    }
  const offered = [...services].filter(([, s]) => s.steps.length >= 2);
  if (offered.length === 0) return null;
  const chosen = offered.find(([id]) => id === asking);

  const fix = async (id: number) => {
    setBusy(true);
    const r = await openServiceFixPr(id);
    setBusy(false);
    if (!r.ok) return void toast.error(r.error);
    setAsking(null);
    const n = r.value.skipped.length;
    opened(r.value, n > 0 ? `${n} ${n === 1 ? "package was" : "packages were"} left out; the pull request says why.` : "");
  };
  return (
    <div className="mt-6">
      <div className="flex flex-wrap gap-2">
        {offered.map(([id, s]) => (
          <Button key={id} size="sm" variant="outline" id={`fix-all-${id}`} disabled={busy} aria-expanded={asking === id} aria-controls={asking === id ? "fix-all-confirm" : undefined} onClick={() => setAsking(asking === id ? null : id)}>
            Fix all in {s.name}
          </Button>
        ))}
      </div>
      {chosen && (
        <div key={chosen[0]} id="fix-all-confirm" ref={focus} tabIndex={-1} role="group" aria-label={`Confirm: fix all in ${chosen[1].name}`} className="mt-3 rounded border border-line p-4">
          <p className="font-semibold">One pull request in {chosen[1].name} with these upgrades:</p>
          <ul className="my-2 list-disc pl-5">
            {chosen[1].steps.map((step) => (
              <li key={step.package_id} className="break-words">
                {step.package} {step.from_version} to {step.to_version}
              </li>
            ))}
          </ul>
          <p className="mb-3 max-w-[75ch] text-xs text-fg2">Packages that cannot be raised safely are left out and listed in the pull request.</p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => fix(chosen[0])}>
              {busy ? "Opening…" : "Open pull request"}
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => {
                document.getElementById(`fix-all-${chosen[0]}`)?.focus();
                setAsking(null);
              }}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

/** The upgrades in order. Each bar shows what earlier steps fixed (pale) and what this one adds. */
export function Plan({ teamId, steps, total, canFix, filtered }: { teamId: number; steps: RemediationStep[]; total: number; canFix: boolean; filtered: boolean }) {
  const [rows, setRows] = useState<Row[]>(
    steps.map((step) => ({
      step,
      saved:
        step.plan_id != null && step.action_seq != null
          ? { plan: step.plan_id, seq: step.action_seq, status: step.action_status ?? "PENDING" }
          : null,
    })),
  );
  const [pending, start] = useTransition();
  const [all, setAll] = useState(false);
  // Pull request state comes from the latest server render, not from the rows kept in state.
  const fresh = (step: RemediationStep) => steps.find((s) => s.package_id === step.package_id) ?? step;
  const tracked = rows.filter((r) => r.saved);
  const done = tracked.filter((r) => r.saved!.status === "DONE").length;

  const save = () =>
    start(async () => {
      const r = await savePlan(teamId);
      if (!r.ok) return void toast.error(r.error);
      const { plan_id, actions } = r.value;
      // The server plans again when it saves, so its steps can differ from the ones shown: match by
      // upgrade, never by position. If they do differ, the refreshed page replaces this list.
      setRows((prev) =>
        prev.map(({ step }) => {
          const a = actions.find((x) => x.description?.startsWith(`Upgrade ${step.package} ${step.from_version} -> `));
          return { step, saved: a ? { plan: plan_id, seq: a.action_seq, status: a.status } : null };
        }),
      );
      toast.success("Plan saved");
    });

  const mark = ({ plan, seq }: NonNullable<Row["saved"]>, status: ActionStatus) =>
    start(async () => {
      const r = await setActionStatus(plan, seq, status);
      if (!r.ok) return void toast.error(r.error);
      setRows((prev) => prev.map((row) => (row.saved?.seq === seq ? { ...row, saved: { ...row.saved, status: r.value.status } } : row)));
    });

  const share = (n: number) => `${(n / total) * 100}%`;
  return (
    <>
      {canFix && <FixAllBar steps={steps} />}
      <ol aria-label="Upgrades" className="mb-6 mt-6">
        {(all ? rows : rows.slice(0, FIRST)).map(({ step, saved }, i) => {
          const before = rows.slice(0, i).reduce((n, r) => n + r.step.new_coverage, 0);
          const fixed = before + step.new_coverage;
          const isDone = saved?.status === "DONE";
          return (
            <li
              key={step.step}
              // "Show all" goes away when pressed: focus moves to the first row it revealed.
              ref={i === FIRST ? focus : undefined}
              tabIndex={i === FIRST ? -1 : undefined}
              className={cn(
                "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-2 border-t border-line py-4 md:grid-cols-[minmax(0,26rem)_minmax(0,1fr)_11rem]",
                tracked.length > 0 && "md:grid-cols-[minmax(0,26rem)_minmax(0,1fr)_11rem_7rem]",
              )}
            >
              <div className="min-w-0">
                <p className={cn("break-words font-semibold", isDone && "text-fg2 line-through")}>Upgrade {step.package}</p>
                {step.description && (
                  <p title={step.description} className="line-clamp-1 break-words text-xs text-fg2">
                    {step.description}
                  </p>
                )}
                <p className="break-words text-xs text-fg2">
                  {step.from_version} to {step.to_version}
                  {step.to_version_vulns.length > 0 ? ` (still has ${step.to_version_vulns.join(", ")})` : !step.to_version_checked && " (not checked)"}, clears {step.new_coverage} {step.new_coverage === 1 ? "finding" : "findings"} in{" "}
                  {step.services_affected.map((s, j) => (
                    // The separator stays outside the span so the line can still break between names.
                    <Fragment key={s}>
                      {j > 0 && ", "}
                      <span className="whitespace-nowrap">{s}</span>
                    </Fragment>
                  ))}
                </p>
                <details className="text-xs text-fg2">
                  <summary className="w-fit cursor-pointer underline-offset-[3px] hover:underline">
                    {step.vulns_fixed.length} {step.vulns_fixed.length === 1 ? "vulnerability" : "vulnerabilities"}
                  </summary>
                  <span className="break-words">{step.vulns_fixed.join(", ")}</span>
                </details>
              </div>
              <div aria-hidden className="order-last col-span-2 flex h-[18px] overflow-hidden rounded bg-raised md:order-none md:col-span-1">
                <div className="bg-[#b8caf6]" style={{ width: share(before) }} />
                <div className="bg-accent" style={{ width: share(step.new_coverage) }} />
              </div>
              <span className="whitespace-nowrap text-right tabular-nums">
                {fixed} of {total} cleared
                <span className="block text-xs text-fg2">
                  {i === 0 ? "by this step" : `by steps 1–${i + 1}`}, {Math.round(step.cumulative_coverage_pct)}%
                </span>
              </span>
              {saved && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={pending}
                  className="justify-self-start max-md:order-last md:justify-self-end"
                  aria-label={`${isDone ? "Undo" : "Mark done"}: upgrade ${step.package}`}
                  onClick={() => mark(saved, isDone ? "PENDING" : "DONE")}
                >
                  {isDone ? "Undo" : "Mark done"}
                </Button>
              )}
              {canFix && <FixPrs step={fresh(step)} />}
            </li>
          );
        })}
      </ol>
      {!all && rows.length > FIRST && (
        <Button variant="outline" className="mb-6" onClick={() => setAll(true)}>
          Show all {rows.length}
        </Button>
      )}
      {/* A saved plan covers the whole team, so it is not offered for one service. */}
      {!filtered && <div className="flex flex-wrap items-center gap-4">
        <Button onClick={save} disabled={pending} variant={tracked.length ? "outline" : "default"}>
          {tracked.length ? "Start a new plan" : "Save plan"}
        </Button>
        <p role="status" className="text-fg2">
          {tracked.length > 0 ? `${done} of ${tracked.length} upgrades done. Starting a new plan clears these ticks.` : "Save it to tick upgrades off as you go."}
        </p>
      </div>}
    </>
  );
}
