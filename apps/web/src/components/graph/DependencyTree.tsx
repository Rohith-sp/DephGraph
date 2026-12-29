"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { MascotArt } from "@/components/mascot/MascotArt";
import { tab, tabRow } from "@/components/ui/tabs";
import type { GraphNode, ServiceGraph } from "@/lib/types";
import { cn } from "@/lib/utils";

const MAX_WAYS = 5;
const CROWDED = 80; // more packages than this: a filter hides the others instead of fading them
const name = (n: GraphNode) => `${n.name} ${n.version}`;
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

type Mode = "all" | "installed" | "vulnerable" | "running";

/** Packages in columns by distance from the service. Each one hangs off the shortest way it came in;
 *  a package can have more parents, and the sentence under the tree says so. */
function build(graph: ServiceGraph) {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const parent = new Map<string, string>();
  const parents = new Map<string, string[]>();
  for (const e of graph.edges) {
    const from = byId.get(e.source);
    const to = byId.get(e.target);
    if (!from || !to || from.id === to.id) continue;
    parents.set(to.id, [...(parents.get(to.id) ?? []), from.id]);
    const known = parent.get(to.id);
    if (from.depth < to.depth && (!known || byId.get(known)!.depth > from.depth)) parent.set(to.id, from.id);
  }
  const children = new Map<string, GraphNode[]>();
  const roots: GraphNode[] = [];
  for (const n of [...graph.nodes].sort((a, b) => a.name.localeCompare(b.name, "en") || a.version.localeCompare(b.version, "en"))) {
    const p = parent.get(n.id);
    if (p) children.set(p, [...(children.get(p) ?? []), n]);
    else roots.push(n);
  }
  // Walking the tree in order keeps the lines of one parent together, so they do not cross.
  const columns = new Map<number, GraphNode[]>();
  const walk = (n: GraphNode) => {
    columns.set(n.depth, [...(columns.get(n.depth) ?? []), n]);
    (children.get(n.id) ?? []).forEach(walk);
  };
  roots.forEach(walk);
  const path = (id: string) => {
    const out = [id];
    for (let p = parent.get(id); p; p = parent.get(p)) out.unshift(p);
    return out;
  };
  /** Up to MAX_WAYS routes from an installed package down to this one, the shown one first. */
  const ways = (id: string) => {
    const shown = path(id);
    const found: string[][] = [shown];
    const up = (at: string, tail: string[]) => {
      if (found.length >= MAX_WAYS || tail.length > 12 || tail.includes(at)) return;
      const chain = [at, ...tail];
      const from = parents.get(at) ?? [];
      if (byId.get(at)!.is_direct || from.length === 0) {
        if (chain.join() !== shown.join()) found.push(chain);
      } else from.forEach((p) => up(p, chain));
    };
    up(id, []);
    return found;
  };
  return {
    byId,
    ways,
    parent,
    path,
    columns: [...columns.entries()].sort(([a], [b]) => a - b).map(([, nodes]) => nodes),
  };
}

