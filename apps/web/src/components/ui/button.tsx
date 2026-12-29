import { cva, type VariantProps } from "class-variance-authority";
import * as React from "react";
import { cn } from "@/lib/utils";

export const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 rounded-lg text-center text-base font-medium transition-[color,background-color,border-color,transform] active:scale-[0.98] disabled:pointer-events-none disabled:opacity-60",
  {
    variants: {
      variant: {
        default: "bg-fg text-bg hover:bg-fg/85",
        outline: "border border-line-strong bg-card text-fg hover:bg-raised",
        accent: "bg-accent text-on-accent hover:bg-accent/90",
        ghost: "text-fg2 hover:bg-raised hover:text-fg",
        danger: "border border-line-strong bg-card text-crit hover:border-crit/60 hover:bg-crit/10",
      },
      size: { default: "h-11 px-[18px]", sm: "h-10 px-3.5 text-sm", lg: "h-[52px] px-6 text-[17px]", icon: "h-8 w-8" },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = ({ className, variant, size, ...props }: ButtonProps) => (
  <button className={cn(buttonVariants({ variant, size }), className)} {...props} />
);
