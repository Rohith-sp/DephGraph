import type { Severity, Vulnerability } from "@/lib/types";

export const SEVERITIES: Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNSCORED"];

/** The API's severity field, with "not scored" as a value of its own. */
export const bandOf = (s: Vulnerability["severity"]): Severity => (s && s !== "NONE" ? s : "UNSCORED");

export const severityName = (s: Severity) => s[0] + s.slice(1).toLowerCase();

const COLOR: Record<Severity, string> = {
  CRITICAL: "rgb(var(--crit))",
  HIGH: "rgb(var(--high))",
  MEDIUM: "rgb(var(--med))",
  LOW: "rgb(var(--low))",
  UNSCORED: "#c9d2e1",
};
export const sevColor = (s: Severity) => COLOR[s];