export function DependencyTree({ graph }: { graph: ServiceGraph }) {
  const tree = useMemo(() => build(graph), [graph]);
  const { nodes } = graph;
  const installed = nodes.filter((n) => n.is_direct);
  const vulnerable = nodes.filter((n) => n.vuln_count > 0);
  const observed = nodes.some((n) => n.running != null);
  const running = vulnerable.filter((n) => n.running);
  const crowded = nodes.length > CROWDED;

  const modes: { id: Mode; label: string; nodes: GraphNode[] }[] = [
    { id: "all", label: `All ${plural(nodes.length, "package")}`, nodes },
    { id: "installed", label: `${installed.length} you installed`, nodes: installed },
    { id: "vulnerable", label: `${vulnerable.length} vulnerable`, nodes: vulnerable },
    ...(observed ? [{ id: "running" as const, label: `${running.length} vulnerable and running`, nodes: running }] : []),
  ];
  const [mode, setMode] = useState<Mode>(crowded ? (vulnerable.length ? "vulnerable" : "installed") : "all");
  const [pick, setPicked] = useState<string | null>(null);
  const picked = pick && tree.byId.has(pick) ? pick : null; // a refresh can remove the package

  const chosen = (modes.find((m) => m.id === mode) ?? modes[0]).nodes;
  const active: Mode = modes.some((m) => m.id === mode) ? mode : "all"; // a refresh can remove "running"
  const plain = !picked && (active === "all" || crowded); // a crowded tree shows only the matches anyway
  const strong = new Set(picked ? [picked] : chosen.map((n) => n.id));
  const lit = new Set([...strong].flatMap(tree.path));
  // In a crowded tree keep the filter's packages on screen while one of them is being read.
  const shown = new Set(chosen.flatMap((n) => tree.path(n.id)));
  const columns = crowded ? tree.columns.map((c) => c.filter((n) => shown.has(n.id))).filter((c) => c.length) : tree.columns;

  const box = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useState<{ id: string; d: string }[]>([]);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const measure = useCallback(() => {
    const el = box.current;
    if (!el) return;
    const at = el.getBoundingClientRect();
    const spots = new Map([...el.querySelectorAll<HTMLElement>("[data-package]")].map((b) => [b.dataset.package!, b.getBoundingClientRect()]));
    setSize({ w: at.width, h: at.height });
    setLines(
      [...spots].flatMap(([id, to]) => {
        const from = spots.get(tree.parent.get(id) ?? "");
        if (!from) return [];
        const [x, y, u, v] = [from.right - at.left + 3, from.top - at.top + from.height / 2, to.left - at.left - 3, to.top - at.top + to.height / 2];
        const mid = (x + u) / 2;
        return [{ id, d: `M${x} ${y}C${mid} ${y} ${mid} ${v} ${u} ${v}` }];
      }),
    );
  }, [tree]);
  const layout = crowded ? active : "";
  useEffect(() => {
    measure();
    const seen = new ResizeObserver(measure);
    if (box.current) seen.observe(box.current);
    return () => seen.disconnect();
  }, [measure, layout]);

  if (nodes.length === 0) return <p className="text-fg2">No packages yet. DephGraph reads package.json, package-lock.json, pnpm-lock.yaml, yarn.lock, requirements.txt, pyproject.toml, poetry.lock, uv.lock, Cargo.toml, Cargo.lock or go.mod from the service&apos;s folder in the repository. Check that one is committed and that the DephGraph GitHub App is installed on the repository, then push a commit.</p>;

  const sentence = () => {
    if (picked) {
      const n = tree.byId.get(picked)!;
      const via = tree.path(picked).slice(0, -1).map((id) => name(tree.byId.get(id)!));
      return [
        via.length ? `${name(n)} came in through ${via.join(", then ")}.` : n.is_direct ? `You installed ${name(n)}.` : `${name(n)} came in with another package.`,
        `It is ${n.ecosystem === "npm" ? "an" : "a"} ${n.ecosystem} package${n.is_direct ? "" : `, ${plural(n.depth, "step")} away from your service`}.`,
        n.running != null && (n.running ? "It was seen running." : "It was not seen running."),
        n.vuln_count === 0
          ? "It has no known vulnerabilities."
          : `It has ${plural(n.vuln_count, "known vulnerability", "known vulnerabilities")}` +
            (n.max_cvss != null ? `, ${n.vuln_count === 1 ? "" : "the worst "}rated ${n.max_cvss.toFixed(1)}. ` : ". ") +
            (n.fixed_in ? `Version ${n.fixed_in} fixes ${n.vuln_count === 1 ? "it" : "the worst one"}.` : "There is no fixed version yet."),
      ]
        .filter(Boolean)
        .join(" ");
    }
    if (active === "installed") return `You installed ${installed.length}. The other ${nodes.length - installed.length} came with them.`;
    if (active === "vulnerable") {
      const mine = vulnerable.filter((n) => n.is_direct).length;
      if (!vulnerable.length) return "No package here has a known vulnerability.";
      return `You installed ${mine} of the ${plural(vulnerable.length, "vulnerable package")}.${vulnerable.length > mine ? ` The other ${vulnerable.length - mine} came with something else.` : ""}`;
    }
    if (active === "running") return running.length ? `${running.map(name).join(", ")}: vulnerable, and seen running in production.` : "No vulnerable package was seen running.";
    return columns.length > 1
      ? "Left: packages you installed. To the right: packages that came with them. Red ones have a known vulnerability. Pick any package to see how it got in. On a small screen, scroll the map sideways."
      : `${vulnerable.length ? "Red packages have a known vulnerability." : "None of these has a known vulnerability."} No indirect packages were found; a lockfile shows what each package brings with it.`;
  };

  const alarming = picked ? tree.byId.get(picked)!.vuln_count > 0 : vulnerable.length > 0;
  const flat = columns.length === 1;
  return (
    <div>
      <div role="group" aria-label="Show" className={tabRow}>
        {modes.map((m) => (
          <button
            key={m.id}
            type="button"
            aria-pressed={!picked && active === m.id}
            className={tab(!picked && active === m.id)}
            onClick={() => {
              setMode(m.id);
              setPicked(null);
            }}
          >
            {m.label}
          </button>
        ))}
      </div>
      <div className="mt-4 max-h-[78vh] overflow-auto rounded-xl border border-[#d5deed] bg-card px-4 py-3">
        <div
          ref={box}
          role="group"
          aria-label="Dependency tree"
          className={flat ? "grid gap-x-6 sm:grid-cols-2 lg:grid-cols-3" : "relative flex w-max min-w-full justify-between gap-x-16"}
        >
          {!flat && (
            <svg aria-hidden width={size.w} height={size.h} className="pointer-events-none absolute left-0 top-0" fill="none">
              {[...lines]
                .sort((a, b) => Number(lit.has(a.id)) - Number(lit.has(b.id)))
                .map((l) => {
                  const on = !plain && lit.has(l.id);
                  const red = on && (picked ? tree.byId.get(picked)!.vuln_count > 0 : active !== "installed");
                  return (
                    <path
                      key={l.id}
                      d={l.d}
                      strokeWidth={on ? 2.2 : 1.4}
                      className={cn("transition-[stroke]", red ? "stroke-crit" : on ? "stroke-accent" : plain ? "stroke-[#b9c8e4]" : "stroke-[#e9eef7]")}
                    />
                  );
                })}
            </svg>
          )}
          {columns.map((col, i) => (
            <div key={i} className={flat ? "contents" : "relative flex flex-col justify-around"}>
              {col.map((n) => {
                const bad = n.vuln_count > 0;
                const on = !plain && strong.has(n.id);
                return (
                  <button
                    key={n.id}
                    type="button"
                    data-package={n.id}
                    data-vulnerable={bad || undefined}
                    aria-pressed={n.id === picked}
                    onClick={() => setPicked(n.id === picked ? null : n.id)}
                    title={n.description ? `${name(n)}: ${n.description}` : name(n)}
                    className={cn(
                      flat ? "min-h-[30px] break-all py-1" : "h-[30px] truncate", // the tree's links need one line
                      "w-fit max-w-[260px] rounded-[5px] px-2 text-left text-sm font-medium transition-[opacity,background-color,color]",
                      on ? (bad ? "bg-crit text-white" : "bg-accent text-on-accent") : cn("hover:bg-raised", bad && "text-crit"),
                      !plain && !on && !lit.has(n.id) && "opacity-25 hover:opacity-100",
                    )}
                  >
                    {n.name}
                    <span className={cn("ml-[0.5em] font-normal", on ? "" : bad ? "text-crit" : "text-fg2")}>{n.version}</span>
                    {bad && <span className="sr-only">, vulnerable</span>}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <div className="mt-3 flex items-center gap-3">
        <MascotArt size={56} className="hidden sm:block" mood={alarming ? "worried" : vulnerable.length ? "happy" : "cheer"} finds={alarming} lifted={alarming && !!picked} />
        <p aria-live="polite" className="min-h-[3em] max-w-[60em]">
          {sentence()}
          {picked && tree.byId.get(picked)!.description && (
            <span className="block break-words">What it does: {tree.byId.get(picked)!.description}</span>
          )}
        </p>
      </div>
      {picked && tree.ways(picked).length > 1 && (
        <div className="mt-2">
          <h2 className="text-base">Every way in{tree.ways(picked).length === MAX_WAYS && " (first 5)"}</h2>
          <ul aria-label={`Paths to ${tree.byId.get(picked)!.name}`} className="mt-1 space-y-1 text-sm text-fg2">
            {tree.ways(picked).map((w) => (
              <li key={w.join()}>{[graph.service.name, ...w.map((id) => name(tree.byId.get(id)!))].join(" → ")}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
