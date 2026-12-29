"use client";

import { useState, useTransition } from "react";
import { toast } from "sonner";
import { Select } from "@/components/ui/select";
import type { AlertSettings as Settings, AlertSeverity } from "@/lib/types";
import { saveAlerts } from "./alert-actions";

const LEVELS: AlertSeverity[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

// GitHub Issue alerts for one team. Mount with `initial` from GET /teams/{id}/alerts; only team admins can edit.
export function AlertSettings({ teamId, initial }: { teamId: number; initial: Settings }) {
  const [settings, setSettings] = useState(initial);
  const [pending, start] = useTransition();

  const save = (patch: { enabled?: boolean; min_severity?: AlertSeverity }) =>
    start(async () => {
      const r = await saveAlerts(teamId, patch);
      if (!r.ok) return void toast.error(r.error);
      setSettings(r.value);
      toast.success("Alert settings saved");
    });

  const locked = pending || !settings.can_edit;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-4">
        <label className="flex items-start gap-2.5">
          <input
            type="checkbox"
            className="mt-0.5 h-5 w-5 shrink-0 accent-accent"
            checked={settings.enabled}
            disabled={locked}
            onChange={(e) => save({ enabled: e.target.checked })}
          />
          Open an issue when a new vulnerability reaches a service
        </label>
        <label className="flex items-center gap-2 text-sm text-fg2">
          Lowest severity
          <Select
            className="w-40"
            value={settings.min_severity}
            disabled={locked || !settings.enabled}
            onChange={(e) => save({ min_severity: e.target.value as AlertSeverity })}
          >
            {LEVELS.map((s) => (
              <option key={s} value={s}>
                {s[0] + s.slice(1).toLowerCase()}
              </option>
            ))}
          </Select>
        </label>
      </div>
      {!settings.can_edit && <p className="text-fg2">Only team admins can change alerts.</p>}
    </div>
  );
}
