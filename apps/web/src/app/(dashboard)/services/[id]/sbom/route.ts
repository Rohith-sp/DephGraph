import { api } from "@/lib/api";
import { download } from "@/lib/download";

/** CycloneDX bill of materials of the service, as a file. */
export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) return new Response("Not found", { status: 404 });
  return download(`service-${id}.cdx.json`, "application/vnd.cyclonedx+json", async () =>
    JSON.stringify(await api<unknown>(`/services/${id}/sbom`), null, 2),
  );
}
