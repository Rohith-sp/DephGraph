import { cn } from "@/lib/utils";

// Rendered inside a <dl>.
export const MetricCard = ({ title, value, tone }: { title: string; value: number; tone?: "crit" }) => (
  <div>
    <dt className="text-sm text-fg2">{title}</dt>
    <dd
      className={cn(
        "text-[46px] font-semibold leading-[1.1] tracking-[-0.05em] tabular-nums",
        tone === "crit" && value > 0 && "text-crit",
      )}
    >
      {value.toLocaleString("en-US")}
    </dd>
  </div>
);
