import { cn } from "@/lib/utils";

/** The row that holds the choices. On a phone they stretch, so wrapped rows end flush. */
export const tabRow = "flex flex-wrap gap-1.5 max-sm:[&>*]:grow";

/** Look of one option in a row of choices; the caller renders a button or a link. */
export const tab = (on: boolean) =>
  cn(
    "inline-flex min-h-10 items-center justify-center rounded-lg border px-[13px] text-sm font-medium transition-colors",
    on ? "border-fg bg-fg text-bg" : "border-line-strong bg-card text-fg2 hover:bg-raised",
  );
