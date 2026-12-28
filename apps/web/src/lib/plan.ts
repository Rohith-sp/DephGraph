import type { RemediationStep } from "@/lib/types";

/** Findings the plan is measured against: everything open in the team, fixable or not. */
export const planTotal = (steps: RemediationStep[]): number => steps[0]?.total_findings ?? 0;

/** Changes when the upgrades do, not when one is ticked off. */
export const planKey = (steps: RemediationStep[]): string =>
  steps.map((s) => `${s.package_id} ${s.from_version} ${s.to_version}`).join();
