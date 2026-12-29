import type { JobHealth } from "@/lib/types";

// `since` is " since <date>" when the job has succeeded before, else empty.
const jobs: Record<string, { name: string; effect: (since: string) => string }> = {
  "osv-sync": { name: "Daily vulnerability sync", effect: (since) => `New advisories${since} may not be shown yet.` },
  "maintainers-sync": { name: "Daily package details sync", effect: (since) => `Descriptions and maintainer activity may not have been updated${since}.` },
  cluster: { name: "Daily package grouping", effect: (since) => `Clusters may not include packages added${since}.` },
};

const absolute = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

function when(iso: string) {
  const hours = (Date.parse(iso) - Date.now()) / 3_600_000;
  const ago =
    hours > -1
      ? relative.format(Math.round(hours * 60), "minute")
      : hours > -48
        ? relative.format(Math.round(hours), "hour")
        : relative.format(Math.round(hours / 24), "day");
  return `${absolute.format(new Date(iso))} UTC (${ago})`;
}

export function JobStatus({ runs }: { runs: JobHealth[] | null }) {
  if (!runs) return <p className="py-2 text-sm text-fg2">Sync status is unavailable right now.</p>;
  return (
    <ul aria-label="Scheduled jobs" className="text-sm">
      {runs.map((r) => {
        const { name, effect } = jobs[r.job] ?? { name: r.job, effect: (since: string) => `Data may be out of date${since}.` };
        const since = r.last_success_at ? ` since ${absolute.format(new Date(r.last_success_at))} UTC` : "";
        return (
          <li key={r.job} className="border-t border-line py-2">
            <p>
              {name}: {r.last_success_at ? `last succeeded ${when(r.last_success_at)}` : r.failed ? "no successful run recorded yet" : "Not run yet"}
            </p>
            {(r.failed || (r.stale && r.last_success_at)) && (
              <p className="mt-1 break-words text-crit">
                Warning:{" "}
                {r.failed && r.last_failure_at
                  ? `the last run failed ${when(r.last_failure_at)}${r.last_error ? ` with "${r.last_error}"` : ""}.`
                  : "no successful run in the last 26 hours."}{" "}
                {effect(since)}
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}
