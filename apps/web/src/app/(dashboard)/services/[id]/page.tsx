import Link from "next/link";
import { notFound } from "next/navigation";
import { DependencyTree } from "@/components/graph/DependencyTree";
import { PageHeader } from "@/components/layout/PageHeader";
import { RevokeToken, TokenForm } from "@/components/settings/Forms";
import { ServiceActions } from "@/components/settings/ServiceActions";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { languageName } from "@/lib/language";
import type { PrunablePackage, ServiceGraph, ServiceRisks, ServiceToken, Verdict } from "@/lib/types";

const row = "flex items-center justify-between gap-4 border-t border-line py-2.5";

/** Packages a collector reported on that were never loaded, vulnerable ones first. */
function NotRunning({ prunable, graph }: { prunable: PrunablePackage[]; graph: ServiceGraph }) {
  const nodes = new Map(graph.nodes.map((n) => [n.id, n]));
  const rows = prunable
    .map((p) => ({ ...p, node: nodes.get(`${p.package_id}@${p.version}`) }))
    .sort((a, b) => (b.node?.max_cvss ?? 0) - (a.node?.max_cvss ?? 0) || a.name.localeCompare(b.name));
  if (rows.length === 0)
    return (
      <p className="mt-1 text-fg2">
        {graph.nodes.some((n) => n.running != null)
          ? "Every package the collector reported on was seen running."
          : "No runtime data yet. A Python or Node collector reports which packages your service really loads."}
      </p>
    );
  return (
    <>
      <p className="mb-3 mt-1 text-fg2 lg:min-h-12">
        {rows.length} {rows.length === 1 ? "package" : "packages"}. Check imports before you remove any of these.
      </p>
      <ul className="max-h-[430px] overflow-y-auto pb-8 pr-1 [mask-image:linear-gradient(to_bottom,black_calc(100%-2rem),transparent)]">
        {rows.map((r) => (
          <li key={`${r.package_id}@${r.version}`} className={row}>
            <span className="break-words">
              {r.name} {r.version}
              <span className="block text-xs text-fg2">
                {r.ecosystem}, not loaded in production{r.node?.vuln_count ? " · vulnerable" : ""}
              </span>
            </span>
            <span className="shrink-0 text-fg2">{r.node?.is_direct ? "Installed" : "Came along"}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

function Upkeep({ risks }: { risks: ServiceRisks }) {
  return (
    <>
      <p className="mb-3 mt-1 text-fg2 lg:min-h-12">Copyleft licences, and packages whose maintainers have gone quiet (higher risk = quieter for longer).</p>
      {risks.licences.length + risks.abandoned.length === 0 ? (
        <p className={row}>Nothing to watch here.</p>
      ) : (
        <ul className="max-h-[430px] overflow-y-auto pb-8 pr-1 [mask-image:linear-gradient(to_bottom,black_calc(100%-2rem),transparent)]">
          {risks.licences.map((l) => (
            <li key={`l ${l.name}@${l.version}`} className={row}>
              <span className="break-all">
                {l.name} {l.version}
                <span className="block text-xs text-fg2">{l.is_direct ? "Installed" : "Came along"}</span>
              </span>
              <Badge variant="unscored">{l.licence}</Badge>
            </li>
          ))}
          {risks.abandoned.map((a) => (
            <li key={`a ${a.name}@${a.version}`} className={row}>
              <span className="break-all">
                {a.name} {a.version}
              </span>
              <span className="shrink-0 text-fg2">Abandonment risk {a.score}/100</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

const VERDICT = { BLOCK: ["critical", "Block"], ADVISORY: ["medium", "Warning"], PASS: ["default", "Pass"] } as const;

function PullRequests({ verdicts }: { verdicts: Verdict[] }) {
  return (
    <>
      <p className="mb-3 mt-1 text-fg2 lg:min-h-12">New packages are checked when a pull request adds them.</p>
      {verdicts.length === 0 ? (
        <p className={row}>No pull request has added a package yet.</p>
      ) : (
        <ul className="max-h-[430px] overflow-y-auto pr-1">
          {verdicts.map((v) => (
            <li key={`${v.pr_number} ${v.dep_name}`} className={row}>
              <span className="min-w-0 break-words">
                {v.dep_name} <span className="text-fg2">in #{v.pr_number}</span>
                <span className="block text-xs text-fg2">
                  {v.decided_at.slice(0, 10)}
                  {v.reasoning && `: ${v.reasoning}`}
                </span>
              </span>
              <Badge variant={VERDICT[v.verdict][0]} className="shrink-0">
                {VERDICT[v.verdict][1]}
              </Badge>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

export default async function ServiceDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  const [graph, prunable, risks, verdicts, tokens] = await Promise.all([
    api<ServiceGraph>(`/services/${id}/graph`),
    api<PrunablePackage[]>(`/services/${id}/prunable`),
    api<ServiceRisks>(`/services/${id}/risks`),
    api<Verdict[]>(`/pr-gate/verdicts/${id}`),
    // Only team admins may list tokens (403 for everyone else): no section for them.
    api<ServiceToken[]>(`/services/${id}/tokens`).catch((e) => {
      if (e instanceof ApiError && e.status === 403) return null;
      throw e;
    }),
  ]).catch((e) => {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  });
  const { service } = graph;
  return (
    <>
      <PageHeader
        crumb={
          <>
            <Link href="/services" className="underline underline-offset-[3px]">
              Services
            </Link>{" "}
            / {service.name}
          </>
        }
        title={service.name}
        description={
          <>
            {[service.team_name, languageName(service.language)].filter(Boolean).join(", ")}. Packages in its latest production
            deployment.{" "}
            <Link href={`/vulnerabilities?service=${service.service_id}`} className="underline underline-offset-[3px]">
              See its open vulnerabilities
            </Link>
          </>
        }
        actions={
          <>
            {graph.nodes.length > 0 && (
              <a href={`/services/${service.service_id}/sbom`} download className={buttonVariants({ size: "sm", variant: "outline" })}>
                Download SBOM
              </a>
            )}
            <ServiceActions serviceId={service.service_id} name={service.name} admin={tokens !== null} />
          </>
        }
      />
      {graph.truncated && (
        <p role="status" className="mb-4 rounded-xl bg-med/20 p-3">
          Partial graph: the dependency tree was cut at the depth limit, so deeper packages and their vulnerabilities are
          not shown.
        </p>
      )}
      <DependencyTree key={service.service_id} graph={graph} />
      <div className="mt-10 grid gap-x-12 gap-y-10 lg:grid-cols-2">
        <section aria-labelledby="idle-h">
          <h2 id="idle-h">Not seen running</h2>
          <NotRunning prunable={prunable} graph={graph} />
        </section>
        <section aria-labelledby="upkeep-h">
          <h2 id="upkeep-h">Licences and upkeep</h2>
          <Upkeep risks={risks} />
        </section>
        <section aria-labelledby="pr-h">
          <h2 id="pr-h">Pull request checks</h2>
          <PullRequests verdicts={verdicts} />
        </section>
        {tokens && (
          <section aria-labelledby="tokens-h">
            <h2 id="tokens-h">Ingest tokens</h2>
            <p className="mb-3 mt-1 text-fg2 lg:min-h-12">
              Collectors and CI send data for {service.name} with <code className="whitespace-nowrap text-sm">Authorization: Bearer &lt;token&gt;</code>.
            </p>
            {tokens.length > 0 && (
              <ul aria-label="Ingest tokens" className="mb-4">
                {tokens.map((t) => (
                  <li key={t.token_id} className={row}>
                    <span className="min-w-0 break-words">
                      {t.name}
                      <span className="block text-xs text-fg2">
                        {t.last_used_at ? `Last used ${t.last_used_at.slice(0, 16).replace("T", " ")} UTC` : "Never used"}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2 text-fg2">
                      {t.revoked_at ? "Revoked" : "Active"}
                      {!t.revoked_at && <RevokeToken serviceId={service.service_id} tokenId={t.token_id} name={t.name} />}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <TokenForm serviceId={service.service_id} />
          </section>
        )}
      </div>
    </>
  );
}
