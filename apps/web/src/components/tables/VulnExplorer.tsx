"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useOptimistic, useState, useTransition } from "react";
import { readAdvisory } from "@/app/actions";
import { MascotArt } from "@/components/mascot/MascotArt";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { SeverityBadge } from "@/components/ui/severity-badge";
import { tab, tabRow } from "@/components/ui/tabs";
import { bandOf, SEVERITIES, severityName } from "@/lib/severity";
import type { Advisory, Vulnerability, VulnerabilityPage } from "@/lib/types";
import { cn } from "@/lib/utils";
import { ECOSYSTEMS, ORDERS, parseVulnQuery, selectVulns, vulnHref, type Order, type VulnQuery } from "@/lib/vuln-query";

const ECOSYSTEM_NAMES: Record<(typeof ECOSYSTEMS)[number], string> = { pypi: "PyPI (Python)", npm: "npm (JavaScript)", go: "Go", cargo: "Cargo (Rust)" };

const FIRST = 10; // rows before "Show all"

const packages = (v: Vulnerability) => {
  const byName = new Map<string, string[]>();
  for (const h of v.hits) byName.set(h.name, [...(byName.get(h.name) ?? []), h.version]);
  return Array.from(byName, ([name, versions]) => `${name} ${versions.join(", ")}`).join("; ");
};

/** The advisory's own description, fetched when asked for. Mount with a key per vulnerability. */
function FullText({ id }: { id: number }) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();
  const load = () =>
    start(async () => {
      const r = await readAdvisory(id);
      const about = (a: Advisory) => [a.summary !== a.title && a.summary, a.details].filter(Boolean).join("\n\n");
      if (r.ok) setText(about(r.value) || "The advisory has no description.");
      else setError(r.error);
    });
  return text === null ? (
    <>
      <Button variant="outline" size="sm" className="mt-4" disabled={pending} onClick={load}>
        {pending ? "Loading…" : error ? "Try again" : "Read the advisory"}
      </Button>
      {error && !pending && (
        <p role="alert" className="mt-2 text-sm text-fg2">
          Could not load it: {error}
        </p>
      )}
    </>
  ) : (
    <p tabIndex={0} role="region" aria-label="Advisory text" className="mt-4 max-h-64 overflow-y-auto whitespace-pre-line break-words text-sm text-fg2">
      {text}
    </p>
  );
}

function Detail({ vuln }: { vuln: Vulnerability }) {
  const fixes = [...new Map(vuln.hits.map((h) => [`${h.name} ${h.fixed_in}`, h])).values()];
  const severalPackages = new Set(vuln.hits.map((h) => h.name)).size > 1;
  const described = [...new Map(vuln.hits.filter((h) => h.description).map((h) => [`${h.ecosystem} ${h.name}`, h])).values()];
  return (
    <>
      <SeverityBadge severity={bandOf(vuln.severity)} score={vuln.cvss_score} />
      <h2 className="mb-1 mt-3 break-words text-[22px]">{packages(vuln)}</h2>
      {described.map((h) => (
        <p key={`${h.ecosystem} ${h.name}`} className="mb-1 break-words text-sm text-fg2">
          {severalPackages && `${h.name}: `}
          {h.description}
        </p>
      ))}
      <p>{vuln.title ?? vuln.osv_id}</p>
      <dl className="mt-[18px] grid gap-3 [&_dd]:break-words [&_dt]:text-xs [&_dt]:text-fg2">
        <div>
          <dt>Upgrade to</dt>
          {fixes.map((h) => (
            <dd key={`${h.name} ${h.fixed_in}`} className="font-semibold">
              {severalPackages && `${h.name} `}
              {h.fixed_in ?? "No fixed version yet"}
            </dd>
          ))}
        </div>
        <div>
          <dt>Reaches</dt>
          <dd>
            {vuln.services.map((s, i) => (
              <span key={s.service_id}>
                {i > 0 && ", "}
                <Link href={`/services/${s.service_id}`} className="underline underline-offset-[3px] hover:text-accent">
                  {s.name}
                </Link>
              </span>
            ))}
          </dd>
        </div>
        {vuln.published_at && (
          <div>
            <dt>Published</dt>
            <dd>{vuln.published_at.slice(0, 10)}</dd>
          </div>
        )}
        <div>
          <dt>Advisory</dt>
          <dd>
            <a
              href={`https://osv.dev/vulnerability/${encodeURIComponent(vuln.osv_id)}`}
              target="_blank"
              rel="noreferrer"
              className="underline underline-offset-[3px] hover:text-accent"
            >
              {vuln.osv_id}
            </a>
          </dd>
        </div>
      </dl>
      <FullText key={vuln.vuln_id} id={vuln.vuln_id} />
    </>
  );
}

