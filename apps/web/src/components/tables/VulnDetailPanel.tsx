import { X } from "lucide-react";
import Link from "next/link";
import { SeverityBadge } from "@/components/tables/VulnTable";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import type { VulnDetail } from "@/lib/types";

export function VulnDetailPanel({ vuln, closeHref }: { vuln: VulnDetail; closeHref: string }) {
  return (
    <aside aria-labelledby="vuln-h" className="self-start rounded-2xl bg-raised p-5 xl:sticky xl:top-6 xl:max-h-[calc(100vh-3rem)] xl:overflow-y-auto">
      <div className="flex items-start justify-between gap-3">
        <h2 id="vuln-h" className="text-xl leading-snug">
          {vuln.title ?? vuln.osv_id}
        </h2>
        <Link href={closeHref} scroll={false} aria-label="Close details" className={buttonVariants({ variant: "ghost", size: "icon" })}>
          <X aria-hidden strokeWidth={1.5} className="h-[18px] w-[18px]" />
        </Link>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2.5">
        <SeverityBadge severity={vuln.severity} />
        {vuln.cvss_score != null && <span>CVSS {vuln.cvss_score.toFixed(1)}</span>}
        <a
          href={`https://osv.dev/vulnerability/${encodeURIComponent(vuln.osv_id)}`}
          target="_blank"
          rel="noreferrer"
          className="underline underline-offset-4 hover:text-accent"
        >
          {vuln.osv_id}
        </a>
      </div>
      {vuln.summary && vuln.summary !== vuln.title && <p className="mt-4 text-fg2">{vuln.summary}</p>}
      {vuln.details && (
        <p className="mt-4 max-h-48 overflow-y-auto whitespace-pre-line break-words text-fg2" tabIndex={0}>
          {vuln.details}
        </p>
      )}
      <h3 className="mt-5 font-semibold">Affected packages</h3>
      <ul className="mt-2 divide-y divide-line">
        {vuln.affected.map((a) => (
          <li key={`${a.package_id}@${a.version}`} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-2.5">
            <span className="font-medium">
              {a.name} {a.version}
            </span>
            {a.fixed_in ? <Badge className="bg-card">Upgrade to {a.fixed_in}</Badge> : <span className="text-fg2">No fix yet</span>}
          </li>
        ))}
      </ul>
    </aside>
  );
}
