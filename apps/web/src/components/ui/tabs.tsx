import { cn } from "@/lib/utils";

/** Look of one option in a row of choices; the caller renders a button or a link. */
export const tab = (on: boolean) =>
  cn(
    "inline-flex min-h-10 items-center rounded-lg border px-[13px] text-sm font-medium transition-colors",
    on ? "border-fg bg-fg text-bg" : "border-line-strong bg-card text-fg2 hover:bg-raised",
  );
