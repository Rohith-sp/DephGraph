import { Badge } from "@/components/ui/badge";
import { severityName } from "@/lib/severity";
import type { Severity } from "@/lib/types";

const VARIANT = { CRITICAL: "critical", HIGH: "high", MEDIUM: "medium", LOW: "low", UNSCORED: "unscored" } as const;

export const SeverityBadge = ({ severity, score }: { severity: Severity; score?: number | null }) => (
  <Badge variant={VARIANT[severity]}>
    {severityName(severity)}
    {score != null && ` ${score.toFixed(1)}`}
  </Badge>
);
