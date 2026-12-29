"use server";

import { bad, mutate, type Result } from "@/lib/run";
import type { AlertSettings, AlertSeverity } from "@/lib/types";

const LEVELS: AlertSeverity[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

export async function saveAlerts(
  teamId: number,
  patch: { enabled?: boolean; min_severity?: AlertSeverity },
): Promise<Result<AlertSettings>> {
  if (!Number.isInteger(teamId) || (patch.min_severity && !LEVELS.includes(patch.min_severity))) return bad;
  return mutate<AlertSettings>(`/teams/${teamId}/alerts`, "PATCH", patch);
}
