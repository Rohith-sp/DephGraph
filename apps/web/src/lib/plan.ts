import type { RemediationStep } from "@/lib/types";

/** Findings the plan is measured against: the steps give a count and the share it represents. */
export function planTotal(steps: RemediationStep[]): number {
  const last = steps.at(-1);
  if (!last || last.cumulative_coverage_pct <= 0) return 0;
  const fixed = steps.reduce((n, s) => n + s.new_coverage, 0);
  return Math.round((fixed * 100) / last.cumulative_coverage_pct);
}
