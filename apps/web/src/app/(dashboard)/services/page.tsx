import Link from "next/link";
import { Suspense } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Mascot } from "@/components/mascot/Mascot";
import { AddService } from "@/components/settings/AddService";
import { buttonVariants } from "@/components/ui/button";
import { SeverityBadge } from "@/components/ui/severity-badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, getMe } from "@/lib/api";
import { languageName } from "@/lib/language";
import { bandOf } from "@/lib/severity";
import type { Service } from "@/lib/types";

export const maxDuration = 300; // adding a service imports its repository inside the request

export default async function ServicesPage({ searchParams }: { searchParams: Promise<{ add?: string }> }) {
  const [services, me, { add }] = await Promise.all([api<Service[]>("/services"), getMe(), searchParams]);
  const adminTeams = me.teams.filter((t) => t.role === "admin");
  // The panel lists the user's GitHub repositories (many calls), so it is rendered only when asked for.
  const adding = adminTeams.length > 0 && (services.length === 0 || add !== undefined);
  return (
    <>
      <PageHeader
        title="Services"
        actions={
          adminTeams.length > 0 &&
          services.length > 0 && (
            <Link href={adding ? "/services" : "/services?add"} scroll={false} className={buttonVariants({ size: "sm", variant: adding ? "outline" : "default" })}>
              {adding ? "Close" : "Add service"}
            </Link>
          )
        }
      />
      {adding && (
        <div className="mb-8">
          <Suspense fallback={<Skeleton className="h-56 w-full animate-pulse rounded-2xl" />}>
            <AddService teams={adminTeams} services={services} />
          </Suspense>
        </div>
      )}
      {services.length === 0 ? (
        <div className="flex items-center gap-5 py-4">
          <Mascot size={96} />
          <p className="max-w-[26em] text-fg2">
            {adminTeams.length > 0
              ? "No services yet. Add a repository above and its packages show up here."
              : "No services yet. A team admin can add one."}
          </p>
        </div>
      ) : (
        <Table>
          <caption className="sr-only">Services</caption>
          <THead>
            <TR>
              <TH>Name</TH>
              <TH className="hidden md:table-cell">Team</TH>
              <TH className="hidden md:table-cell">Language</TH>
              <TH className="hidden text-right md:table-cell">Packages</TH>
              <TH className="text-right">Vulnerabilities</TH>
              <TH className="hidden text-right md:table-cell">Critical</TH>
              <TH>Worst</TH>
            </TR>
          </THead>
          <TBody>
            {services.map((s) => (
              <TR key={s.service_id}>
                <TD className="max-sm:whitespace-normal">
                  <Link href={`/services/${s.service_id}`} className="font-medium underline-offset-4 hover:text-accent hover:underline">
                    {s.name}
                  </Link>
                  {s.last_error && <p className="max-w-[34em] whitespace-normal break-words text-sm text-crit">Last import failed: {s.last_error}</p>}
                </TD>
                <TD className="hidden md:table-cell">{s.team_name}</TD>
                <TD className="hidden md:table-cell">{languageName(s.language) ?? <span className="text-fg2">No packages yet</span>}</TD>
                <TD className="hidden text-right md:table-cell">{s.package_count.toLocaleString("en-US")}</TD>
                <TD className="text-right">{s.vuln_count.toLocaleString("en-US")}</TD>
                <TD className="hidden text-right md:table-cell">{s.critical_count.toLocaleString("en-US")}</TD>
                <TD>
                  {s.package_count === 0 ? (
                    <span className="text-fg2">No packages</span>
                  ) : s.vuln_count > 0 ? (
                    <SeverityBadge severity={bandOf(s.worst_severity)} />
                  ) : (
                    <span className="text-fg2">None</span>
                  )}
                </TD>
              </TR>
            ))}
          </TBody>
        </Table>
      )}
    </>
  );
}
