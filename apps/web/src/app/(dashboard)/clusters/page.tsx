import { ClusterMap } from "@/components/charts/ClusterMap";
import { PageHeader } from "@/components/layout/PageHeader";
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
      <PageHeader
        title="Clusters"
        description="Clusters group packages that do similar jobs. Pick a cluster to see which services use more than one of them."
        actions={<Recompute />}
      />
      {clusters.length === 0 ? (
        <div className="flex items-center gap-5">
          <Mascot size={96} />
          <p className="max-w-[26em] text-fg2">No groups yet. They appear once there are enough packages to compare.</p>
        </div>
      ) : (
        <ClusterMap clusters={clusters} redundancy={redundancy} />
      )}
    </>
  );
}
