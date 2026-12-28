"use client";

import { CartesianGrid, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis } from "recharts";
import { useState } from "react";
import type { Cluster, ClusterMember } from "@/lib/types";
import { cn } from "@/lib/utils";

// Categorical hues readable on white; none reuses a severity colour.
const PALETTE = ["#1d4ed8", "#0e8aa8", "#15803d", "#8a7420", "#64748b", "#7c4fc4"];
export const clusterColor = (id: number) => PALETTE[id % PALETTE.length];

type Point = ClusterMember & { x: number; y: number };
const placed = (m: ClusterMember): m is Point => m.x != null && m.y != null;

export function ClusterScatter({ clusters }: { clusters: Cluster[] }) {
  const [picked, setPicked] = useState<number | null>(null);
  const series = clusters.map((c) => ({ ...c, points: c.members.filter(placed) }));
  const hasPoints = series.some((c) => c.points.length > 0);
  return (
    <div className="space-y-4">
      {hasPoints ? (
        <div
          role="img"
          aria-label="Package clusters, 2D projection"
          className="h-[420px] w-full rounded-2xl bg-raised p-4"
        >
          <ResponsiveContainer>
            <ScatterChart>
              <CartesianGrid stroke="rgb(var(--fg) / 0.08)" />
              <XAxis type="number" dataKey="x" name="x" hide />
              <YAxis type="number" dataKey="y" name="y" hide />
              <Tooltip
                cursor={{ stroke: "rgb(var(--fg) / 0.16)", strokeDasharray: "3 3" }}
                content={({ payload }) => {
                  const p = payload?.[0]?.payload as ClusterMember | undefined;
                  return p ? (
                    <div className="rounded-lg border border-line-strong bg-card px-3 py-2 text-xs">
                      {p.name} <span className="text-fg2">{p.ecosystem}</span>
                    </div>
                  ) : null;
                }}
              />
              {series.map((c) => (
                <Scatter
                  key={c.cluster_id}
                  name={c.label}
                  data={c.points}
                  fill={clusterColor(c.cluster_id)}
                  fillOpacity={picked === null || picked === c.cluster_id ? 1 : 0.15}
                  isAnimationActive={false}
                />
              ))}
            </ScatterChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="rounded-xl border border-dashed border-line-strong p-5 text-fg2">
          {clusters.some((c) => !c.embeddings_available)
            ? "Cluster coordinates are unavailable: the embedding store could not be reached."
            : "No 2D projection has been computed for these clusters yet."}
        </p>
      )}
      <ul aria-label="Cluster legend" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {clusters.map((c) => (
          <li key={c.cluster_id}>
            <button
              type="button"
              aria-pressed={picked === c.cluster_id}
              onClick={() => setPicked(picked === c.cluster_id ? null : c.cluster_id)}
              className={cn(
                "flex w-full items-start gap-2.5 rounded-lg p-2.5 text-left transition-colors hover:bg-raised",
                picked === c.cluster_id && "bg-raised",
              )}
            >
              <span
                aria-hidden
                className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full"
                style={{ background: clusterColor(c.cluster_id) }}
              />
              <span className="min-w-0">
                <span className="font-medium">{c.label}</span> <span className="text-fg2">{c.member_count}</span>
                {c.keywords.length > 0 && <span className="block text-xs text-fg2">{c.keywords.join(", ")}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
