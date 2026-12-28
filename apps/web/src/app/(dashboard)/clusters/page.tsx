import { ClusterMap } from "@/components/charts/ClusterMap";
import { Mascot } from "@/components/mascot/Mascot";
import { api } from "@/lib/api";
import type { Cluster, ClusterRedundancy } from "@/lib/types";

export default async function ClustersPage() {
  const [clusters, redundancy] = await Promise.all([
    api<Cluster[]>("/clusters"),
    api<ClusterRedundancy[]>("/clusters/redundancy"),
  ]);
  return (
    <>
      <h1>Clusters</h1>
      <p className="mt-2 text-fg2">
        Packages that do similar jobs sit close together. Pick a group to see where a service carries more than one.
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
