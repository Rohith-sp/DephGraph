import Link from "next/link";
import { Suspense } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Mascot } from "@/components/mascot/Mascot";
import { AddService } from "@/components/settings/AddService";
import { AddServiceToggle } from "@/components/settings/AddServiceToggle";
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
  return (
    <>
      {adminTeams.length > 0 ? (
        <AddServiceToggle startOpen={services.length === 0 || add !== undefined}>
          <Suspense fallback={<Skeleton className="h-56 w-full animate-pulse rounded-2xl" />}>
            <AddService teams={adminTeams} services={services} />
          </Suspense>
        </AddServiceToggle>
      ) : (
        <PageHeader title="Services" />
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
                </TD>
                <TD className="hidden md:table-cell">{s.team_name}</TD>
                <TD className="hidden md:table-cell">{languageName(s.language) ?? <span className="text-fg2">No packages yet</span>}</TD>
                <TD className="hidden text-right md:table-cell">{s.package_count}</TD>
                <TD className="text-right">{s.vuln_count}</TD>
                <TD className="hidden text-right md:table-cell">{s.critical_count}</TD>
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
