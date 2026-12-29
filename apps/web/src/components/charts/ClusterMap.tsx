"use client";

import { useState } from "react";
import { tab } from "@/components/ui/tabs";
import type { Cluster, ClusterMember, ClusterRedundancy } from "@/lib/types";

const W = 560;
const H = 420;
const PAD = 40;

type Placed = ClusterMember & { x: number; y: number };
const placed = (m: ClusterMember): m is Placed => m.x != null && m.y != null;

const ACRONYMS = new Set(["http", "sql", "orm", "cli", "json", "yaml", "xml", "css", "api", "tls", "ssl", "aws"]);
/** Stored labels are the group's three top words ("time / date / zone"): the first one names it. */
const title = (label: string) => {
  const first = label.split(" / ")[0];
  if (ACRONYMS.has(first.toLowerCase())) return first.toUpperCase();
  return first[0].toUpperCase() + first.slice(1);
};

const scale = (values: number[], size: number) => {
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
  return (v: number) => PAD + ((v - min) / span) * (size - PAD * 2);
};

export function ClusterMap({ clusters, redundancy }: { clusters: Cluster[]; redundancy: ClusterRedundancy[] }) {
  // Open on the group most services carry twice: that is what there is to clean up.
  const uses = (c: Cluster) => redundancy.filter((r) => r.cluster_id === c.cluster_id);
  const [picked, setPicked] = useState(() => [...clusters].sort((a, b) => uses(b).length - uses(a).length)[0].cluster_id);
  const group = clusters.find((c) => c.cluster_id === picked) ?? clusters[0];
  const active = group.cluster_id;
  const duplicates = uses(group);
  const points = clusters.flatMap((c) => c.members.filter(placed).map((m) => ({ ...m, cluster: c.cluster_id })));
  const x = scale(points.map((p) => p.x), W);
  const y = scale(points.map((p) => p.y), H);
  return (
    <>
      <div role="group" aria-label="Groups" className="mt-[18px] flex flex-wrap gap-1.5">
        {clusters.map((c) => (
          <button key={c.cluster_id} type="button" aria-pressed={c.cluster_id === active} title={c.keywords.join(", ")} className={tab(c.cluster_id === active)} onClick={() => setPicked(c.cluster_id)}>
            {c.label.split(" / ").slice(0, 2).map((w, i) => (i ? w : title(w))).join(" / ")} ({c.member_count})
          </button>
        ))}
      </div>
      <div className="mt-[18px] grid gap-x-12 gap-y-8 lg:grid-cols-2">
        <div className="self-start rounded-xl border border-[#d5deed] px-[22px] py-5">
          {points.length > 0 ? (
            <>
              <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Map of packages grouped by what they do" className="w-full">
                {points
                  .sort((a, b) => Number(a.cluster === active) - Number(b.cluster === active))
                  .map((p) => {
                    const on = p.cluster === active;
                    return (
                      <circle
                        key={p.package_id}
                        cx={x(p.x)}
                        cy={H - y(p.y)}
                        r={on ? 10 : 7}
                        onClick={() => setPicked(p.cluster)}
                        className={on ? "cursor-pointer fill-accent" : "cursor-pointer fill-[#c3d3f5] transition-[fill] hover:fill-[#9db7ef]"}
                      >
                        <title>{`${p.name} (${p.ecosystem})`}</title>
                      </circle>
                    );
                  })}
              </svg>
              <p className="mt-2 text-xs text-fg2">
                Each dot is a package. Dots close together do similar jobs; the axes have no units. Dark dots are the group you
                picked. Press a dot to pick its group.
              </p>
            </>
          ) : (
            <p className="text-fg2">
              {clusters.some((c) => !c.embeddings_available)
                ? "The map is unavailable: the embedding store could not be reached."
                : "The map appears after the next grouping run."}
            </p>
          )}
        </div>
        <section aria-labelledby="group-h">
          <h2 id="group-h">
            {title(group.label)}: {group.member_count} packages
          </h2>
          {group.keywords.length > 0 && <p className="mt-1.5 text-fg2">Common words: {group.keywords.join(", ")}</p>}
          <p className="mb-4 mt-1.5">{group.members.map((m) => m.name).join(", ")}</p>
          <h3 className="mb-1.5 font-semibold">Services using two or more of these</h3>
          <ul aria-label="Services using two or more of these">
            {duplicates.map((r) => (
              <li key={r.service_id} className="grid gap-x-4 border-t border-line py-[11px] sm:grid-cols-[minmax(0,12em)_1fr]">
                <span className="break-words">{r.service_name}</span>
                <span className="text-fg2">{r.packages.join(", ")}</span>
              </li>
            ))}
            {duplicates.length === 0 && <li className="border-t border-line py-[11px] text-fg2">No service carries two of these.</li>}
          </ul>
        </section>
      </div>
    </>
  );
}