interface Props {
  data: VulnerabilityPage;
  /** `data` is every vulnerability there is, so filtering happens here without another request. */
  complete: boolean;
  services: { service_id: number; name: string }[];
}

export function VulnExplorer({ data, complete, services }: Props) {
  const router = useRouter();
  const params = useSearchParams();
  // The address is the only store of the filters, so Back can never show filters the list ignores.
  const address = parseVulnQuery((k) => params.get(k) ?? undefined);
  // While the server renders the next filtered page, the controls already show what was asked for.
  const [query, setAsked] = useOptimistic(address);
  const [, start] = useTransition();
  const [text, setText] = useState(address.q ?? "");
  const [seenQ, setSeenQ] = useState(address.q);
  if (seenQ !== address.q) {
    setSeenQ(address.q);
    if ((text.trim() || undefined) !== address.q) setText(address.q ?? "");
  }
  const [picked, setPicked] = useState<number | null>(null);
  const [all, setAll] = useState(false);


  const apply = (patch: Partial<VulnQuery>) => {
    const next = { ...query, page: 1, ...patch };
    // A complete list is filtered here: only the address changes, and useSearchParams follows it.
    if (complete) return window.history.replaceState(null, "", vulnHref(next));
    start(() => {
      setAsked(next);
      router.push(vulnHref(next), { scroll: false });
    });
  };

  const { matching, rows } = complete ? selectVulns(data.items, query) : { matching: data.items, rows: data.items };
  const counts = complete
    ? Object.fromEntries(SEVERITIES.map((s) => [s, matching.filter((v) => bandOf(v.severity) === s).length]))
    : data.severity_counts;
  const everything = SEVERITIES.reduce((n, s) => n + (counts[s] ?? 0), 0);
  const shown = all ? rows : rows.slice(0, FIRST);
  // A pick the filters have hidden does not count: nothing is then expanded on a narrow screen.
  const hit = shown.find((v) => v.vuln_id === picked);
  const selected = hit ?? shown[0];
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));

  return (
    <>
      <form
        role="search"
        className="mb-5 grid gap-2.5 grid-cols-2 sm:grid-cols-[minmax(0,1fr)_12em_10em_11em]"
        onSubmit={(e) => {
          e.preventDefault();
          apply({ q: text.trim() || undefined });
        }}
      >
        <Input
          type="search"
          className="col-span-2 sm:col-span-1"
          aria-label="Search vulnerabilities"
          placeholder="Title, ID or package"
          value={text}
          maxLength={200}
          onChange={(e) => {
            setText(e.target.value);
            if (complete) apply({ q: e.target.value.trim() || undefined });
          }}
        />
        <Select
          aria-label="Service"
          className="col-span-2 sm:col-span-1"
          value={query.service ?? ""}
          onChange={(e) => apply({ service: Number(e.target.value) || undefined })}
        >
          <option value="">All services</option>
          {services.map((s) => (
            <option key={s.service_id} value={s.service_id}>
              {s.name}
            </option>
          ))}
        </Select>
        <Select aria-label="Ecosystem" value={query.ecosystem ?? ""} onChange={(e) => apply({ ecosystem: e.target.value || undefined })}>
          <option value="">All ecosystems</option>
          {ECOSYSTEMS.map((e) => (
            <option key={e} value={e}>
              {ECOSYSTEM_NAMES[e]}
            </option>
          ))}
        </Select>
        <Select aria-label="Order" value={query.order} onChange={(e) => apply({ order: e.target.value as Order })}>
          {(Object.keys(ORDERS) as Order[]).map((o) => (
            <option key={o} value={o}>
              {ORDERS[o].label}
            </option>
          ))}
        </Select>
        <div className="col-span-full flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Severity" className={cn(tabRow, "max-sm:w-full")}>
          {[undefined, ...SEVERITIES.filter((s) => s !== "UNSCORED" || counts[s])].map((s) => (
            <button
              key={s ?? "all"}
              type="button"
              aria-pressed={query.severity === s}
              className={tab(query.severity === s)}
              onClick={() => apply({ severity: s })}
            >
              {s ? severityName(s) : "All"} {s ? (counts[s] ?? 0) : everything}
            </button>
          ))}
        </div>
        {rows.length > 0 && (
          <a href={vulnHref({ ...query, page: 1 }).replace("/vulnerabilities", "/vulnerabilities/export")} download className={cn(buttonVariants({ variant: "outline", size: "sm" }), "max-sm:w-full")}>
            Download CSV
          </a>
        )}
        </div>
      </form>
      {!selected ? (
        <div className="flex items-center gap-4">
          <MascotArt size={80} mood="lost" />
          <p className="text-fg2">Nothing matches. Clear the search or pick another filter.</p>
        </div>
      ) : (
        <div className="grid items-start gap-7 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div>
            <ul aria-label="Vulnerabilities" className="-mx-2">
              {shown.map((v) => {
                const on = v === selected;
                return (
                  <li key={v.vuln_id} className="border-b border-line">
                    <button
                      type="button"
                      aria-pressed={on}
                      onClick={() => setPicked(v.vuln_id)}
                      className={cn(
                        "grid w-full grid-cols-[5.4em_2.6em_minmax(0,1fr)] items-center gap-2.5 px-2 py-3 text-left transition-colors",
                        on ? (hit ? "bg-[#e3ecff]" : "lg:bg-[#e3ecff]") : "hover:bg-[#f3f7ff]",
                      )}
                    >
                      <span>
                        <SeverityBadge severity={bandOf(v.severity)} />
                      </span>
                      <span className="text-right font-semibold tabular-nums" title="CVSS score">
                        <span className="sr-only">CVSS </span>
                        {v.cvss_score?.toFixed(1) ?? "–"}
                      </span>
                      <span className="min-w-0 break-words">
                        {packages(v)}
                        <span className="block text-xs text-fg2">
                          {v.title ?? v.osv_id}
                          {v.services.length > 1 && ` · ${v.services.length} services`}
                          {!v.has_fix && " · no fix yet"}
                        </span>
                      </span>
                    </button>
                    {/* On a narrow screen the panel would be far below the row that opened it. */}
                    {on && hit && (
                      <div className="px-2 pb-5 pt-3 lg:hidden">
                        <Detail vuln={v} />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
            {rows.length > shown.length && (
              <Button variant="outline" size="sm" className="mt-3.5 max-sm:w-full" onClick={() => setAll(true)}>
                Show all {rows.length}
              </Button>
            )}
            {!complete && pages > 1 && (
              <nav aria-label="Pages" className="mt-4 flex items-center gap-3 text-fg2">
                <span>
                  Page {data.page} of {pages}
                </span>
                {data.page > 1 && (
                  <Link className={buttonVariants({ variant: "outline", size: "sm" })} href={vulnHref({ ...query, page: data.page - 1 })}>
                    Previous
                  </Link>
                )}
                {data.page < pages && (
                  <Link className={buttonVariants({ variant: "outline", size: "sm" })} href={vulnHref({ ...query, page: data.page + 1 })}>
                    Next
                  </Link>
                )}
              </nav>
            )}
          </div>
          <aside aria-label="Details" className="sticky top-[88px] hidden max-h-[calc(100vh-108px)] overflow-y-auto rounded-xl border border-[#d5deed] px-[22px] py-5 lg:block">
            <Detail vuln={selected} />
          </aside>
        </div>
      )}
    </>
  );
}
