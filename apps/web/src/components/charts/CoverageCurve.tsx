import type { RemediationStep } from "@/lib/types";

const LABELLED = 12; // more columns than this and the figures would collide

// Cumulative share of the team's open vulnerabilities fixed after each upgrade, in plan order.
// The table below it carries the same figures, so the columns are one labelled image.
export function CoverageCurve({ steps }: { steps: RemediationStep[] }) {
  const labels = steps.length <= LABELLED;
  return (
    <div
      role="img"
      aria-label="Cumulative vulnerability coverage per remediation step"
      className="flex h-72 w-full items-end gap-1 rounded-2xl bg-raised p-4 sm:gap-2.5 sm:p-6"
    >
      {steps.map((s, i) => {
        const before = i ? steps[i - 1].cumulative_coverage_pct : 0;
        return (
          <div
            key={s.step}
            title={`${s.package}: ${s.cumulative_coverage_pct.toFixed(1)}% covered`}
            className="flex h-full min-w-0 flex-1 flex-col justify-end text-center text-xs"
          >
            {labels && <span className="mb-1.5 font-medium tabular-nums">{Math.round(s.cumulative_coverage_pct)}%</span>}
            <div className="flex min-h-0 flex-1 flex-col justify-end">
              <div
                className="flex min-h-[3px] flex-col overflow-hidden rounded-md bg-accent/25"
                style={{ height: `${s.cumulative_coverage_pct}%` }}
              >
                <div
                  className="bg-accent"
                  style={{ height: `${((s.cumulative_coverage_pct - before) / (s.cumulative_coverage_pct || 1)) * 100}%` }}
                />
              </div>
            </div>
            {labels && <span className="mt-2 hidden truncate text-fg2 sm:block">{s.package}</span>}
          </div>
        );
      })}
    </div>
  );
}
