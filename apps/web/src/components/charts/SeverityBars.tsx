import { SEVERITIES, sevColor } from "@/lib/severity";
import type { Severity } from "@/lib/types";

export function SeverityBars({ counts }: { counts: Record<Severity, number> }) {
  const data = SEVERITIES.map((s) => ({ name: s[0] + s.slice(1).toLowerCase(), severity: s, value: counts[s] ?? 0 }));
  const max = Math.max(...data.map((d) => d.value));
  if (max === 0) return <p className="text-fg2">No open vulnerabilities.</p>;
  return (
    <div role="img" aria-label={data.map((d) => `${d.name}: ${d.value}`).join(", ")} className="space-y-4">
      {data.map((d) => (
        <div key={d.name} className="flex items-center gap-3">
          <span className="w-16 shrink-0 text-fg2">{d.name}</span>
          <div className="min-w-0 flex-1">
            <div className="h-7 rounded-md" style={{ width: `${(d.value / max) * 100}%`, background: sevColor(d.severity) }} />
          </div>
          <span className="w-8 shrink-0 text-right tabular-nums">{d.value}</span>
        </div>
      ))}
    </div>
  );
}
