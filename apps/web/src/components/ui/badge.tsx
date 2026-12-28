import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";
import { cn } from "@/lib/utils";

const badge = cva("inline-block rounded-[5px] px-[9px] py-0.5 text-xs font-medium tabular-nums", {
  variants: {
    variant: {
      default: "bg-raised text-fg",
      unscored: "bg-card text-fg ring-1 ring-inset ring-line-strong",
      critical: "bg-crit text-white",
      high: "bg-high/25 text-[#8f1119]",
      medium: "bg-med/30 text-[#664300]",
      low: "bg-low/25 text-fg",
    },
  },
  defaultVariants: { variant: "default" },
});

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badge> {}

export const Badge = ({ className, variant, ...p }: BadgeProps) => (
  <span className={cn(badge({ variant }), className)} {...p} />
);
