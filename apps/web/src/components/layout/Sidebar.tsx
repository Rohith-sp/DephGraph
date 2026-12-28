"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/overview", label: "Overview" },
  { href: "/services", label: "Services" },
  { href: "/vulnerabilities", label: "Vulnerabilities" },
  { href: "/remediation", label: "Remediation" },
  { href: "/clusters", label: "Clusters" },
  { href: "/settings", label: "Settings" },
];

// A column on desktop; on narrow screens the brand and account sit above a scrolling row of links.
export function Sidebar({ account }: { account: React.ReactNode }) {
  const path = usePathname();
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 bg-gradient-to-b from-[#cfe0ff] to-side p-3 md:sticky md:top-0 md:h-screen md:w-56 md:flex-col md:flex-nowrap md:items-stretch md:gap-5 md:p-4">
      <div className="px-3 text-xl font-semibold tracking-[-0.03em] md:pt-3">DephGraph</div>
      <nav
        aria-label="Main"
        className="order-last flex w-full gap-1 overflow-x-auto p-0.5 md:order-none md:flex-1 md:flex-col md:overflow-visible"
      >
        {LINKS.map(({ href, label }) => {
          const active = path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex h-10 shrink-0 items-center rounded-lg px-3 font-medium transition-colors",
                active ? "bg-card text-fg" : "text-fg2 hover:bg-card/50 hover:text-fg",
              )}
            >
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="ml-auto min-w-0 md:ml-0">{account}</div>
    </div>
  );
}
