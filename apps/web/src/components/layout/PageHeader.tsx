import { cn } from "@/lib/utils";

/** Top of every dashboard page. Actions sit on the title's line on desktop and drop under the text on phones. */
export function PageHeader({
  title,
  description,
  actions,
  crumb,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  crumb?: React.ReactNode;
}) {
  return (
    <div className="mb-6 grid gap-x-6 gap-y-4 sm:grid-cols-[minmax(0,1fr)_auto]">
      <div className="min-w-0">
        {crumb && <p className="mb-2 text-sm text-fg2">{crumb}</p>}
        <h1 className="break-words">{title}</h1>
        {description && <p className="mt-2 max-w-[75ch] text-fg2">{description}</p>}
      </div>
      {actions && (
        // h1 line is 42px at sm+, a small button is 40px: 1px centres it. The crumb adds 20px of text plus 8px of margin.
        <div className={cn("flex flex-wrap items-center gap-2 max-sm:[&>*]:grow sm:self-start sm:justify-end", crumb ? "sm:mt-[29px]" : "sm:mt-px")}>{actions}</div>
      )}
    </div>
  );
}
