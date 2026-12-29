import { ClusterMap } from "@/components/charts/ClusterMap";
import { Mascot } from "@/components/mascot/Mascot";
import { Recompute } from "@/components/settings/Recompute";
import { api } from "@/lib/api";
import type { Cluster, ClusterRedundancy } from "@/lib/types";

export default async function ClustersPage() {
  const [clusters, redundancy] = await Promise.all([
    api<Cluster[]>("/clusters"),
    api<ClusterRedundancy[]>("/clusters/redundancy"),
  ]);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1>Clusters</h1>
        <Recompute />
      </div>
      <p className="mt-2 text-fg2">
        Clusters group packages that do similar jobs. Pick a cluster to see which services use more than one of them.
      </p>
      {clusters.length === 0 ? (
        <div className="mt-6 flex items-center gap-5">
          <Mascot size={96} />
          <p className="max-w-[26em] text-fg2">No groups yet. They appear once there are enough packages to compare.</p>
        </div>
      ) : (
        <ClusterMap clusters={clusters} redundancy={redundancy} />
      )}
    </>
  );
}
