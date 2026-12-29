import Link from "next/link";

export interface Bar {
  label: string;
  value: number;
  href?: string;
  color?: string;
}

export function Bars({ rows }: { rows: Bar[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul>
      {rows.map((r) => (
        <li key={r.href ?? r.label} className="grid grid-cols-[minmax(0,8.5em)_1fr_2.5em] items-center gap-3 py-2 sm:grid-cols-[minmax(0,10.5em)_1fr_2.5em]">
          {r.href ? (
            <Link href={r.href} className="truncate underline-offset-4 hover:underline">
              {r.label}
            </Link>
          ) : (
            <span>{r.label}</span>
          )}
          <span aria-hidden className="h-5 rounded" style={{ width: `${r.value && Math.max(1.5, (r.value / max) * 100)}%`, background: r.color ?? "#2f62ea" }} />
          <span className="text-right font-medium tabular-nums">{r.value.toLocaleString("en-US")}</span>
        </li>
      ))}
    </ul>
  );
}
