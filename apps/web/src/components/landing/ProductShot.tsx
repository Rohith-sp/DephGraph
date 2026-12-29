import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const ROWS = [
  { severity: "critical", label: "Critical", name: "tinyid 1.2.2", score: "9.1" },
  { severity: "high", label: "High", name: "fetchkit 3.3.0", score: "8.8" },
  { severity: "high", label: "High", name: "chrono-lite 4.1.6", score: "7.2" },
  { severity: "medium", label: "Medium", name: "templ8 0.1.0", score: "5.9" },
] as const;

const PATH = [
  { name: "checkout-web", note: "your service" },
  { name: "templ8 0.1.0", note: "you installed this" },
  { name: "fetchkit 3.3.0", note: "came with templ8" },
  { name: "tinyid 1.2.2", note: "came with fetchkit" },
];

const panel = "rounded-2xl bg-card ring-1 ring-[#b9cbf0]";

// A drawing of the product with invented packages, not live data.
export function ProductShot() {
  return (
    <div className="relative mx-auto w-full max-w-[600px] sm:h-[578px]">
      <div className={cn(panel, "h-[330px] px-5 py-1.5 shadow-[0_30px_60px_-20px_#1b356e47] sm:h-[372px] sm:w-[84%] sm:px-6 sm:py-2")}>
        <div className="flex items-center justify-between py-[18px]">
          <span className="text-[22px] font-semibold tracking-[-0.025em]">checkout-web</span>
          <span className="text-fg2">38 packages</span>
        </div>
        {ROWS.map((r, i) => (
          <div
            key={r.name}
            className={cn("flex h-14 items-center gap-3 border-t border-line sm:h-16", i === 0 && "-mx-5 bg-raised px-5 sm:-mx-6 sm:px-6")}
          >
            <Badge variant={r.severity} className="w-[76px] text-center">
              {r.label}
            </Badge>
            <span className="font-medium">{r.name}</span>
            <span className="ml-auto text-fg2">{r.score}</span>
          </div>
        ))}
      </div>
      <div
        className={cn(
          panel,
          "relative -mt-3.5 ml-auto w-[80%] p-5 shadow-[0_34px_70px_-16px_#14295766] sm:absolute sm:bottom-0 sm:right-0 sm:mt-0 sm:w-[56%] sm:p-6",
        )}
      >
        <p className="text-lg font-semibold tracking-[-0.015em]">How tinyid got in</p>
        <ol className="mb-[18px] mt-4">
          {PATH.map((p, i) => {
            const last = i === PATH.length - 1;
            return (
              <li key={p.name} className={cn("relative pl-[26px] font-medium leading-tight", last ? "text-crit" : "pb-3.5")}>
                <span
                  className={cn("absolute left-0 top-1 h-3 w-3 rounded-full", last ? "bg-crit" : "border-[3px] border-accent bg-card")}
                />
                {!last && <span className="absolute -bottom-1 left-[5px] top-[17px] w-0.5 bg-accent/25" />}
                {p.name}
                <span className="mt-0.5 block text-xs font-normal text-fg2">{p.note}</span>
              </li>
            );
          })}
        </ol>
        <p className="rounded-lg bg-accent py-2.5 text-center font-medium text-on-accent">Upgrade tinyid to 1.9.9</p>
      </div>
    </div>
  );
}
