"use client";

import { useEffect, useRef, useState } from "react";
import type { RiskPoint } from "@/lib/types";

const H = 220;
const TOP = 12;
const BOTTOM = 28;
const LEFT = 40;
const RIGHT = 16;
const SERIES = [
  { key: "open_findings", name: "All", color: "rgb(var(--accent))" },
  { key: "critical_findings", name: "Critical", color: "rgb(var(--crit))" },
] as const;

const at = (day: string) => Date.parse(`${day}T00:00:00Z`);
const label = (day: string) => new Date(at(day)).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/** Smallest round step that covers `max` in at most four intervals. */
const tickStep = (max: number) => {
  for (let base = 1; ; base *= 10) for (const m of [1, 2, 5]) if (m * base * 4 >= max) return m * base;
};

/** Open findings per day. The x axis is time, so a day without a sync shows as a longer line, not as a zero. */
export function RiskChart({ points }: { points: RiskPoint[] }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(1100);
  const [active, setActive] = useState<number | null>(null);
  const enough = points.length > 1;
  useEffect(() => {
    if (!box.current) return;
    const seen = new ResizeObserver(([e]) => setWidth(Math.max(260, e.contentRect.width)));
    seen.observe(box.current);
    return () => seen.disconnect();
  }, [enough]);

  if (!enough)
    return <p className="mt-1.5 text-fg2">The first point was counted today. The line starts after tomorrow’s daily check.</p>;

  const first = points[0];
  const last = points[points.length - 1];
  const step = tickStep(Math.max(1, ...points.map((p) => p.open_findings)));
  const top = step * Math.max(1, Math.ceil(Math.max(...points.map((p) => p.open_findings)) / step));
  const x = (p: RiskPoint) => LEFT + ((at(p.day) - at(first.day)) / (at(last.day) - at(first.day))) * (width - LEFT - RIGHT);
  const y = (n: number) => TOP + (1 - n / top) * (H - TOP - BOTTOM);
  const nearest = (px: number) => points.reduce((best, p, i) => (Math.abs(x(p) - px) < Math.abs(x(points[best]) - px) ? i : best), 0);
  const shown = active === null ? null : points[active];
  const change = last.open_findings - first.open_findings;

  return (
    <>
      <p className="mt-1.5 text-fg2">
        {change === 0 ? "Unchanged" : change < 0 ? `Down ${-change}` : `Up ${change}`} since {label(first.day)}. A finding is one
        vulnerable package in one service.
      </p>
      <ul className="mt-3 flex gap-5 text-sm">
        {SERIES.map((s) => (
          <li key={s.key} className="flex items-center gap-2">
            <span aria-hidden className="h-0.5 w-4 rounded" style={{ background: s.color }} />
            {s.name} <span className="font-semibold tabular-nums">{last[s.key]}</span>
          </li>
        ))}
      </ul>
      <div ref={box} className="relative mt-2">
        <svg
          width="100%"
          height={H}
          viewBox={`0 0 ${width} ${H}`}
          role="img"
          tabIndex={0}
          aria-label={`Open findings from ${label(first.day)} to ${label(last.day)}: from ${first.open_findings} to ${last.open_findings}. Use the arrow keys to read each day.`}
          onPointerMove={(e) => setActive(nearest(e.clientX - e.currentTarget.getBoundingClientRect().left))}
          onPointerLeave={() => setActive(null)}
          onFocus={() => setActive((i) => i ?? points.length - 1)}
          onBlur={() => setActive(null)}
          onKeyDown={(e) => {
            const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
            if (!move) return;
            e.preventDefault();
            setActive((i) => Math.min(points.length - 1, Math.max(0, (i ?? points.length - 1) + move)));
          }}
        >
          {Array.from({ length: top / step + 1 }, (_, i) => i * step).map((n) => (
            <g key={n}>
              <line x1={LEFT} x2={width - RIGHT} y1={y(n)} y2={y(n)} stroke="#dfe6f3" />
              <text x={LEFT - 8} y={y(n) + 4} textAnchor="end" className="fill-fg2 text-xs tabular-nums">
                {n}
              </text>
            </g>
          ))}
          <text x={LEFT} y={H - 6} className="fill-fg2 text-xs">
            {label(first.day)}
          </text>
          <text x={width - RIGHT} y={H - 6} textAnchor="end" className="fill-fg2 text-xs">
            {label(last.day)}
          </text>
          {shown && <line x1={x(shown)} x2={x(shown)} y1={TOP} y2={H - BOTTOM} stroke="rgb(var(--fg3))" />}
          {SERIES.map((s) => (
            <g key={s.key}>
              <polyline
                points={points.map((p) => `${x(p)},${y(p[s.key])}`).join(" ")}
                fill="none"
                stroke={s.color}
                strokeWidth={2}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
              <circle cx={x(shown ?? last)} cy={y((shown ?? last)[s.key])} r={5} fill={s.color} stroke="white" strokeWidth={2} />
            </g>
          ))}
        </svg>
        {shown && (
          <div
            role="status"
            className="pointer-events-none absolute top-2 rounded-lg border border-line bg-card px-3 py-2 text-sm shadow-sm"
            style={x(shown) > width / 2 ? { right: width - x(shown) + 12 } : { left: x(shown) + 12 }}
          >
            <p className="text-fg2">{label(shown.day)}</p>
            {SERIES.map((s) => (
              <p key={s.key} className="flex items-center gap-2 whitespace-nowrap">
                <span aria-hidden className="h-0.5 w-3 rounded" style={{ background: s.color }} />
                <span className="font-semibold tabular-nums">{shown[s.key]}</span> <span className="text-fg2">{s.name}</span>
              </p>
            ))}
          </div>
        )}
      </div>
      <details className="mt-2 text-sm text-fg2">
        <summary className="w-fit cursor-pointer underline-offset-[3px] hover:underline">Show as a table</summary>
        <div tabIndex={0} role="region" aria-label="Open findings per day" className="mt-2 max-h-56 overflow-y-auto">
          <table className="tabular-nums">
            <thead>
              <tr className="text-left">
                <th className="pr-8 font-medium">Day</th>
                <th className="pr-8 font-medium">All</th>
                <th className="font-medium">Critical</th>
              </tr>
            </thead>
            <tbody>
              {[...points].reverse().map((p) => (
                <tr key={p.day}>
                  <td className="pr-8">{p.day}</td>
                  <td className="pr-8">{p.open_findings}</td>
                  <td>{p.critical_findings}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
